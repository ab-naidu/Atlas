"""Rank only complete, feasible alternatives using the supplied project criteria.

Each metric must already use the same units in every option and bound. This
calculation does not authenticate sources, convert units or infer missing data.
"""

import math
import sys
from fractions import Fraction


def _text(value, field, limit=64):
    if (not isinstance(value, str) or not 1 <= len(value) <= limit
            or value.strip() != value or not value.isprintable()):
        raise ValueError(f"Supply a nonblank {field} of at most {limit} printable characters")
    return value


def _finite(value):
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


def _criteria(action):
    if (not isinstance(action, dict) or action.get("tool") != "rank_options"
            or set(action) - {"tool", "source", "objective", "direction", "constraints", "options"}):
        raise ValueError("Expected a rank_options action with only declared fields")
    _text(action.get("source"), "objective source", 240)
    objective = _text(action.get("objective"), "objective")
    if action.get("direction") not in ("min", "max"):
        raise ValueError("Specify direction min or max")
    constraints = action.get("constraints")
    if not isinstance(constraints, list) or not 1 <= len(constraints) <= 16:
        raise ValueError("Supply 1..16 explicit constraints")
    names = {objective.casefold(): objective}
    bounds = {}
    for rule in constraints:
        if not isinstance(rule, dict) or set(rule) != {"name", "op", "bound", "source"}:
            raise ValueError("Each constraint requires name, op, bound and source")
        name = _text(rule["name"], "metric name")
        _text(rule["source"], "constraint source", 240)
        if names.setdefault(name.casefold(), name) != name:
            raise ValueError("Use one exact spelling per metric")
        op, bound = rule["op"], rule["bound"]
        if op not in ("<=", ">=") or not _finite(bound):
            raise ValueError("Use <= or >= with a finite numeric bound")
        if (name, op) in bounds:
            raise ValueError(f"Duplicate constraint on {name} {op}")
        bounds[name, op] = bound
        if bounds.get((name, ">="), -math.inf) > bounds.get((name, "<="), math.inf):
            raise ValueError(f"Contradictory bounds on {name}")
    options = action.get("options")
    if not isinstance(options, list) or not 1 <= len(options) <= 256:
        raise ValueError("Supply 1..256 candidate options")
    return list(names.values())


def _margin(rule, values):
    value, bound = values[rule["name"]], rule["bound"]
    a, b = (bound, value) if rule["op"] == "<=" else (value, bound)
    # Mixed integer/float subtraction can erase a one-unit violation above
    # 2**53. Preserve the sign exactly before formatting the diagnostic.
    difference = Fraction(a) - Fraction(b)
    margin = int(difference) if difference.denominator == 1 else float(difference)
    return {**rule, "value": value, "margin": margin}


def rank_options(action: dict) -> dict:
    """Positive margins are headroom. Near misses sort by failure count then objective.

    A malformed contract raises ValueError. Incomplete options never participate
    in the ranking. IDs order the diagnostics only and never break an objective tie.
    """
    required = _criteria(action)
    objective, direction = action["objective"], action["direction"]
    seen = set()
    viable, rejected, incomplete = [], [], []
    for option in action["options"]:
        if not isinstance(option, dict) or set(option) - {"id", "values"}:
            raise ValueError("Each option requires an id and values")
        key = _text(option.get("id"), "option id")
        if key.casefold() in seen:
            raise ValueError(f"Duplicate option id {key}")
        seen.add(key.casefold())
        values = option.get("values", {})
        if not isinstance(values, dict) or len(values) > 64:
            raise ValueError("Supply values as a mapping of at most 64 metrics")
        if len({_text(name, "metric name").casefold() for name in values}) != len(values):
            raise ValueError(f"Duplicate metric on {key}")
        invalid = [name for name in required if name not in values]
        invalid.extend(name for name, value in values.items() if not _finite(value))
        if invalid:
            incomplete.append({"id": key, "missing_or_invalid": invalid[:4]})
            continue
        margins = [_margin(rule, values) for rule in action["constraints"]]
        violations = [m for m in margins if m["margin"] < 0]
        score = values[objective] if direction == "min" else -values[objective]
        if violations:
            rejected.append((len(violations), score, key, values[objective], violations))
        else:
            viable.append((score, key, values[objective], margins))

    viable.sort()
    best = [row for row in viable if row[0] == viable[0][0]]
    winner = best[0] if len(best) == 1 else None
    return {
        "source": action["source"], "objective": objective, "direction": direction,
        "decision": "selected" if winner else "tie" if best else "no_feasible",
        "selected": winner[1] if winner else None,
        "objective_value": best[0][2] if best else None,
        "feasible": len(viable), "infeasible": len(rejected), "incomplete": len(incomplete),
        "tie_count": len(best) if len(best) > 1 else 0,
        "tied": [row[1] for row in best[:8]] if len(best) > 1 else [],
        "margins": winner[3] if winner else [],
        "near_misses": [
            {"id": key, "objective_value": value, "violation_count": count, "violations": failures[:2]}
            for count, _, key, value, failures in sorted(rejected)[:3]
        ],
        "incomplete_examples": incomplete[:3],
    }
