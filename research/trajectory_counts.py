"""Count requests in one exported PLE trajectory without printing task data.

Run python research/trajectory_counts.py FILE. Request counts include failed
operations. They say nothing about success, side effects or deliverable quality.
"""

import json
import math
from pathlib import Path
import re
import sys


MAX_BYTES = 95 << 20  # Exported file limit in the PLE kit.
INVALID = "Expected one readable, valid PLE trajectory file."


def _object(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError
    return value


def _finite(text):
    value = float(text)
    if not math.isfinite(value):
        raise ValueError
    return value


def _count(data):
    steps = data.get("steps") if isinstance(data, dict) else None
    if not isinstance(steps, list) or not steps:
        raise ValueError
    seen = set()
    counts = dict(exec_requests=0, repeated_exec_requests=0, truncated_exec_requests=0,
                  read_file_requests=0, write_file_requests=0, unknown_requests=0)
    for step in steps:
        if not isinstance(step, dict):
            raise ValueError
        calls = step.get("tool_calls", [])
        if not isinstance(calls, list):
            raise ValueError
        for call in calls:
            if not isinstance(call, dict):
                raise ValueError
            name, args = call.get("function_name"), call.get("arguments")
            if not isinstance(name, str) or not name.strip() or not isinstance(args, dict):
                raise ValueError
            if name == "exec":
                command = args.get("command")
                if not isinstance(command, str) or not command.strip():
                    raise ValueError
                counts["exec_requests"] += 1
                counts["repeated_exec_requests"] += int(command in seen)
                seen.add(command)
                # The relay can elide the suffix. Equal recorded text is then
                # insufficient to prove the original commands were identical.
                if re.search(r"\.\.\. \[[1-9][0-9]* more characters\]\Z", command):
                    counts["truncated_exec_requests"] += 1
            elif name in ("read_file", "write_file"):
                counts[name + "_requests"] += 1
            else:
                counts["unknown_requests"] += 1
    return counts


def trajectory_counts(path):
    """Return aggregate tool requests, counting every exact recorded repeat after the first."""
    try:
        file = Path(path)
        if not file.is_file() or file.stat().st_size > MAX_BYTES:
            raise ValueError
        with file.open("rb") as stream:
            body = stream.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise ValueError
        return _count(json.loads(body.decode("utf-8"), object_pairs_hook=_object,
                                 parse_constant=_finite, parse_float=_finite))
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError(INVALID) from None


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args in (["--help"], ["-h"]):
        print(__doc__)
        return 0
    if len(args) != 1:
        print(INVALID, file=sys.stderr)
        return 2
    try:
        counts = trajectory_counts(args[0])
    except ValueError:
        print(INVALID, file=sys.stderr)
        return 2
    print(json.dumps(dict(counts, scope="Recorded requests only. Success is unknown. "
                          "Repeats compare recorded command text, which can be truncated.")))
    return 0


if __name__ == "__main__":
    sys.exit(main())
