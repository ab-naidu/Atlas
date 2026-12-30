"""Synthetic batch snapshots, integrity checks and atomic report publication."""

from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import stat
from types import SimpleNamespace

import pytest

from deploy import __main__ as cli, advisor, approval


ID = "Plant-11"


@pytest.fixture
def sample(tmp_path):
    base = tmp_path / "staged"
    shutil.copytree(Path(cli.__file__).parent / "example", base)
    project = base / "project"
    (project / "extra").mkdir()
    (project / "extra/notes.txt").write_bytes(b"private unreferenced notes")
    return project, base / "policy/checks.json"


def flags(project, plan, project_id=ID):
    return ["--project", str(project), "--plan", str(plan), "--project-id", project_id]


def fingerprint(sample, capsys):
    assert cli.main(["fingerprint", *flags(*sample)]) == 0
    captured = capsys.readouterr()
    assert captured.err == "" and captured.out.endswith("\n") and len(captured.out) == 65
    return captured.out.rstrip()


def blocked(*args, **kwargs):
    pytest.fail("Unexpected parsing, verification or advisory request")


def test_fingerprint_is_canonical_and_does_not_parse_inputs(sample, tmp_path, monkeypatch, capsys):
    project, plan = sample
    plan.write_bytes(b"not parsed during fingerprinting")
    monkeypatch.setattr(cli, "decode", blocked)
    monkeypatch.setattr(cli, "verify", blocked)
    monkeypatch.setattr(advisor, "advise", blocked)
    manifest = {
        "files": {name: sha256((project / name).read_bytes()).hexdigest()
                  for name in ("survey.csv", "issued.csv", "extra/notes.txt")},
        "plan_sha256": sha256(plan.read_bytes()).hexdigest(), "project_id": ID,
    }
    expected = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert fingerprint(sample, capsys) == expected
    second = tmp_path / "relocated"
    shutil.copytree(project, second)
    assert fingerprint((second, plan), capsys) == expected


