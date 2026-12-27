"""Extract declared, repeated ZIP members and explicit Markdown workbook schemas.

No inference from extensions or example output. The caller resolves the outer
destination. A sheet needs an explicit role and a matching required-fields row.
"""

from copy import deepcopy
import re


_DECL = re.compile(
    r"(?P<path>/?[A-Za-z0-9_./-]{1,240}\.zip)\s{1,8}(?:containing|with)\s{0,6},?\s{0,6}"
    r"for each\b[^{}.:;]{1,96}?\b(?P<var>[a-z][a-z0-9_]{0,19}) +in +\{(?P<items>[^{}]{1,512})\} *:",
    re.I | re.ASCII)
_ENTRY = re.compile(r"^ *(?:(?:[0-9]{1,2}[.)]|[-+*]) +)?(?:\*\*)?`([^`]{1,240}\.[A-Za-z0-9]{1,8})`(?:\*\*)?(.*)$")
_HEAD = re.compile(r"^#{1,6} +`([^`]{1,240})` *$")
_CODE = re.compile(r"`([^`\n]{1,128})`")
_MINIMUM = re.compile(r"\b(?:at least|minimum(?: of)?) +([1-9][0-9]{0,4}) +(?:data )?rows?\b", re.I)
_NUMERIC = re.compile(
    r"\b(?:every|each|all)(?: one of)?(?: the| these| required| listed){0,3} columns? "
    r"(?:(?:must|shall) be |is |are )?(?:numeric(?:al)?|populated with (?:a number|numbers|numeric values?))\b",
    re.I)


def _unique(values):
    if not values or len({v.casefold() for v in values}) != len(values):
        raise ValueError("Missing or ambiguous names")
    return values


def _ref(start, end):
    return f"L{start + 1}" if end == start + 1 else f"L{start + 1}-L{end}"


def _fields(cell):
    # Inline explanations can name allowed tokens in parentheses. Only top-level
    # comma-separated code spans are fields.
    text = []
    depth = 0
    code = False
    for ch in cell:
        if ch == "`":
            code = not code
        if not code and ch == "(":
            depth += 1
        elif not code and ch == ")":
            depth -= 1
            if depth < 0:
                raise ValueError("Unmatched parenthesis")
        elif depth == 0:
            text.append(ch)
    if depth or code:
        raise ValueError("Unclosed annotation")
    labels = []
    for part in "".join(text).split(","):
        field = _CODE.fullmatch(part.strip().removeprefix("and "))
        if not field or not field[1].strip() or field[1].strip() != field[1]:
            raise ValueError("Require explicit column names")
        labels.append(field[1])
    if len(labels) > 128:
        raise ValueError("Too many columns")
    return _unique(labels)


def _roles(prose):
    keys, tables, numeric = [], [], set()
    for sentence in re.split(r"[.;]", prose.replace("**", "")):
        kv = re.search(r"\b(?:is|are) (?:a )?(?:two[- ]column )?key\s*[/\-]\s*value sheets?\b", sentence, re.I)
        table = re.search(r"\bis (?:a |the )?table with a header row\b", sentence, re.I)
        if kv:
            if table or re.search(r"\bkey in column (?!A\b)", sentence, re.I):
                raise ValueError("Unsupported key/value layout")
            names = _CODE.findall(sentence[:kv.start()])
            keys.extend(names)
            if re.search(r"\bkey in column A and (?:a )?(?:number|numeric value)"
                         r"(?: \(or,? [^()]{1,180}tokens?[^()]*\))? in column B\b", sentence, re.I):
                numeric.update(names)
        elif table:
            name, = _CODE.findall(sentence[:table.start()])
            tables.append(name)
    _unique(keys + tables)
    if len(tables) != 1 or len(keys) > 47:
        raise ValueError("Need one explicit data table")
    return keys, tables[0], numeric


def _key_types(sheet, values, numeric):
    # Only an explicit list of alternative literal tokens establishes an enum.
    choices, annotated = {}, set()
    for key, body in re.findall(r"`([^`]+)`\s*\(([^()]+)\)", values.replace("**", "")):
        if key not in sheet["required_keys"]:
            continue
        annotated.add(key)
        body = re.split(r",\s+and (?:it )?(?:must|shall)\b", body, maxsplit=1, flags=re.I)[0]
        tokens = _CODE.findall(body)
        if (len(tokens) >= 2 and re.fullmatch(r"T(?:\s*,\s*T)*\s*,?\s+or\s+T",
                                              _CODE.sub("T", body).strip())):
            choices[key] = _unique(tokens)
    if choices:
        sheet["token_choices"] = choices
    if numeric:
        numbers = [k for k in sheet["required_keys"] if k not in annotated]
        if numbers:
            sheet["numeric_keys"] = numbers


def _constraints(sheet, notes, description):
    # Description-level rules apply only to the explicitly named single table.
    sources = [notes]
    if len(re.findall(r"\btable\b", description, re.I)) == 1:
        sources.append(re.split(r"\btable\b", description, flags=re.I)[1])
    minimums = set()
    for source in sources:
        text = source.replace("**", "")
        if re.search(r"\b(?:not|except|unless|optional|if|non-numeric|or blank)\b", text, re.I):
            continue
        minimums.update(int(n) for n in _MINIMUM.findall(text))
        if _NUMERIC.search(text):
            sheet["numeric_columns"] = sheet["columns"].copy()
    if minimums:
        if len(minimums) != 1 or max(minimums) > 10000:
            raise ValueError("Conflicting or excessive minimums")
        sheet["min_data_rows"] = minimums.pop()


