"""Bind explicit interval power and energy equations to a declared workbook schema.

No calendar, rounding convention or workbook address is assumed. Only exact
equalities are supported here. A relative component balance is a separate rule.
"""
import re

from scenario_table import validate_scenarios


_HOURS = re.compile(r"(?<![\w.,+-])(\d{1,5}|\d{1,2},\d{3})(?:\.0+)?\s*(?:h|hrs?|hours?)\b", re.I)
_EXACT = re.compile(r"\b(?:exact (?:values|arithmetic|equality|calculations|sums|results|matches|numbers|comparisons)"
                    r"|(?:must|shall) (?:be|match|agree) exact(?:ly)?|zero (?:absolute )?tolerance"
                    r"|no (?:rounding|tolerance)|(?:tolerances?|errors?) (?:are|is) zero"
                    r"|(?:equalities|checks|calculations|results) are exact)\b", re.I)
_CONFLICT = re.compile(r"\b(?:either|unless|except|instead|optional|approximately|estimate|ignore|obsolete"
                       r"|example|superseded|alternative|override|uncertain|unresolved|not|never|if)\b|[±%]", re.I)
_PRODUCT = r"(?:\*|×|[xX]|times|multiplied by)"
_NAMES = r"(?<![a-zA-Z0-9_]){}(?![a-zA-Z0-9_])"
_COUNTS = dict(zip("one two three four five six seven eight nine ten eleven twelve".split(), range(1, 13)))
_COUNT = re.compile(r"\b(\d{1,3}|" + "|".join(_COUNTS) + r") (?:\w+ ){0,4}"
                    r"(?:readings|components|loads|columns|meters|motors)\b", re.I)


def needs_energy_review(text):
    """Recognize an exact integration request even when its operands are unresolved."""
    return bool(_EXACT.search(text) and re.search(r"\bkWh\b|\w+kWh\b|annual energy", text, re.I)
                and re.search(r"\b(?:sum|integrate|summing|summed)\b", text, re.I)
                and re.search(r"(?:\btimes\b|multiplied by|×|(?<!\*)\*(?!\*))", text, re.I))


def _mentions(text, names):
    return [name for name in names if re.search(_NAMES.format(re.escape(name)), text)]


def _components(sentences, total, parts):
    """Accept either an explicit list or an exhaustive count of measured columns."""
    valid = []
    for i, sentence in enumerate(sentences):
        if not _mentions(sentence, [total]):
            continue
        if not re.search(r"\b(?:sum|add|plus|combined)\b|\+", sentence, re.I):
            continue
        if not re.search(r"\b(?:equals?|is|as|add|combine|totals?)\b|=", sentence, re.I):
            continue
        mentioned = _mentions(sentence, parts)
        counts = _COUNT.findall(sentence)
        if any((int(n) if n.isdigit() else _COUNTS[n.lower()]) != len(parts) for n in counts):
            raise ValueError("Component count differs from the schema")
        if mentioned and len(mentioned) != len(parts):
            raise ValueError("Only part of the electrical load is named")
        if (mentioned or counts) and not re.search(r"[-*/×]|\b(?:minus|subtract|less|double)\b", sentence):
            # Extra terms, multipliers and repeated operands would change the equation.
            stated = re.findall(r"\b[A-Za-z_]\w*kW\b", sentence)
            if any(k not in [total, *parts] for k in stated) or len(stated) != len(set(stated)):
                raise ValueError("Unknown or repeated power term")
            if re.search(r"\d", re.sub(r"\b\w+kW\b", "", _COUNT.sub("", sentence), flags=re.I)):
                raise ValueError("Unsupported numeric adjustment")
            valid.append(i)
    row, = valid
    return row


