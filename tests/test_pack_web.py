"""Offline packager tests with a tiny synthetic installed wheel and a stub CLI."""

from base64 import urlsafe_b64encode
from hashlib import sha256
import os
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import pack_web


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    src, site = tmp_path / "source", tmp_path / "packages"
    for name in (*pack_web.SOURCES, "deploy/ui/START-HERE.md", ".env", "local-runs/private.txt"):
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture", encoding="utf-8")
    (src / "deploy/requirements.lock").write_text("widget==1.0 --hash=sha256:" + "a" * 64 + "\n")
    (src / "deploy/__main__.py").write_text(
        "import sys, widget\n"
        "assert sys.flags.isolated and sys.flags.no_site\n"
        "assert sys.argv[1:] == ['web', '--no-browser']\n"
        "print(widget.label)\n")
    monkeypatch.setattr(pack_web, "SITE", site)
    monkeypatch.setattr(pack_web, "PACKAGES", {"widget"})
    info = "widget-1.0.dist-info"
    records = []
    for name, content in {
        "widget/__init__.py": "label = 'bundled'\n",
        "widget/__pycache__/example.pyc": "ignore",
        "widget/tests/sample.py": "ignore",
        "widget/private.env": "ignore",
        "pip/tool.py": "ignore",
        f"{info}/METADATA": "Metadata-Version: 2.1\nName: widget\nVersion: 1.0\n",
        f"{info}/WHEEL": "Root-Is-Purelib: true\nTag: py3-none-any\n",
        f"{info}/licenses/LICENSE": "Synthetic fixture\n",
        f"{info}/direct_url.json": "ignore",
    }.items():
        path = site / name
        path.parent.mkdir(parents=True, exist_ok=True)
        data = content.encode()
        path.write_bytes(data)
        digest = urlsafe_b64encode(sha256(data).digest()).decode().rstrip("=")
        records.append(f"{name},sha256={digest},{len(data)}\n")
    (site / info / "RECORD").write_text("".join(records))
    return src, site


def test_reproducible_bundle_excludes_unapproved_files_and_runs_without_site(fixture, tmp_path):
    src, _ = fixture
    first, second = tmp_path / "one.zip", tmp_path / "two.zip"
    assert pack_web.pack(src, first) == pack_web.pack(src, second)
    assert first.read_bytes() == second.read_bytes()
    with pytest.raises(FileExistsError):
        pack_web.pack(src, first)
    app = tmp_path / "unzipped demo"
    with ZipFile(first) as bundle:
        assert set(bundle.namelist()) == set(pack_web.SOURCES) | {
            "Atlas.py", "START-HERE.md", "vendor/widget/__init__.py",
            "vendor/widget-1.0.dist-info/licenses/LICENSE", "vendor/widget-1.0.dist-info/METADATA",
            "vendor/widget-1.0.dist-info/WHEEL",
        }
        bundle.extractall(app)
    if sys.version_info[:2] in ((3, 11), (3, 12)):
        (tmp_path / "widget.py").write_text("label = 'untrusted'\n")
        launched = subprocess.run([sys.executable, str(app / "Atlas.py"), "--no-browser"],
                                  cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(tmp_path)},
                                  text=True, capture_output=True, check=True, timeout=15)
        assert launched.stdout.strip() == "bundled"


def test_changed_installed_file_is_rejected_before_creating_archive(fixture, tmp_path):
    src, site = fixture
    (site / "widget/__init__.py").write_text("label = 'changed'\n")
    output = tmp_path / "unexpected.zip"
    with pytest.raises(ValueError, match="RECORD"):
        pack_web.pack(src, output)
    assert not output.exists()


@pytest.mark.parametrize("record", [
    "widget==1.0", "widget==1.0 --hash=sha256:abc", "widget==2.0 --hash=sha256:" + "a" * 64,
    "extra==1.0 --hash=sha256:" + "a" * 64,
])
def test_reject_hashless_unapproved_or_mismatched_pin(fixture, tmp_path, record):
    src, _ = fixture
    (src / "deploy/requirements.lock").write_text(record)
    with pytest.raises(ValueError):
        pack_web.pack(src, tmp_path / "unexpected.zip")
