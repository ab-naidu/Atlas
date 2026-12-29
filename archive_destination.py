"""Recognize explicit ZIP instructions in the original brief, without accessing files."""

import re


_FLAGS = re.I | re.ASCII
_PATH = r"(?P<quote>[\x60'\x22]?)(?P<path>/[a-z0-9_./-]{1,240})(?P=quote)"
_DIRECTORY = re.compile(
    r"(?:you are working in|work in|(?:your |the )?working directory(?: is|:)) " + _PATH, _FLAGS)
_FILES = re.compile(
    r"(?:the )?project (?:files|documents) are (?:under|in) " + _PATH
    + r"(?: \(read \x60[a-z0-9_./-]{1,128}\x60 (?:there )?first\))?", _FLAGS)
_WRITE = re.compile(
    r"(?:please )?(?:write|save|create|deliver|export) "
    r"(?:(?:(?:your|the) )?(?:final )?(?:deliverable|(?:zip )?archive|zip file) (?:to|as|at) )?"
    + _PATH, _FLAGS)
_SEGMENT = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,119}")
_CONTEXT = re.compile(r"\b(?:examples?|samples?|quoted?|optional|if|unless|never|not|don't)\b", _FLAGS)


def _plain_lines(lines):
    """Exclude Markdown code, block quotes and example or conditional introductions."""
    fence = None
    skip = False
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if fence:
            if line.startswith(fence) and not line.strip(fence[0]):
                fence = None
            continue
        marker = re.match(r"\x60{3,4096}|~{3,4096}", line)
        if marker:
            fence = marker[0]
            continue
        if not line:
            skip = False
            continue
        if line.startswith(">") or raw.startswith(("    ", "\t")):
            continue
        if _CONTEXT.search(line) and line.endswith((":", ",")):
            skip = True
        if not skip:
            yield number, line


def archive_lines(text: str) -> list[str] | None:
    """Apply the same input bounds to ZIP destinations and member declarations."""
    if not isinstance(text, str) or not 1 <= len(text) <= 80000 or "\x00" in text:
        return None
    lines = text.splitlines()
    if len(lines) > 3000 or any(len(line) > 4096 for line in lines):
        return None
    return lines


def find_destination(text: str) -> dict | None:
    """Return exact lexical evidence. The caller still checks session write scope."""
    lines = archive_lines(text)
    if lines is None:
        return None
    paths, directories, refs = set(), set(), set()
    for number, line in _plain_lines(lines):
        # Only known declarations can precede an imperative on the same line.
        # Splitting at whitespace preserves dots inside path components.
        for clause in re.split(r"[.;](?=[ \t])", line.removesuffix(".")):
            clause = clause.strip()
            if _FILES.fullmatch(clause) or clause.lower() == "read the task materials there first":
                continue
            directory = _DIRECTORY.fullmatch(clause)
            match = directory or _WRITE.fullmatch(clause)
            if not match:
                break
            path = match["path"]
            if directory:
                path = path.removesuffix("/")
            elif not path.lower().endswith(".zip"):
                break
            if any(not _SEGMENT.fullmatch(p) or p.endswith(".") for p in path.split("/")[1:]):
                return None
            (directories if directory else paths).add(path)
            refs.add(number)
    if not paths:
        return None
    if len(paths) != 1 or len(directories) > 1:
        return {"status": "conflict"}
    path = paths.pop()
    directory = next(iter(directories), None)
    if directory and not path.startswith(directory + "/"):
        return {"status": "conflict"}
    return {"status": "matched", "path": path, "directory": directory, "lines": sorted(refs)}
