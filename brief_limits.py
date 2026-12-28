"""Validate exact permit citations against a narrow, line-oriented brief grammar.

This establishes the cited numbers, scope and units only. It cannot establish
candidate measurements, physical unit conversions or document authenticity.
"""

from decimal import Decimal
import re

from feasible_options import _criteria


_NAME = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
_NUMBER = r"[+-]?(?:[0-9]{1,16}|[0-9]{1,3}(?:,[0-9]{3}){1,5})(?:\.[0-9]{1,12})?"
_UNIT = r"[A-Za-z]{1,32}(?:\^?[23])?(?:/(?:s|sec|second|min|minute|h|hr|hour|d|day|yr|year))?"
_RULE = re.compile(
    rf"(?:(?P<label>(?i:current|revised|superseded|original)) (?i:permit): )?"
    rf"(?P<asset>{_NAME}) (?P<name>{_NAME}) (?P<op><=|>=) (?P<bound>{_NUMBER}) "
    rf"(?P<unit>{_UNIT})\.?", re.ASCII)
_CONTEXT = re.compile(
    r"\b(?:examples?|samples?|illustrations?|illustrative|hypothetical|draft|proposed|optional|"
    r"conditional|if|unless|when|assuming|provided that|pending approval|ignore|disregard|"
    r"invalid|obsolete|superseded|expired|historical|quotes?|quoted|do not use|"
    r"(?:old|prior|previous|original) permits?)\b"
    r"|\bfor instance\b|\be\.g\.|[\x60~]{3}|^\s*[>\"'“‘]|<!--", re.I | re.ASCII)
_LIMIT = re.compile(r"\b(?:permits?|limits?|maximum|minimum|at most|at least|cap)\b", re.I | re.ASCII)


def _permitted(brief, asset):
    if not isinstance(asset, str) or not re.fullmatch(_NAME, asset) or _CONTEXT.search(asset):
        raise ValueError("Supply a single explicit asset identifier")
    if not isinstance(brief, str) or not 1 <= len(brief) <= 80000 or "\x00" in brief:
        raise ValueError("Supply the original bounded brief")
    lines = brief.replace("\r\n", "\n").split("\n")
    if len(lines) > 3000 or any(len(line) > 4096 for line in lines):
        raise ValueError("Brief exceeds line bounds")

    current, originals, explicit = {}, set(), set()
    mentions = re.compile(rf"(?<![A-Za-z0-9_-]){re.escape(asset)}(?![A-Za-z0-9_-])", re.I | re.ASCII)
    for index, line in enumerate(lines, 1):
        match = _RULE.fullmatch(line)
        if not match:
            # Unsupported context could qualify an otherwise valid-looking
            # standalone clause. Abstain instead of guessing its scope.
            unsupported = re.search(r"[<>≤≥]", line) or (_LIMIT.search(line) and re.search(r"\d", line))
            if _CONTEXT.search(line) or (mentions.search(line) and unsupported):
                raise ValueError(f"Ambiguous permit context or unsupported clause at line {index}")
            continue
        if match["asset"].casefold() != asset.casefold():
            continue
        if match["asset"] != asset or len(line) > 240:
            raise ValueError(f"Ambiguous asset spelling or excessive citation at line {index}")
        key = match["name"], match["op"]
        status = (match["label"] or "").lower()
        if status == "superseded":
            continue
        if status == "original":
            originals.add(key)
            continue
        if status:
            explicit.add(key)
        if key in current:
            raise ValueError(f"Multiple active clauses for {key[0]} {key[1]}")
        current[key] = (index, line, match["unit"], Decimal(match["bound"].replace(",", "")))
    if not current or originals - explicit:
        raise ValueError("No unambiguous current limits for this asset")
    return current


def ground_ranking(brief, ranking, asset):
    """Return ordinary constraints and one-based evidence in canonical metric/op order.

    A source is exactly one complete original line. Historical clauses never
    override an active clause. An original requires an explicit replacement.
    """
    current = _permitted(brief, asset)
    rules = ranking.get("constraints") if isinstance(ranking, dict) else None
    if not isinstance(rules, list) or not 1 <= len(rules) <= 16:
        raise ValueError("Supply 1..16 cited constraints")
    ordinary = []
    for rule in rules:
        if not isinstance(rule, dict) or set(rule) != {"name", "op", "bound", "unit", "source"}:
            raise ValueError("Each grounded constraint needs name, op, bound, unit and source")
        ordinary.append({k: v for k, v in rule.items() if k != "unit"})
    normalized = {**ranking, "constraints": ordinary}
    _criteria(normalized)
    supplied = {(r["name"], r["op"]): r["unit"] for r in rules}
    if supplied.keys() != current.keys():
        raise ValueError("Cite every active limit for the selected asset exactly once")
    ordinary.sort(key=lambda r: (r["name"], r["op"]))
    evidence, units = [], {}
    for rule in ordinary:
        key = rule["name"], rule["op"]
        index, line, unit, bound = current[key]
        if (rule["source"] != line or supplied[key] != unit or Decimal(str(rule["bound"])) != bound
                or units.setdefault(key[0], unit) != unit):
            raise ValueError(f"Check full source, bound and consistent metric units against line {index}")
        evidence.append({"name": key[0], "op": key[1], "unit": unit, "line": index})
    return normalized, evidence
