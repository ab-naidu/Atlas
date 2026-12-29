"""Opt-in JSON format for regrading local rubric calls that returned no grade.

Only the request goes through this helper. The original grader reads the
model's reply unchanged. Keep this development utility separate from workers.
"""
import json


_SEPARATOR = "\n\nReturn JSON matching this schema:\n"


def _unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate object field")
    return fields


def _invalid_number(_):
    raise ValueError("Invalid JSON number")


_DECODER = json.JSONDecoder(object_pairs_hook=_unique, parse_constant=_invalid_number)


def _row(index=None):
    fields = {
        "index": {"type": "integer"},
        "score": {"type": "number", "minimum": 0, "maximum": 1},
        "passed": {"type": "boolean"},
        "evidence": {"type": "string"},
        "reason": {"type": "string"},
    }
    if index is not None:
        fields["index"]["const"] = index
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def _envelope(array):
    return {"type": "object", "properties": {"grades": array}, "required": ["grades"],
            "additionalProperties": False}


def response_format(prompt: str) -> dict:
    """Read the two JSON headers only. The candidate body is opaque."""
    if not isinstance(prompt, str):
        raise ValueError("Expected a rubric message")
    header, end = _DECODER.raw_decode(prompt)
    if (not isinstance(header, dict) or set(header) != {"task_prompt", "criteria"}
            or not isinstance(header["task_prompt"], str)
            or not prompt.startswith(_SEPARATOR, end)):
        raise ValueError("Unrecognized rubric header")
    rubric, pos = _DECODER.raw_decode(prompt, end + len(_SEPARATOR))
    if (prompt[pos:pos + 1] != "\n"
            or rubric != _envelope({"type": "array", "items": _row()})):
        raise ValueError("Unexpected grade schema")
    criteria = header["criteria"]
    if not isinstance(criteria, list) or not 1 <= len(criteria) <= 256:
        raise ValueError("Unsupported criterion count")
    ids = [c.get("index") if isinstance(c, dict) else None for c in criteria]
    if (any(type(i) is not int or not 0 <= i < 1_000_000 for i in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Expected distinct integer criterion IDs")
    array = {"type": "array", "minItems": len(ids), "maxItems": len(ids),
             "prefixItems": [_row(i) for i in ids]}
    return {"type": "json_schema", "json_schema": {
        "name": "rubric", "strict": True, "schema": _envelope(array)}}


def format_request(raw: bytes, *, expected_system: str) -> bytes:
    """Accept only a local Gemma judge call with known system instructions."""
    request = _DECODER.decode(raw.decode("utf-8"))
    if (not isinstance(request, dict)
            or request.get("model") != "atlas-ple-gemma"
            or set(request) - {"model", "messages"} not in (
                {"max_tokens"}, {"max_completion_tokens"})):
        raise ValueError("Unexpected judge request")
    limit = request.get("max_tokens", request.get("max_completion_tokens"))
    if type(limit) is not int or not 1 <= limit <= 32000:
        raise ValueError("Unexpected judge limit")
    messages = request.get("messages")
    if (not isinstance(messages, list) or len(messages) != 2
            or not isinstance(expected_system, str) or not expected_system
            or messages[0] != {"role": "system", "content": expected_system}
            or not isinstance(messages[1], dict) or set(messages[1]) != {"role", "content"}
            or messages[1]["role"] != "user"):
        raise ValueError("Unexpected judge messages")
    request["response_format"] = response_format(messages[1]["content"])
    return json.dumps(request, allow_nan=False).encode("utf-8")
