"""The handoff check reads staged content even if working files differ."""
from unittest.mock import patch
import pytest

from scripts import check_kt

HEADER = "# Atlas\n\n## Activity log\n\n"


def entry(heading="Change"):
    return "### 2026-12-28 " + heading + "\n\n" + "\n".join(
        f"- **{field}** Work recorded." for field in check_kt.LABELS) + "\n"


def test_first_and_followup_entries_preserve_existing_text():
    check_kt.validate("", HEADER + entry())
    check_kt.validate(HEADER + entry(), HEADER + entry("Next") + "\n" + entry())
    for new in (HEADER, HEADER + entry(), HEADER + entry("Next") + entry("Overwritten")):
        with pytest.raises(ValueError):
            check_kt.validate(HEADER + entry(), new)


@pytest.mark.parametrize("field", check_kt.LABELS)
def test_required_dimensions(field):
    with pytest.raises(ValueError, match=field):
        check_kt.validate("", HEADER + entry().replace(f"**{field}**", "Unlabeled"))


def test_reject_invalid_date_and_missing_staged_entry():
    with pytest.raises(ValueError):
        check_kt.validate("", HEADER + entry().replace("12-28", "02-30"))
    with patch.object(check_kt, "git", return_value=b"harness.py\0"), pytest.raises(ValueError):
        check_kt.check(None, True)
    with patch.object(check_kt, "git", side_effect=[b"harness.py\0DEVELOPMENT.md\0", b"", (HEADER + entry()).encode()]) as git:
        check_kt.check(None, True)
    git.assert_called_with("show", ":DEVELOPMENT.md")


@pytest.mark.parametrize("staged", [True, False])
@pytest.mark.parametrize("prior_path", ["KT.md", "DEVELOPMENT.md"])
def test_preserves_guide_across_rename_and_subsequent_edits(staged, prior_path):
    base = "abc1234"
    start = "HEAD" if staged else base
    before = (HEADER + entry()).encode()
    prefix = [] if staged else [base.encode()]
    history = prefix + [b"DEVELOPMENT.md\0", prior_path.encode() + b"\n", before]
    after = (HEADER + entry("Next") + "\n" + entry()).encode()
    with patch.object(check_kt, "git", side_effect=history + [after]) as git:
        check_kt.check(base, staged)
        git.assert_any_call("show", f"{start}:{prior_path}")
        git.assert_called_with("show", ":DEVELOPMENT.md" if staged else "HEAD:DEVELOPMENT.md")
    with patch.object(check_kt, "git", side_effect=history + [(HEADER + entry("Next")).encode()]):
        with pytest.raises(ValueError, match="preserve earlier entries"):
            check_kt.check(base, staged)
