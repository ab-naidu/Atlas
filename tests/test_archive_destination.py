"""Destination evidence comes from direct, unambiguous instructions."""

import pytest

from archive_destination import find_destination


DIRECT = "Write the final deliverable to `/work/issue.zip`."


@pytest.mark.parametrize("context", [
    "The project files are under `/projects/south/` (read `notes.md` first);",
    "The project documents are under `/projects/south/` (read `notes.md` there first);",
    "Read the task materials there first.",
])
def test_same_line_context_and_instruction(context):
    text = (f"You are working in `/projects/south`. {context} "
            "write your deliverable to `/projects/south/results/design.zip`.")
    assert find_destination(text) == {
        "status": "matched", "directory": "/projects/south",
        "path": "/projects/south/results/design.zip", "lines": [1],
    }


def test_repeated_declarations_and_original_line_numbers():
    text = ("Design a crossing.\nYou are working in `/work/`.\n\n" + DIRECT
            + "\nSave your archive as /work/issue.zip.\nWorking directory: /work")
    assert find_destination(text) == {
        "status": "matched", "directory": "/work", "path": "/work/issue.zip", "lines": [2, 4, 5, 6],
    }


@pytest.mark.parametrize("other", [
    "Write your deliverable to /work/backup.zip.",
    "You are working in /work-old.",
    "Work in /work. Work in /work/drafts.",
    "Work in /wor.",
    "Write the final deliverable to /work/ISSUE.zip.",
])
def test_conflicting_or_outside_project_destinations(other):
    assert find_destination(DIRECT + "\n" + other) == {"status": "conflict"}


@pytest.mark.parametrize("template", [
    "Example: {}", "Example:\n{}", "If approved, {}", "If approved:\n{}",
    "Do not {}", "Never {}", "> {}", '"{}"', "'{}'", "`{}`", "    {}",
    "```text\n{}\n```", "~~~\n{}\n~~~", "````\n```\n{}\n````",
])
def test_ignored_context_never_binds_or_conflicts(template):
    ignored = template.format(DIRECT)
    assert find_destination(ignored) is None
    text = ignored + "\n\nPlease write your deliverable to `/new.v2/final.ZIP`."
    assert find_destination(text) == {
        "status": "matched", "path": "/new.v2/final.ZIP",
        "directory": None, "lines": [len(text.splitlines())],
    }


@pytest.mark.parametrize("path", [
    "issue.zip", "../issue.zip", "/work/../issue.zip", "/work/./issue.zip",
    "//work/issue.zip", "/work//issue.zip", "/work/.zip", "/work/issue.zip/",
    "/work/*.zip", "/work/issue.zip?x", "/work/issue.zip.pdf", "/work/issue.zip or /work/other.zip",
    "/work/issue.zip if requested", "/work/issue.zip` or `/work/backup.zip",
])
def test_unsafe_relative_or_ambiguous_paths(path):
    assert find_destination(DIRECT.replace("/work/issue.zip", path)) is None


@pytest.mark.parametrize("text", [
    None, [], "", "Use the archive /work/example.zip for input.", "Work in /work.",
    DIRECT[:-1] + " if needed.", DIRECT[:-1] + " or `/work/b.zip`.",
    "\x00\n" + DIRECT, "x" * 4097 + "\n" + DIRECT, "\n" * 3000 + DIRECT,
    "x" * 80001,
])
def test_other_unsupported_or_unbounded_input(text):
    assert find_destination(text) is None
