"""OpenAI-compatible model access. Every attempt shares the task's time and call budget."""

import asyncio
import json
import math
import os
import re
from dataclasses import dataclass, field

import httpx


class BudgetReached(Exception):
    pass


class EndpointBudgetStop(Exception):
    """The endpoint declined a request. No further inference is permitted for this task."""


class IncompleteReply(ValueError):
    pass


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated JSON keys are ambiguous.")
    return result


def _finite_number(text):
    result = float(text)
    if not math.isfinite(result):
        raise ValueError("JSON numbers must be finite.")
    return result


def object_reply(text, *, strict=False):
    text = text.strip()
    fenced = None if strict else re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, re.I | re.S)
    try:
        value = json.loads(fenced.group(1) if fenced else text, object_pairs_hook=_unique_object,
                           parse_constant=_finite_number, parse_float=_finite_number)
    except RecursionError:
        raise ValueError("JSON nesting limit exceeded.") from None
    if not isinstance(value, dict):
        raise ValueError("Expected one JSON object.")
    return value


def _gemma_messages(messages):
    """Gemma requires alternating turns. A brief and its ledger can be adjacent."""
    def parts(content):
        return content if isinstance(content, list) else [{"type": "text", "text": content}]

    result = []
    for message in messages:
        if (result and message["role"] == result[-1]["role"] == "user"
                and message.keys() == result[-1].keys() == {"role", "content"}):
            left, right = result[-1]["content"], message["content"]
            if isinstance(left, str) and isinstance(right, str):
                content = left + "\n\n" + right
            else:
                content = parts(left) + parts("\n\n") + parts(right)
            result[-1] = {"role": "user", "content": content}
        else:
            result.append(message)
    return result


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
    max_calls: int = 0
    token_budget: int = 0
    role_calls: dict[str, int] = field(default_factory=dict)
    role_path: list[str] = field(default_factory=list)
    role_actions: dict[str, dict[str, int]] = field(default_factory=dict)
    cited_checks: int = 0
    citation_holds: int = 0
    reserve_checks: int = 0
    file_requests: int = 0
    redundant_reads: int = 0
    repeated_shell_results: int = 0
    repeated_output_chars: int = 0
    script_turns: int = 0
    script_exec_requests: int = 0
    script_exit_zero: int = 0
    script_syntax_errors: int = 0
    script_import_errors: int = 0
    repeated_invalid_scripts: int = 0
    truncated_replies: int = 0
    changed_file_rechecks: int = 0
    format_errors: int = 0
    structured_calls: int = 0
    brief_table_rows: int = 0
    brief_table_status: str = "inactive"
    brief_package_members: int = 0
    brief_package_status: str = "inactive"
    archive_target_status: str = "inactive"
    energy_checks: int = 0
    energy_status: str = "inactive"
    rankings: int = 0
    options_rejected: int = 0
    options_incomplete: int = 0
    resource_limits: int = 0
    resource_status: str = "inactive"
    last_http_error: int | None = None
    archived_turns_dropped: int = 0
    preflights: int = 0
    verifier_passes: int = 0
    first_pass: bool | None = None
    post_repair_pass: bool | None = None


