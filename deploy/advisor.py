"""Optional prioritization of a fixed engineer checklist using only aggregate diagnostics."""

import json
import os
import re
import time
from urllib.parse import urlsplit

import httpx


class AdvisorError(RuntimeError):
    """Safe to display to the operator without including endpoint or project details."""


STEPS = {
    "revision": "Match the source revision and issue date to the engineer's approved brief.",
    "coverage": "Compare the required tables, headings and row counts against the issued package.",
    "units": "Check each source unit and conversion factor against the target unit.",
    "mismatch": "Recompute each differing quantity from its source and check the allowed tolerance.",
    "inconclusive": "Resolve missing inputs and recalculate uncached formulas before repeating the check.",
    "sampling": "Independently recompute a representative passing quantity from the original records.",
    "scope": "Identify any governing constraints outside the automatic checks for manual review.",
}


def _diagnostics(summary):
    status = summary.get("status")
    tables = summary.get("tables")
    outcomes = summary.get("calculations")
    if type(tables) is not int or not 1 <= tables <= 24 * 48:
        raise ValueError
    if not isinstance(outcomes, list) or not 1 <= len(outcomes) <= 12:
        raise ValueError
    if any(type(value) is not str or value not in {"mismatch", "inconclusive", "pass"}
           for value in outcomes):
        raise ValueError
    expected = "checked" if all(value == "pass" for value in outcomes) else "hold"
    if status != expected or summary.get("human_review_required") is not True:
        raise ValueError
    return {"status": expected, "tables": tables, "calculations": list(outcomes)}


def _configuration():
    base = os.environ["ATLAS_MODEL_BASE_URL"].rstrip("/")
    model = os.environ["ATLAS_MODEL_NAME"]
    key = os.environ["ATLAS_MODEL_KEY"]
    parts = urlsplit(base)
    if (parts.scheme != "https" or not parts.hostname or "@" in parts.netloc
            or not parts.path.endswith("/v1") or re.search(r"[\\?#\s\x00-\x1f]", base)):
        raise ValueError
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9./:_-]{0,190}", model):
        raise ValueError
    if not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ValueError
    return httpx.URL(base + "/chat/completions"), model, key


def _request(url, key, payload):
    # The API returns a single JSON response. Bound the HTTP body before decoding it.
    headers = {"Authorization": "Bearer " + key, "Accept-Encoding": "identity"}
    deadline = time.monotonic() + 20
    with httpx.Client(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(12, connect=5)) as client:
        with client.stream("POST", url, headers=headers, json=payload) as response:
            if response.status_code != 200 or response.headers.get("content-encoding", "identity") != "identity":
                raise ValueError
            data = bytearray()
            for chunk in response.iter_bytes():
                if len(data) + len(chunk) > 16384 or time.monotonic() > deadline:
                    raise ValueError
                data.extend(chunk)
    return json.loads(data)


def _checklist(response, outcomes):
    choices = response["choices"]
    if not isinstance(choices, list) or len(choices) != 1 or choices[0]["finish_reason"] != "stop":
        raise ValueError
    message = choices[0]["message"]
    if message["role"] != "assistant" or message.get("tool_calls") or message.get("function_call"):
        raise ValueError
    content = message["content"]
    if not isinstance(content, str) or len(content) > 512:
        raise ValueError
    selected = json.loads(content)
    if not isinstance(selected, list) or not 2 <= len(selected) <= 4:
        raise ValueError
    if len(set(selected)) != len(selected) or any(step not in STEPS for step in selected):
        raise ValueError
    if set(selected) & {"mismatch", "inconclusive"} != set(outcomes) - {"pass"}:
        raise ValueError
    return "\n".join(f"{i}. {STEPS[step]}" for i, step in enumerate(selected, start=1))


def advise(summary: dict) -> str:
    """Return locally worded review steps. The model cannot change a verification outcome."""
    if os.getenv("ATLAS_ADVISOR_ENABLED") != "1":
        raise AdvisorError("The optional review assistant is disabled.")
    try:
        diagnostics = _diagnostics(summary)
    except (AttributeError, ValueError, TypeError):
        raise AdvisorError("A complete local verification report is required.") from None
    try:
        url, model, key = _configuration()
    except (KeyError, ValueError, httpx.InvalidURL):
        raise AdvisorError("Check the review assistant configuration.") from None

    prompt = (
        "Prioritize specific next steps for an engineer using only these check outcomes. "
        "Never approve the work. Return only a JSON array of two to four distinct step IDs, "
        "most urgent first. Include mismatch and inconclusive exactly when those outcomes occur. "
        "Choose from " + json.dumps(STEPS)
    )
    payload = {
        "model": model, "max_tokens": 192, "stream": False,
        "messages": [{"role": "system", "content": prompt},
                     {"role": "user", "content": json.dumps(diagnostics)}],
    }
    try:
        return _checklist(_request(url, key, payload), diagnostics["calculations"])
    except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise AdvisorError("Review guidance unavailable. Continue with manual engineering review.") from None
