"""Recognize a small, complete grammar of two-column quantity takeoffs.

Only a single absolute CSV or named-sheet XLSX destination, literal headers,
and positive count × per-item statements are accepted. Statements are separated
by periods, semicolons or newlines. Unknown clauses, unsupported conversions and
ambiguous quantities abstain. All returned source strings are verbatim spans.
The caller still controls write permissions and verifies the saved file.
"""

import re


_FLAGS = re.I | re.ASCII
_DESTINATION = re.compile(
    r"(?P<intro>(?:please )?(?:write|create|make|output|save|export|generate|prepare|(?:[a-z-]{1,18} ){1,4}needs?) "
    r"(?:[a-z-]{1,20} ){0,7})(?P<quote>[\"'\x60]?)(?P<path>/[a-z0-9_./-]{1,240}\.(?:csv|xlsx))"
    r"(?P=quote)(?=$|[ ,])", _FLAGS)
_SHEET = re.compile(
    r"(?:(?:on|in|using|use|with) )?(?:the )?(?:worksheet|sheet) (?:(?:named|called) )?"
    r"(?:([\"'\x60])([a-z0-9][a-z0-9 _-]{0,30})\1|([a-z0-9][a-z0-9_-]{0,30}))(?=$|[ ,])", _FLAGS)
_QUANTITY = r"length|mass|weight|power|flow(?:[ _]?rate)?|connected[ _]?load"
_UNIT = r"[a-z0-9/^³_ ]{1,32}"
_HEADER = re.compile(
    r"(?:(?:with|using|use|containing) )?(?:exactly )?(?:(?:the|this|these) )?(?:exact )?"
    r"(?:(?:two|2) )?(?:(?:column )?headers?|columns?)(?: (?:must be|are|is|named))?"
    r"(?: exactly)?(?:: ?| )(?P<quote>[\"'\x60]?)(?P<id>[a-z][a-z0-9 _-]{0,47}?)"
    r"(?P<end>[\"'\x60]?)(?:, {0,4}| and )(?P<start>[\"'\x60]?)"
    rf"(?P<total>(?:total(?:[ _]?(?P<quantity>{_QUANTITY}))?|(?P<load>connected[ _]?load))"
    rf"(?:_(?P<suffix>[a-z0-9/^³_]{{1,32}})| ?\((?P<parens>{_UNIT})\)| ?\[(?P<brackets>{_UNIT})\]))"
    r"(?P=quote)(?=$|[ ,])", _FLAGS)
_SEQUENCE = r"(?:(?:the|this|that) )?(?:(?:listed|given|input|source|original) )?order(?: given| listed| shown)?"
_ORDER = re.compile(
    r"(?:(?:use |write |include )?one row (?:per|for each) [a-z][a-z0-9_-]{0,31}(?:,? |$))?"
    rf"(?P<ordered>(?:in |keep |preserve |use ){_SEQUENCE}|as (?:listed|given|shown))?", _FLAGS)
_CONVERSION = re.compile(
    rf"(?:convert|report|give|express|write|calculate) (?:the )?totals?(?: (?P<quantity>{_QUANTITY})s?)? "
    rf"(?:in|to) (?P<unit>{_UNIT})", _FLAGS)
_ROW_START = (
    r"(?P<label>[a-z0-9][a-z0-9_-]{0,31}(?: [a-z0-9][a-z0-9_-]{0,31}){0,3})"
    r"(?: (?:has|uses|contains|includes|requires|needs|feeds|supplies|serves|consists of) | {0,4}[:=] {0,4})")
_INTENT = re.compile(_ROW_START + r"[+-]?[0-9]{1,12}(?: [a-z][a-z-]{0,23}){0,3}"
                     r"(?:,? each | ?[x×] ?| (?:at|of|weighing|rated at) )", _FLAGS)
_UNCERTAIN_COUNT = re.compile(_ROW_START + r"(?:either |about |at least |up to )?[0-9]{1,12}"
                              r".{0,100}(?:\beach\b|\brated at\b|\bweighing\b|[x×] ?[0-9])", _FLAGS)
