"""OpenAI-compatible model access. Every attempt shares the task's time and call budget."""

import asyncio
import json
import os
import re
from dataclasses import dataclass

import httpx


class BudgetReached(Exception):
    pass


class IncompleteReply(ValueError):
    pass


def object_reply(text):
    text = text.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.I | re.S)
    value = json.loads(fenced.group(1) if fenced else text)
    if not isinstance(value, dict):
        raise ValueError("Expected one JSON object.")
    return value


@dataclass
class Metrics:
    model: str
    variant: str
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    usage_calls: int = 0
    checks: int = 0
    repairs: int = 0
    elapsed_s: float = 0
    stop_reason: str = "error"


class Model:
    def __init__(self, session, metrics, max_calls, client):
        self.session = session
        self.metrics = metrics
        self.max_calls = max_calls
        self.client = client
        self.base_url = (os.getenv("MODEL_BASE_URL") or os.environ["OPENAI_BASE_URL"]).rstrip("/")
        self.key = os.getenv("MODEL_API_KEY") or os.getenv("OPENAI_API_KEY", "")
        self.vision = True

    def remaining(self):
        left = self.session.time_left()
        return 1800 if left is None else left - 8

    async def ask(self, messages):
        for attempt in range(4):
            remaining = self.remaining()
            if self.metrics.calls >= self.max_calls or remaining <= 0:
                raise BudgetReached
            outgoing = list(messages)
            if not self.vision:
                outgoing = [self.text_only(m) for m in outgoing]
            if "claude" in self.metrics.model.lower():
                for i in {0, len(outgoing) - 1}:
                    content = outgoing[i]["content"]
                    if isinstance(content, str) and content:
                        outgoing[i] = {**outgoing[i], "content": [
                            {"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}
                        ]}
            self.metrics.calls += 1
            request = {"model": self.metrics.model, "messages": outgoing}
            try:
                response = await asyncio.wait_for(self.client.post(
                    self.base_url + "/chat/completions", json=request,
                    headers={"Authorization": "Bearer " + self.key},
                    timeout=min(remaining, 1600)), timeout=remaining)
            except (httpx.TransportError, asyncio.TimeoutError):
                if attempt == 3:
                    raise RuntimeError("Model connection timed out or closed.") from None
            else:
                if response.is_success:
                    body = response.json()
                    usage = body.get("usage")
                    if isinstance(usage, dict) and "prompt_tokens" in usage and "completion_tokens" in usage:
                        prompt = int(usage["prompt_tokens"] or 0)
                        completion = int(usage["completion_tokens"] or 0)
                        cached = int((usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
                        self.metrics.prompt_tokens += prompt
                        self.metrics.completion_tokens += completion
                        self.metrics.usage_calls += 1
                        await self.session.usage(self.metrics.model, prompt, completion, cached)
                    choices = body.get("choices") or []
                    if choices and choices[0].get("finish_reason") == "stop":
                        content = choices[0]["message"].get("content")
                        if isinstance(content, str) and content.strip():
                            return content
                    raise IncompleteReply("The reply was incomplete. Split the next action into smaller steps.")
                if response.status_code == 400 and self.vision and any(
                        isinstance(m["content"], list) and any(
                            p.get("type") == "image_url" for p in m["content"]) for m in outgoing):
                    if re.search(r"image|vision|multimodal", response.text, re.I):
                        self.vision = False
                        continue
                if response.status_code not in {408, 429, 500, 502, 503, 504} or attempt == 3:
                    raise RuntimeError(f"Model endpoint returned HTTP {response.status_code}.")
            wait = min(2 ** attempt, max(0, self.remaining()))
            await asyncio.sleep(wait)
        raise RuntimeError("Model request did not complete.")

    @staticmethod
    def text_only(message):
        if not isinstance(message["content"], list):
            return message
        text = "\n".join(part["text"] if part.get("type") == "text" else
                         "[This endpoint cannot see the image. Use text extraction or task-side OCR.]"
                         for part in message["content"])
        return {**message, "content": text}