def test_bound_review_reads_only_captured_bytes_and_cleans_up(sample, tmp_path, capsys, monkeypatch):
    project, plan = sample
    digest = fingerprint(sample, capsys)
    plan_bytes, issued = plan.read_bytes(), (project / "issued.csv").read_bytes()
    original_decode, original_verify = cli.decode, cli.verify
    private, advice = [], []

    def decode(raw):
        assert raw == plan_bytes
        plan.write_bytes(b"changed after approval")
        (project / "issued.csv").write_bytes(b"changed after approval")
        return original_decode(raw)

    def verify(root, parsed, **kwargs):
        private.append(root)
        assert root.resolve() != project.resolve()
        assert (root / "issued.csv").read_bytes() == issued
        assert (root / "extra/notes.txt").read_bytes() == b"private unreferenced notes"
        return original_verify(root, parsed, **kwargs)

    monkeypatch.setattr(cli, "decode", decode)
    monkeypatch.setattr(cli, "verify", verify)
    monkeypatch.setattr(advisor, "advise", lambda data: advice.append(data) or "Review the result.")
    out = tmp_path / "bound"
    assert cli.main(["review", *flags(*sample), "--out", str(out), "--approved-digest", digest, "--advise"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "status": "checked", "human_review_required": True, "advisor": "enabled"}
    report = json.loads((out / "report.json").read_bytes())
    assert report["approved_digest"] == digest and report["approved_files"] == 3
    assert report["approval_mode"] == "approved_batch"
    assert digest in (out / "report.html").read_text(encoding="utf-8")
    assert report["plan_sha256"] == sha256(plan_bytes).hexdigest()
    assert set(report["files"]) == {"issued.csv", "survey.csv"}
    assert report["files"]["issued.csv"] == sha256(issued).hexdigest()
    assert len(private) == 1 and not private[0].exists()
    assert len(advice) == 1 and digest not in str(advice) and "notes.txt" not in str(advice)


def test_review_requires_independent_approval_before_any_report_or_file_read(sample, tmp_path, capsys,
                                                                              monkeypatch):
    monkeypatch.setattr(cli, "read_plan", blocked)
    monkeypatch.setattr(cli, "verify", blocked)
    output = tmp_path / "unapproved"
    with pytest.raises(SystemExit) as error:
        cli.main(["review", *flags(*sample), "--out", str(output)])
    assert error.value.code == 2 and not output.exists()
    captured = capsys.readouterr()
    assert captured.out == "" and "--approved-digest" in captured.err


def test_explicit_local_demo_is_marked_and_never_requests_advice(sample, tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(advisor, "advise", blocked)
    output = tmp_path / "demo"
    assert cli.main(["review", *flags(*sample), "--out", str(output), "--local-demo"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "checked"
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["approval_mode"] == "local_demo" and "approved_digest" not in report
    assert "Local demo only" in (output / "report.html").read_text(encoding="utf-8")


@pytest.mark.parametrize("extra", [["--advise"], ["--approved-digest", "0" * 64]])
def test_local_demo_cannot_be_confused_with_approved_or_advised_review(sample, tmp_path, extra):
    output = tmp_path / "unused"
    with pytest.raises(SystemExit) as error:
        cli.main(["review", *flags(*sample), "--out", str(output), "--local-demo", *extra])
    assert error.value.code == 2 and not output.exists()


@pytest.mark.parametrize("change", ["missing", "extra", "renamed", "modified", "plan", "missing plan", "project ID"])
def test_snapshot_mismatch_holds_before_parsing_or_advice(sample, tmp_path, monkeypatch, capsys, change):
    project, plan = sample
    expected = fingerprint(sample, capsys)
    notes = project / "extra/notes.txt"
    if change == "missing":
        notes.unlink()
    elif change == "extra":
        (project / ".hidden").write_bytes(b"unexpected")
    elif change == "renamed":
        notes.rename(project / "notes.txt")
    elif change == "modified":
        notes.write_bytes(b"private unreferenced NOTES")
    elif change == "plan":
        plan.write_bytes(plan.read_bytes() + b"\n")
    elif change == "missing plan":
        plan.unlink()
    project_id = ID.lower() if change == "project ID" else ID
    monkeypatch.setattr(cli, "decode", blocked)
    monkeypatch.setattr(cli, "verify", blocked)
    monkeypatch.setattr(advisor, "advise", blocked)
    out = tmp_path / "hold"
    assert cli.main(["review", *flags(project, plan, project_id), "--out", str(out),
                     "--approved-digest", expected, "--advise"]) == 1
    captured = capsys.readouterr()
    assert not captured.err and json.loads(captured.out) == {
        "status": "hold", "human_review_required": True, "advisor": "off"}
    report = json.loads((out / "report.json").read_bytes())
    assert report["stage"] == "Snapshot approval" and report["status"] == "hold"
    assert report["files"] == {} and not report["results"] and "approved_digest" not in report
    assert expected not in str(report) and "notes.txt" not in str(report)


@pytest.mark.parametrize("bad", ["", "a" * 63, "C" * 64, "0" * 65, "g" * 64, "a" * 64 + "\n"])
def test_invalid_digest_requires_explicit_configuration(sample, tmp_path, bad, capsys):
    with pytest.raises(SystemExit) as err:
        cli.main(["review", *flags(*sample), "--approved-digest", bad, "--out", str(tmp_path / "out")])
    assert err.value.code == 2 and not (tmp_path / "out").exists() and not capsys.readouterr().out


def test_invalid_or_missing_project_identifier_is_refused(sample, tmp_path, capsys):
    args = flags(*sample)
    for command in (["fingerprint", *args[:-1], "bad id"],
                    ["review", *args[:-2], "--approved-digest", "0" * 64, "--out", str(tmp_path / "out")]):
        with pytest.raises(SystemExit) as err:
            cli.main(command)
        assert err.value.code == 2 and not (tmp_path / "out").exists() and not capsys.readouterr().out


@pytest.mark.parametrize("link", ["project", "plan", "directory", "file", "ancestor", "hardlink", "plan hardlink"])
def test_no_links_even_to_identical_bytes(sample, tmp_path, link, capsys, monkeypatch):
    project, plan = sample
    digest = fingerprint(sample, capsys)
    if link == "ancestor":
        target = project.parent
    elif link in ("plan", "plan hardlink"):
        target = plan
    elif link == "directory":
        target = project / "extra"
    elif link == "project":
        target = project
    else:
        target = project / "issued.csv"
    original = target.rename(tmp_path / "original")
    try:
        if "hardlink" in link:
            os.link(original, target)
        else:
            target.symlink_to(original, target_is_directory=original.is_dir())
    except OSError as exc:
        if os.name != "nt" or "hardlink" in link or getattr(exc, "winerror", None) not in (5, 1314):
            raise
        # On restricted Windows accounts simulate a junction flag on the real source.
        # The bytes and path stay the same, so only the reparse-point check can stop it.
        original.rename(target)
        lstat = Path.lstat

        def reparse(path):
            info = lstat(path)
            if path == target:
                return SimpleNamespace(st_mode=info.st_mode, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return info

        monkeypatch.setattr(Path, "lstat", reparse)
    with pytest.raises(SystemExit) as error:
        cli.main(["fingerprint", *flags(*sample)])
    assert error.value.code == 2 and not capsys.readouterr().out
    report = cli.create_report(project, plan, tmp_path / "out", project_id=ID, approved_digest=digest)
    assert report["status"] == "hold" and report["stage"] == "Snapshot approval"


@pytest.mark.parametrize("invalid", ["plan", "file", "total", "depth", "entries", "files", "empty", "inside"])
def test_inventory_limits_are_checked_before_reading(sample, monkeypatch, invalid, capsys):
    project, plan = sample
    if invalid == "plan":
        plan.write_bytes(b" " * 65537)
    elif invalid in {"file", "total"}:
        for i in range(4 if invalid == "total" else 1):
            with (project / f"large-{i}").open("wb") as stream:
                stream.truncate(16 * 1024**2 + int(invalid == "file"))
    elif invalid == "depth":
        (project / "/".join(["nested"] * 9)).mkdir(parents=True)
    elif invalid == "entries":
        for i in range(129):
            (project / str(i)).mkdir()
    elif invalid == "files":
        for i in range(46):
            (project / str(i)).write_bytes(b"extra")
    elif invalid == "empty":
        (project / "empty").touch()
    elif invalid == "inside":
        plan = plan.rename(project / "plan.json")
    monkeypatch.setattr(approval, "_read", blocked)
    with pytest.raises(SystemExit) as error:
        cli.main(["fingerprint", *flags(project, plan)])
    assert error.value.code == 2 and not capsys.readouterr().out


def test_added_during_copy_refuses_approval(sample, tmp_path, capsys, monkeypatch):
    project, plan = sample
    expected = fingerprint(sample, capsys)
    read = approval._read

    def modified(path, metadata):
        content = read(path, metadata)
        if path.name == "issued.csv":
            (project / "added").write_bytes(b"unexpected")
        return content

    monkeypatch.setattr(approval, "_read", modified)
    monkeypatch.setattr(cli, "decode", blocked)
    report = cli.create_report(project, plan, tmp_path / "out", project_id=ID, approved_digest=expected)
    assert report["stage"] == "Snapshot approval" and report["status"] == "hold"


@pytest.mark.parametrize("fail", ["report.html", "report.json", None])
def test_publish_json_only_after_complete_html(sample, tmp_path, monkeypatch, fail):
    out = tmp_path / "new"
    replace = os.replace
    renamed = []

    def publish(source, target):
        if target.parent == out:
            assert not (out / "report.json").exists()
            renamed.append(target.name)
            if target.name == "report.json":
                assert (out / "report.html").read_bytes().endswith(b"</html>")
                assert json.loads(source.read_bytes())["status"] == "checked"
            if target.name == fail:
                raise OSError("Synthetic storage failure")
        replace(source, target)

    monkeypatch.setattr(cli.os, "replace", publish)
    if fail:
        with pytest.raises(OSError):
            cli.create_report(*sample, out)
        assert not list(out.iterdir())
    else:
        assert cli.create_report(*sample, out)["status"] == "checked"
        assert sorted(f.name for f in out.iterdir()) == ["report.html", "report.json"]
    assert renamed == (["report.html"] if fail == "report.html" else ["report.html", "report.json"])
