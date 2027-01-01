"""Check developer guide history in the Git index or a committed change."""

import argparse
from datetime import date
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
GUIDE = "DEVELOPMENT.md"
LEGACY_GUIDE = "KT.md"
LABELS = ("Agents", "Activities", "Shared context", "Storage and retention", "Checks")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def entries(text):
    _, marker, log = text.partition("\n## Activity log\n")
    if not marker:
        return []
    log = log.split("\n## ", 1)[0]
    return [block.strip() for block in re.split(r"(?m)^### ", log)[1:]]


def validate(previous, current):
    old, new = entries(previous), entries(current)
    if len(new) <= len(old) or (old and new[-len(old):] != old):
        raise ValueError(f"Prepend a new dated {GUIDE} activity entry and preserve earlier entries.")
    for entry in new[:len(new) - len(old)]:
        title, _, content = entry.partition("\n")
        if not re.fullmatch(r"\d{4}-\d\d-\d\d .+", title):
            raise ValueError("Use a YYYY-MM-DD heading with a short description.")
        date.fromisoformat(title[:10])
        for name in LABELS:
            if not re.search(r"(?m)^- \*\*" + name + r"\*\* [^\s].+", content):
                raise ValueError(f"Add a nonempty '{name}' line to the new {GUIDE} entry.")


def check(base, staged):
    if staged:
        start = "HEAD"
        names = git("diff", "--cached", "--no-renames", "--name-only", "-z", start)
        target = f":{GUIDE}"
    else:
        if not re.fullmatch(r"[0-9a-fA-F]{7,40}", base):
            raise ValueError("Use a Git commit SHA as the comparison base.")
        start = git("merge-base", base, "HEAD").decode().strip()
        names = git("diff", "--no-renames", "--name-only", "-z", start, "HEAD")
        target = f"HEAD:{GUIDE}"
    changed = set(names.split(b"\0")) - {b""}
    if not changed:
        return
    if GUIDE.encode() not in changed:
        raise ValueError(f"Include a {GUIDE} activity entry with this change.")
    # The base of a PR can predate the rename. Check its entire log, too.
    paths = git("ls-tree", "--name-only", start, "--", GUIDE, LEGACY_GUIDE).decode().splitlines()
    previous = GUIDE if GUIDE in paths else LEGACY_GUIDE
    old = git("show", f"{start}:{previous}").decode("utf-8-sig") if previous in paths else ""
    validate(old, git("show", target).decode("utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--staged", action="store_true")
    mode.add_argument("--base", metavar="SHA")
    args = parser.parse_args()
    try:
        check(args.base, args.staged)
    except (ValueError, subprocess.CalledProcessError) as exc:
        print(f"Developer guide check failed. {exc}", file=sys.stderr)
        return 1
    print("Developer guide check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
