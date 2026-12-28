"""Check the KT entry from the index or a committed change, never the working copy."""

import argparse
from datetime import date
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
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
        raise ValueError("Prepend a new dated KT.md activity entry and preserve earlier entries.")
    for entry in new[:len(new) - len(old)]:
        title, _, content = entry.partition("\n")
        if not re.fullmatch(r"\d{4}-\d\d-\d\d .+", title):
            raise ValueError("Use a YYYY-MM-DD heading with a short description.")
        date.fromisoformat(title[:10])
        for name in LABELS:
            if not re.search(r"(?m)^- \*\*" + name + r"\*\* [^\s].+", content):
                raise ValueError(f"Add a nonempty '{name}' line to the new KT.md entry.")


def check(base, staged):
    if staged:
        start = "HEAD"
        names = git("diff", "--cached", "--no-renames", "--name-only", "-z", start)
        target = ":KT.md"
    else:
        if not re.fullmatch(r"[0-9a-fA-F]{7,40}", base):
            raise ValueError("Use a Git commit SHA as the comparison base.")
        start = git("merge-base", base, "HEAD").decode().strip()
        names = git("diff", "--no-renames", "--name-only", "-z", start, "HEAD")
        target = "HEAD:KT.md"
    changed = set(names.split(b"\0")) - {b""}
    if not changed:
        return
    if b"KT.md" not in changed:
        raise ValueError("Include a KT.md activity entry with this change.")
    before = git("ls-tree", "--name-only", start, "--", "KT.md")
    old = git("show", f"{start}:KT.md").decode("utf-8-sig") if before else ""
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
        print(f"KT check failed. {exc}", file=sys.stderr)
        return 1
    print("KT check passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