_ROW = re.compile(_ROW_START +
    r"(?P<count>[1-9][0-9]{0,6})(?: (?P<noun>[a-z][a-z-]{0,23}(?: [a-z][a-z-]{0,23})??))??"
    r"(?:,? each(?: (?P<before>of|at|rated(?: at)?|weighing|measuring|supplying))? "
    r"| ?[x×] ?| (?P<at>at|of|rated(?: at)?|weighing|measuring|supplying) )"
    rf"(?P<value>[0-9]{{1,12}}(?:\.[0-9]{{1,9}})?|\.[0-9]{{1,9}}) ?(?P<unit>{_UNIT}?)"
    r"(?P<each> each)?(?P<long> long)?", _FLAGS)
_LIMITERS = re.compile(
    r"\b(?:not|no|if|or|except|exclude|ignore|skip|plus|minus|extra|additional|spare|"
    r"round|rounded|add|subtract|waste|approx|about|estimated|adjusted|adjust|allowance|"
    r"maximum|minimum|only|instead|roughly|example|double|half|total|each|per|"
    r"conditional|optional|including|excluding|exclude[ds]?|discount|contingency|rounded|"
    r"adjustments?|approximat(?:e|ely)|reserve|deduct|revised|reduced|increased)\b", _FLAGS)
_NEUTRAL = {
    "all data is here", "use only write and finish actions", "no shell or input files",
    "finish with a brief summary", "all data is provided below", "data:", "data",
}
_SYSTEM = {"bin", "boot", "dev", "etc", "home", "lib", "lib64", "proc", "root",
           "run", "sbin", "sys", "usr", "var", "opt", "mnt", "windows", "users"}


# Unit symbols stay case-sensitive, especially the two distinct meanings of MW and mW.
_UNITS = {}
for _family, _items in {
    "length": {"mm": "millimeter millimetre", "cm": "centimeter centimetre", "m": "meter metre",
               "km": "kilometer kilometre", "ft": "foot feet", "inch": "in inches", "yard": "yd"},
    "mass": {"mg": "milligram", "g": "gram", "kg": "kilogram", "lb": "lbs pound", "oz": "ounce"},
    "power": {"mW": "milliwatt", "W": "w watt", "kW": "kw KW kilowatt", "MW": "megawatt"},
    "flow": {"L/s": "l/s L/sec l/sec", "L/min": "l/min", "m^3/s": "m3/s m³/s",
             "m^3/h": "m3/h m³/h", "gallon/minute": "gpm US_gpm US_gal/min US_gallons_per_minute"},
}.items():
    for _canonical, _aliases in _items.items():
        for _symbol in [_canonical, *_aliases.split()]:
            _UNITS[_symbol] = (_family, _canonical)
            if len(_symbol) >= 4 and _symbol.isalpha() and _symbol not in {"foot", "feet", "inches"}:
                _UNITS[_symbol + "s"] = (_family, _canonical)


def _unit(token, quantity=None):
    token = token.replace(" ", "_")
    if token.lower() in ("gpm", "us_gpm", "us_gal/min", "us_gallons_per_minute"):
        token = token.lower().replace("us_", "US_")
    elif token.isalpha() and len(token) >= 4:
        token = token.lower()
    family, symbol = _UNITS[token]
    if quantity:
        expected = quantity.lower().replace("_", "").replace(" ", "")
        if family != {"weight": "mass", "flowrate": "flow", "connectedload": "power"}.get(expected, expected):
            raise ValueError("Header quantity conflicts with unit")
    return family, symbol, token in {"gpm", "gallon/minute"}


def _tail(text):
    return text.strip().removeprefix(",").strip()


def _destination(lines, *, intent_only=False):
    paths = [i for i, line in enumerate(lines) if re.search(r"\.(?:csv|xlsx)\b", line, _FLAGS)]
    if len(paths) != 1:
        return None
    i, = paths
    # A declared header may precede the destination. Only move it if the
    # entire prefix is a header, without other requests or file references.
    before, separator, after = lines[i].rpartition(" in /")
    if separator and _HEADER.fullmatch(before):
        lines[i] = "Write /" + after
        lines.append(before)
    match = _DESTINATION.match(lines[i])
    if not match or _LIMITERS.search(match["intro"]) or len(re.findall(r"\.(?:csv|xlsx)\b", lines[i], _FLAGS)) != 1:
        return None
    path = match["path"]
    parts = path[1:].split("/")
    if len(parts) < 2 or parts[0].lower() in _SYSTEM or any(
            not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,80}", piece) or piece.endswith(".")
            for piece in parts):
        return None
    intro_order = re.search(rf"\bin {_SEQUENCE}\b", match["intro"], _FLAGS)
    if not intent_only and re.search(
            r"\b(?:reverse|ascending|descending|sorted|alphabetical|adjusted|discounted)\b", match["intro"], _FLAGS):
        return None
    if intro_order:
        lines.append(intro_order[0])
    lines[i] = _tail(lines[i][match.end():])
    lead = re.match(rf"in {_SEQUENCE}(?=,? (?:with|using|containing) )", lines[i], _FLAGS)
    if lead:
        lines.append(lead[0])
        lines[i] = _tail(lines[i][lead.end():])
    return path