class Model:
    def __init__(self, session, metrics, max_calls, client):
        self.session = session
        self.metrics = metrics
        self.max_calls = max_calls
        self.client = client
        self.base_url = (os.getenv("MODEL_BASE_URL") or os.environ["OPENAI_BASE_URL"]).rstrip("/")
        # The kit supplies MODEL_API_KEY for its chosen endpoint. An ambient
        # OpenAI credential must never be a default for a local server or proxy.
        self.key = os.getenv("MODEL_API_KEY")
        if self.key is None and self.base_url == "https://api.openai.com/v1":
            self.key = os.getenv("OPENAI_API_KEY")
        text_only = "gpt-oss" in metrics.model.lower() or os.getenv("PLE_TEXT_ONLY") == "1"
        self.vision = not text_only
        self.role = "intake"
        self.reserved_calls = 0
        self.budget_stopped = False
        metrics.max_calls = max_calls
        metrics.token_budget = int(os.getenv("PLE_TOKEN_BUDGET", "1500000"))
        claude = "claude" in metrics.model.lower()
        self.output_limit = int(os.getenv("PLE_MAX_OUTPUT_TOKENS", "32000" if claude else "8192"))
        if metrics.token_budget < 1 or self.output_limit < 1:
            raise ValueError("Token limits must be positive.")
        local = os.getenv("MODEL_API", "").startswith("openai-compatible/")
        self.local_gemma = local and metrics.model == "atlas-ple-gemma"
        self.structured_turns = local and os.getenv("PLE_STRUCTURED_TURNS") == "1"
        self.limit_field = "max_tokens" if claude or text_only or local else "max_completion_tokens"

    def remaining(self):
        left = self.session.time_left()
        return 1800 if left is None else left - 8

    async def ask(self, messages, *, response_format=None):
        if self.budget_stopped:
            raise EndpointBudgetStop
        for attempt in range(4):
            remaining = self.remaining()
            if self.metrics.calls + self.reserved_calls >= self.max_calls or remaining <= 0:
                raise BudgetReached
            # Usage arrives after dispatch. This threshold limits further calls,
            # including retries, but cannot pre-price an unseen input or image.
            tokens_left = self.metrics.token_budget - self.metrics.prompt_tokens - self.metrics.completion_tokens
            if tokens_left <= 0:
                self.metrics.stop_reason = "token_budget"
                raise BudgetReached
            outgoing = list(messages)
            if not self.vision:
                outgoing = [self.text_only(m) for m in outgoing]
            if self.local_gemma:
                outgoing = _gemma_messages(outgoing)
            if "claude" in self.metrics.model.lower():
                for i in {0, len(outgoing) - 1}:
                    content = outgoing[i]["content"]
                    if isinstance(content, str) and content:
                        outgoing[i] = {**outgoing[i], "content": [
                            {"type": "text", "text": content, "cache_control": {"type": "ephemeral"}}
                        ]}
            self.metrics.calls += 1
            counts = self.metrics.role_calls
            counts[self.role] = counts.get(self.role, 0) + 1
            if not self.metrics.role_path or self.metrics.role_path[-1] != self.role:
                self.metrics.role_path.append(self.role)
            request = {"model": self.metrics.model, "messages": outgoing,
                       self.limit_field: min(self.output_limit, tokens_left)}
            if response_format is not None:
                self.metrics.structured_calls += 1
                request.update(response_format=response_format, temperature=0)
            try:
                response = await asyncio.wait_for(self.client.post(
                    self.base_url + "/chat/completions", json=request,
                    headers={"Authorization": "Bearer " + self.key} if self.key else {},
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
                    if choices and (choices[0].get("finish_reason") == "content_filter" or
                                    (choices[0].get("message") or {}).get("refusal")):
                        self.metrics.stop_reason = "model_refusal"
                        raise RuntimeError("Model declined the request. Human review required.")
                    if choices and choices[0].get("finish_reason") == "stop":
                        content = choices[0]["message"].get("content")
                        if isinstance(content, str) and content.strip():
                            return content
                    if choices and choices[0].get("finish_reason") == "length":
                        self.metrics.truncated_replies += 1
                    raise IncompleteReply("The reply was incomplete. Split the next action into smaller steps.")
                self.metrics.last_http_error = response.status_code
                if response.status_code == 402:
                    self.budget_stopped = True
                    self.metrics.stop_reason = "endpoint_budget"
                    raise EndpointBudgetStop
                if (response.status_code == 400 and self.limit_field == "max_completion_tokens"
                        and self.limit_field in response.text
                        and re.search(r"unsupported|not supported|unrecognized|unknown parameter", response.text, re.I)):
                    self.limit_field = "max_tokens"
                    continue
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