def _location(sentence, keyed):
    sheets = _mentions(sentence, list(keyed))
    cells = re.findall(r"\b[A-Z]{1,2}[1-9][0-9]{0,4}\b", sentence)
    keys = [(s, k) for s in (sheets or keyed) for k in _mentions(sentence, keyed[s])
            if k.lower().endswith("kwh")]
    if len(sheets) == 1 and len(cells) == 1 and not keys:
        return {"sheet": sheets[0], "cell": cells[0], "atol_kwh": 0}
    if len(keys) == 1 and not cells and len(sheets) <= 1:
        return {"sheet": keys[0][0], "key": keys[0][1], "atol_kwh": 0}
    raise ValueError("Missing or ambiguous annual energy target")


def _derive(text, workbook):
    table, = [s for s in workbook["sheets"] if s.get("numeric_columns")]
    columns = table["numeric_columns"]
    if set(table["columns"]) != set(columns):
        return None
    keyed = {s["name"]: s.get("numeric_keys", []) for s in workbook["sheets"] if "required_keys" in s}
    durations = [c for c in columns if re.search(r"(?:^|_)(?:hours|hrs|hr|h)$", c, re.I)]
    powers = [c for c in columns if c.endswith("kW")]
    if not keyed or len(durations) != 1 or len(powers) < 2:
        return None
    duration = durations[0]
    # The Markdown table establishes names, never the numerical requirements.
    prose = " ".join(" ".join(line.split()) for line in text.splitlines()
                     if not line.lstrip().startswith(("|", "#"))).replace(chr(96), "").replace("**", "")
    prose = " ".join(prose.split())
    if len(prose) > 20000 or not _EXACT.search(prose) or _CONFLICT.search(prose):
        return None
    hours, = {int(n.replace(",", "")) for n in _HOURS.findall(prose)}
    sentences = re.split(r"(?<=[.;!?])\s+", prose)
    if len(sentences) > 128:
        return None
    # Require an explicit annual time basis, separate from a row's duration.
    basis = next((s for s in sentences if _HOURS.search(s) and re.search(
        r"\b(?:total|sum|covers?|year|annual|exactly|add up)\b", s, re.I)), None)
    if not basis:
        return None
    products = []
    for i, s in enumerate(sentences):
        if not re.search(r"\b(?:sum|summing|integrate|total|aggregate|summed|accumulate)\b", s, re.I):
            continue
        for power in _mentions(s, powers):
            a, b = re.escape(duration), re.escape(power)
            if re.search(rf"\b(?:{a}\s*{_PRODUCT}\s*{b}|{b}\s*{_PRODUCT}\s*{a})\b", s, re.I):
                if (len(_mentions(s, powers)) != 1 or re.search(r"[+/\-]|\b(?:plus|minus|offset)\b", s)
                        or len(re.findall(r"[*×]|\b(?:x|times|multiplied by)\b", s, re.I)) > 1):
                    return None
                target = s
                if i + 1 < len(sentences) and re.match(
                        r"(?:write|save|record|store|put|report|enter) (?:this|it|the|annual|in|under)\b",
                        sentences[i + 1], re.I):
                    target += " " + sentences[i + 1]
                products.append((i, power, _location(target, keyed)))
    (index, total, location), = products
    parts = [c for c in powers if c != total]
    row = _components(sentences, total, parts)
    result = {"kind": "scenario_table", "tool": "verify_design", "path": workbook["path"],
              "member": workbook["member"], "sheet": table["name"], "header_row": "auto",
              "source": "Instruction, exact power sum and annual integration: " +
                        sentences[row][:220] + " " + basis[:180] + " " + sentences[index][:240],
              "numeric_columns": columns.copy(), "min_data_rows": table.get("min_data_rows", 1),
              "hours": duration, "annual_hours": hours, "hours_atol": 0, "components_kw": parts,
              "total_kw": total, "power_atol_kw": 0, "annual_energy": location}
    validate_scenarios(result)
    return result


def derive_scenario(text, workbook):
    """Abstain rather than derive an exact equation from a partial specification."""
    if not isinstance(text, str) or len(text) > 80000:
        return None
    try:
        return _derive(text, workbook)
    except (KeyError, TypeError, ValueError):
        return None