def _schema(lines, *, intent_only=False):
    """Consume the destination, optional sheet and column declarations in any sentence order."""
    path = _destination(lines, intent_only=intent_only)
    if not path:
        return None
    sheet = header = None
    for i, line in enumerate(lines):
        for _ in range(2):
            named = _SHEET.match(line)
            columns = _HEADER.match(line)
            if named:
                if sheet is not None:
                    return None
                sheet = named[2] or named[3]
                if sheet != sheet.strip():
                    return None
                line = _tail(line[named.end():])
            elif columns:
                if header or columns["id"].strip() != columns["id"] or _LIMITERS.search(columns["id"]):
                    return None
                if columns["id"].lower() == columns["total"].lower():
                    return None
                if columns["end"] or columns["start"]:
                    if not columns["quote"] or columns["end"] != columns["quote"] or columns["start"] != columns["quote"]:
                        return None
                if re.search(r"\b(?:quantity|count|amount|mass|length|power|value|cost|price|total)\b",
                             columns["id"].replace("_", " "), _FLAGS):
                    return None
                header = columns
                tail = line[header.end():]
                line = re.sub(r"^and ", "", _tail(tail), flags=_FLAGS)
                if tail.startswith(",") and not (_ORDER.fullmatch(line) or _SHEET.match(line)):
                    return None
            else:
                break
        lines[i] = line
    if not header:
        return None
    return path, sheet, header


def _presentation(lines, header, rows, target):
    """Validate supplemental prose against the data, never discard unknown instructions."""
    kind = re.sub(r"(?:[ _-]id)$", "", header, flags=_FLAGS)
    key = re.escape(kind)
    identifier = rf"(?:the )?{key} (?:ids|identifiers|codes|names)"
    nouns = {(r["noun"] or "").lower().removesuffix("s") for r in rows}
    ordered = whole = False
    for line in lines:
        if re.fullmatch(rf"(?:list|keep|show) (?:the )?{key}(?:es|s)? as (?:listed|given|shown)", line, _FLAGS):
            ordered = True
            continue
        if (re.fullmatch(r"(?:prepare|create|generate) (?:a |the )?(?:[a-z-]{1,24} )?"
                         r"(?:schedule|inventory|manifest|takeoff|equipment list)", line, _FLAGS)
                and not _LIMITERS.search(line)):
            continue
        if re.fullmatch(rf"(?:list|use|keep) {identifier} in (?:the )?(?:listed |given |input )?order"
                        r"(?: given| shown)?(?: and use integer totals)?", line, _FLAGS):
            ordered = True
            whole |= line.lower().endswith("integer totals")
            continue
        if re.fullmatch(r"(?:use|write|report) (?:only )?(?:integer|whole number) totals", line, _FLAGS):
            whole = True
            continue
        # Accept a redundant description only if the identifier and the quantity
        # agree with the exact headers. Neither an adjustment nor a rounding
        # convention can be inferred from a request for whole units.
        columns = re.fullmatch(
            rf"(?:use|put|show) {identifier} in (?:the )?first column and (?:the )?(?:combined|total) "
            rf"(?:(?P<noun>[a-z-]{{1,24}}) )?(?P<quantity>{_QUANTITY}) in (?P<whole>whole )?"
            rf"(?P<unit>{_UNIT}) in (?:the )?second(?: column)?", line, _FLAGS)
        if columns:
            if columns["noun"] and nouns != {columns["noun"].lower()}:
                return None
            if _unit(columns["unit"], columns["quantity"])[1] != target:
                return None
            whole |= bool(columns["whole"])
            continue
        total = re.fullmatch(
            rf"(?:calculate|compute|report) (?:the )?sum of (?:the )?(?P<rated>rated )?"
            rf"(?P<quantity>{_QUANTITY})s? in (?P<unit>{_UNIT}) (?:for each|per) {key}", line, _FLAGS)
        if total:
            if total["rated"] and not all((r["at"] or r["before"] or "").lower().startswith("rated") for r in rows):
                return None
            if _unit(total["unit"], total["quantity"])[1] != target:
                return None
            continue
        return None
    return ordered, whole


