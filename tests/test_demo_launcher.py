"""Offline bundle launcher, using only fake Docker results and synthetic files."""

import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess

import pytest

from deploy import start


IMAGE = "sha256:" + "b" * 64
TAR = b"synthetic image" * 80000
MANIFEST = {"sha256": sha256(TAR).hexdigest(), "image_id": IMAGE, "platform": "linux/amd64"}


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    folder = tmp_path / "bundle"
    folder.mkdir()
    (folder / "atlas-image.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
    (folder / "atlas-image.tar").write_bytes(TAR)
    monkeypatch.setattr(start, "BUNDLE", folder)
    monkeypatch.delenv("DOCKER_HOST", raising=False)
    monkeypatch.delenv("DOCKER_CONTEXT", raising=False)
    monkeypatch.setattr(start.os, "getuid", lambda: 4321, raising=False)
    monkeypatch.setattr(start.os, "getgid", lambda: 5678, raising=False)
    monkeypatch.setattr(start.subprocess, "run", lambda *a, **kw: pytest.fail("Unexpected Docker command"))
    return folder


def fake_engine(monkeypatch, *, installed=False, endpoint="unix:///var/run/docker.sock",
                inspected=None, runs=1, fail=False):
    calls = []

    def docker(cmd, **kwargs):
        nonlocal installed
        assert cmd[0] == "docker" and kwargs["timeout"] > 0 and not kwargs.get("shell")
        calls.append(cmd)
        if cmd[1:3] == ["context", "inspect"]:
            return subprocess.CompletedProcess(cmd, 0, endpoint + "\n", "")
        if cmd[1:3] == ["image", "inspect"]:
            assert cmd[-1] == IMAGE
            if not installed:
                return subprocess.CompletedProcess(cmd, 1, "", "Error: No such image")
            return subprocess.CompletedProcess(cmd, 0, inspected or f"{IMAGE} linux/amd64\n", "")
        if cmd[1:3] == ["image", "load"]:
            assert not installed and kwargs["stdin"].read() == TAR
            installed = True
            return subprocess.CompletedProcess(cmd, 0, "", "")
        assert installed and cmd[1] == "run"
        assert cmd.count("--mount") == 1
        mount = next(csv.reader([cmd[cmd.index("--mount") + 1]]))
        assert len(mount) == 3 and mount[0] == "type=bind" and mount[2] == "target=/out"
        root = Path(mount[1].removeprefix("source="))
        assert root.is_absolute() and root.is_dir() and not list(root.iterdir())
        for i in range(runs):
            folder = root / f"run-{i}"
            folder.mkdir()
            (folder / "index.html").write_text("sample")
        return subprocess.CompletedProcess(cmd, int(fail), "container output", "private diagnostic")

    monkeypatch.setattr(start.subprocess, "run", docker)
    return calls


def test_fresh_isolated_runs_only_load_once(bundle, tmp_path, monkeypatch, capsys):
    calls = fake_engine(monkeypatch)
    parent = tmp_path / "reports, private"
    parent.mkdir()
    secret = parent / "other.txt"
    secret.write_text("untouched")
    pages = []
    for _ in range(2):
        assert start.main(["--out", str(parent)]) == 0
        out = capsys.readouterr()
        index = Path(out.out.strip())
        assert not out.err and index.is_file() and index.is_absolute()
        assert index.name == "index.html" and index.parents[2] == parent
        pages.append(index)
    assert pages[0] != pages[1] and all(page.is_file() for page in pages)
    assert secret.read_text() == "untouched"
    assert sum(cmd[1:3] == ["image", "load"] for cmd in calls) == 1
    cmd = calls[-1]
    assert cmd[-4:] == [IMAGE, "demo", "--out", "/out"]
    assert {"--rm", "--read-only"} <= set(cmd)
    assert not set(cmd).intersection({"--privileged", "--volume", "--env", "-e", "--env-file", "-v"})
    for flag, value in {"--user": "4321:5678", "--network": "none", "--pull": "never",
                        "--platform": "linux/amd64", "--memory": "1g", "--memory-swap": "1g",
                        "--cpus": "1", "--pids-limit": "64", "--cap-drop": "ALL",
                        "--security-opt": "no-new-privileges",
                        "--tmpfs": "/tmp:rw,noexec,nosuid,size=192m"}.items():
        assert cmd[cmd.index(flag) + 1] == value


def test_windows_default_folder_cached_id(bundle, tmp_path, monkeypatch, capsys):
    monkeypatch.delattr(start.os, "getuid", raising=False)
    monkeypatch.delattr(start.os, "getgid", raising=False)
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    calls = fake_engine(monkeypatch, installed=True, endpoint="npipe:////./pipe/dockerDesktopLinuxEngine")
    assert start.main([]) == 0
    assert Path(capsys.readouterr().out.strip()).parents[2] == tmp_path / "Atlas-Caliper-demo"
    assert "10001:10001" in calls[-1] and not any("load" in cmd for cmd in calls)


@pytest.mark.parametrize("change", [{"sha256": "0"*64}, {"sha256": None}, {"image_id": "latest"},
                                    {"image_id": "sha256:abc"}, {"platform": "windows/amd64"}])
def test_invalid_bundle_never_contacts_docker(bundle, change):
    (bundle / "atlas-image.json").write_text(json.dumps({**MANIFEST, **change}), encoding="utf-8")
    assert start.main([]) == 2


def test_changed_tar_never_contacts_docker(bundle):
    with (bundle / "atlas-image.tar").open("ab") as stream:
        stream.write(b"changed")
    assert start.main([]) == 2


@pytest.mark.parametrize("settings", [
    {"runs": 0}, {"runs": 2}, {"fail": True}, {"endpoint": "ssh://example.invalid"},
    {"inspected": f"{IMAGE} linux/arm64"}, {"inspected": f"sha256:{'c' * 64} linux/amd64"},
])
def test_no_output_path_on_invalid_run(bundle, tmp_path, monkeypatch, capsys, settings):
    calls = fake_engine(monkeypatch, **settings)
    assert start.main(["--out", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert not captured.out and captured.err and "private diagnostic" not in captured.err
    if "endpoint" in settings:
        assert len(calls) == 1
    if "inspected" in settings:
        assert not any(cmd[1] == "run" for cmd in calls)