def _workbook(lines, member, description, refs):
    start, = [i for i, line in enumerate(lines) if (m := _HEAD.fullmatch(line.strip())) and m[1] == member]
    stop = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("#")), len(lines))
    header, = [i for i in range(start + 1, stop) if re.fullmatch(
        r"\| *sheet *\| *required keys */ *columns(?: *\([^|]*\))? *\|", lines[i].strip(), re.I)]
    if header + 1 >= stop or not re.fullmatch(r"\|(?: *:?-{2,}:? *\|){2}", lines[header + 1].strip()):
        raise ValueError("No schema table separator")
    keys, table, numeric = _roles(" ".join(" ".join(lines[start + 1:header]).split()))
    result = []
    cursor = header + 2
    while cursor < stop and lines[cursor].lstrip().startswith("|"):
        left, name, fields, right = lines[cursor].strip().split("|")
        token = _CODE.fullmatch(name.strip())
        if left or right or not token or len(token[1]) > 31:
            raise ValueError("Malformed schema row")
        name = token[1]
        values, *tail = re.split(r"[—–]|\s-\s", fields, maxsplit=1)
        labels = _fields(values)
        sheet = {"name": name}
        if name == table:
            sheet["columns"] = labels
            _constraints(sheet, tail[0] if tail else "", description)
        elif name in keys:
            sheet["required_keys"] = labels
            _key_types(sheet, values, name in numeric)
        else:
            raise ValueError("Unknown sheet role")
        result.append(sheet)
        cursor += 1
    if set(_unique([s["name"] for s in result])) != set(keys + [table]):
        raise ValueError("Incomplete worksheet declarations")
    refs.append(_ref(start, cursor))
    return result


def _extract(lines):
    clean = [" ".join(line.replace("**", "").replace("`", "").split()) for line in lines]
    plain = " ".join(clean)
    match, = list(_DECL.finditer(plain))
    path, variable, items = match.groups()
    lead = plain[max(0, match.start() - 140):match.start()]
    if (not re.search(r"\b(?:produce|provide|write|create|submit|deliver|save|return|prepare|output|deliverable)\b[^.?!;]{0,100}$", lead, re.I)
            or re.search(r"\b(?:not|never|example|optional|instead)\b[^.?!;]{0,100}$", lead, re.I)
            or ".." in path.split("/") or "//" in path):
        return None
    names = _unique([item.strip() for item in items.split(",")])
    if not 2 <= len(names) <= 24 or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,40}", n) for n in names):
        return None
    marker = re.compile(r"(?<![a-zA-Z0-9])" + re.escape(variable) + r"(?![a-zA-Z0-9])")
    cursor = 0
    for i, line in enumerate(clean):
        length = len(line)
        if cursor + length >= match.end():
            start = i + 1
            break
        cursor += length + 1
    refs = [f"L{start}"]
    end = next((i for i in range(start, len(lines)) if lines[i].lstrip().startswith("#")), len(lines))
    entries = [(i, m) for i in range(start, end) if (m := _ENTRY.fullmatch(lines[i]))
               and (not lines[i].lstrip().startswith("`") or not m[2].strip()
                    or m[2].strip().startswith(("—", "–", "-", ":")))]
    repeated, common = [], []
    for j, (i, entry) in enumerate(entries):
        member, first = entry.groups()
        if any(not re.fullmatch(r"[A-Za-z0-9_][a-zA-Z0-9_.-]{0,100}", p) for p in member.split("/")):
            return None
        stop = entries[j + 1][0] if j + 1 < len(entries) else end
        description = " ".join([first.strip(), *(l.strip() for l in lines[i + 1:stop])])
        description = " ".join(description.split())
        refs.append(_ref(i, stop))
        spec = {"member": member}
        if member.lower().endswith(".xlsx"):
            spec["sheets"] = _workbook(lines, member, description, refs)
        if member.lower().endswith(".csv"):
            cols = re.search(r"\b(?:columns|header) *:? *`([^`]{1,1000})`", description, re.I)
            if cols:
                fields = [s.strip() for s in cols[1].split(",")]
                if len(fields) < 2 or len(fields) > 128 or not all(fields):
                    return None
                spec["columns"] = _unique(fields)
        (repeated if marker.search(member) else common).append(spec)
    if not repeated or len(repeated) * len(names) + len(common) > 48:
        return None
    members = [{**deepcopy(spec), "member": marker.sub(name, spec["member"])}
               for name in names for spec in repeated] + common
    _unique([s["member"] for s in members])
    return {"path": path, "members": members, "source_refs": refs}


def extract_package(text: str) -> dict | None:
    """Return a limited structural declaration or abstain on unsupported schema."""
    if not isinstance(text, str) or not 1 <= len(text) <= 80000 or "\x00" in text:
        return None
    lines = text.splitlines()
    if len(lines) > 3000 or any(len(line) > 4096 for line in lines):
        return None
    try:
        return _extract(lines)
    except ValueError:
        return None