def _extract(lines):
    schema = _schema(lines)
    if schema is None:
        return None
    path, sheet, header = schema
    if path.lower().endswith(".xlsx") != (sheet is not None):
        return None
    columns = [header["id"], header["total"]]
    quantity = header["quantity"] or header["load"]
    family, symbol, bare_gpm = _unit(
        header["suffix"] or header["parens"] or header["brackets"], quantity)
    connected = quantity and quantity.lower().startswith("connected")
    order = None
    rows, labels, units = [], set(), {symbol}
    descriptions, sources = [], []
    us_gpm = False
    for line in lines:
        if not line or line.lower() in _NEUTRAL:
            continue
        if line.lower() == "gpm means us gallons per minute":
            us_gpm = True
            continue
        ordering = _ORDER.fullmatch(line)
        if ordering:
            order = order or bool(ordering["ordered"])
            continue
        conversion = _CONVERSION.fullmatch(line)
        if conversion:
            _, target, bare = _unit(conversion["unit"], conversion["quantity"])
            if symbol != target:
                return None
            bare_gpm |= bare
            continue
        row = _ROW.fullmatch(line)
        if not row:
            descriptions.append(line)
            continue
        if bool(row["at"]) != bool(row["each"]):
            return None
        sources.append(row)
        label = row["label"]
        prefix = re.sub(r"(?:[ _-]id)$", "", header["id"], flags=_FLAGS) + " "
        if label.lower().startswith(prefix.lower()):
            label = label[len(prefix):]
        if (len(label) > 64 or label.lower() in labels or _LIMITERS.search(label)
                or _LIMITERS.search(row["noun"] or "") or len(rows) >= 64):
            return None
        count = int(row["count"])
        value = float(row["value"])
        if count > 1_000_000 or value <= 0 or len(row["value"].replace(".", "")) > 12:
            return None
        dimension, source_unit, bare = _unit(row["unit"])
        relation = (row["before"] or row["at"] or "").lower()
        if (dimension != family or (row["long"] and family != "length")
                or (relation == "weighing" and family != "mass")
                or (relation == "supplying" and family not in {"flow", "power"})
                or (connected and not relation.startswith("rated"))):
            return None
        bare_gpm |= bare
        units.add(source_unit)
        labels.add(label.lower())
        rows.append({"label": label, "count": count, "value": value, "unit": source_unit, "source": line})
    if not rows or (bare_gpm and not us_gpm and len(units) > 1):
        return None
    qualifiers = _presentation(descriptions, columns[0], sources, symbol)
    if qualifiers is None:
        return None
    ordered, whole = qualifiers
    return {"path": path, "sheet": sheet, "columns": columns, "unit": symbol, "rows": rows,
            "ordered": bool(order or ordered), **({"whole_totals": True} if whole else {})}


def _lines(text):
    if not isinstance(text, str) or not 1 <= len(text) <= 8192:
        return []
    lines = [s.strip() for s in re.split(r"[;\r\n]|\.(?=\s|$)", text) if s.strip()]
    if len(lines) > 80 or any(len(line) > 512 for line in lines):
        return []
    return lines


def requested_table_path(text: str) -> str | None:
    """Recognize the intent even when the row data cannot safely lock a contract.

    This weaker signal can trigger human review. It never authorizes a write.
    """
    lines = _lines(text)
    schema = _schema(lines, intent_only=True)
    if not schema:
        return None
    path, _, _ = schema
    if any(_INTENT.match(line) or _UNCERTAIN_COUNT.match(line) for line in lines):
        return path
    return None


def extract_brief(text: str) -> dict | None:
    """Abstain unless every statement fits the bounded grammar."""
    lines = _lines(text)
    if not lines:
        return None
    try:
        return _extract(lines)
    except (KeyError, ValueError):
        return None
