import io
import zipfile

import pytest

from research import memo_diagnostic as memo


def make_files(base, content):
    for label in ("files", "verifier/submission", "verifier/candidate"):
        directory = base / label
        directory.mkdir(parents=True)
        (directory / "note.docx").write_bytes(content)
    return base / "files", base / "verifier"


def test_printable_text_is_not_a_word_container(tmp_path):
    record = memo.inspect_memo(*make_files(tmp_path, b"Private contents\nSecond line"))
    assert record["zip_container"] is False
    assert record["printable_utf8"] and record["lines"] == 2
    assert record["matches_both_verifier_copies"]
    assert "Private" not in str(record)


def test_zip_check_does_not_claim_document_validity(tmp_path):
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w") as z:
        z.writestr("not-a-document", "test")
    record = memo.inspect_memo(*make_files(tmp_path, raw.getvalue()))
    assert record["zip_container"] and not record["printable_utf8"]
    assert record["lines"] is None


@pytest.mark.parametrize("location", ["submission", "candidate"])
def test_refuses_mismatched_verifier_copy(tmp_path, location):
    files, verifier = make_files(tmp_path, b"abc")
    (verifier / location / "note.docx").write_bytes(b"def")
    with pytest.raises(ValueError):
        memo.inspect_memo(files, verifier)


def test_refuses_ambiguous_output(tmp_path):
    files, verifier = make_files(tmp_path, b"abc")
    (files / "extra.docx").write_bytes(b"abc")
    with pytest.raises(ValueError):
        memo.inspect_memo(files, verifier)
