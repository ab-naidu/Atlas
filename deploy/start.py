"""Launch the bundled Atlas Caliper demo offline using Python 3.10+ and Docker."""

import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import mkdtemp


BUNDLE = Path(__file__).resolve().parent
PLATFORM = "linux/amd64"


def _metadata():
    path = BUNDLE / "atlas-image.json"
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 16384:
        raise ValueError("Place atlas-image.json from the offline bundle beside start.py.")
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        digest, image = data["sha256"], data["image_id"]
        if (re.fullmatch(r"[0-9a-fA-F]{64}", digest) and re.fullmatch(r"sha256:[0-9a-f]{64}", image)
                and data["platform"] == PLATFORM):
            return digest.lower(), image
    except (ValueError, TypeError, KeyError, RecursionError):
        pass
    raise ValueError("Invalid atlas-image.json. Use the original linux/amd64 bundle.")


def _docker(*args, stream=None, timeout=30):
    try:
        return subprocess.run(["docker", *args], stdin=stream if stream is not None else subprocess.DEVNULL,
                              capture_output=True, timeout=timeout, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        raise ValueError("Install Docker with Linux containers and start it before retrying.") from None
    except subprocess.TimeoutExpired:
        raise ValueError("Docker timed out. Check the local engine and available resources.") from None


def _local_engine():
    # A remote daemon would receive the bundle and interpret bind paths on a different host.
    endpoint = os.getenv("DOCKER_HOST")
    if not endpoint or os.getenv("DOCKER_CONTEXT"):
        context = _docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}")
        endpoint = context.stdout.strip() if context.returncode == 0 else ""
    if not endpoint.startswith(("unix:///", "npipe:////./pipe/")):
        raise ValueError("Select a local Docker context with a Unix socket or Windows named pipe.")


def _installed(image):
    result = _docker("image", "inspect", "--format", "{{.Id}} {{.Os}}/{{.Architecture}}", image)
    if result.returncode:
        if "no such image" in result.stderr.lower() or "no such object" in result.stderr.lower():
            return False
        raise ValueError("Start Docker in Linux container mode and check local engine access.")
    if result.stdout.strip() != f"{image} {PLATFORM}":
        raise ValueError("Installed image identity or platform differs from the bundle.")
    return True


def _image():
    expected, image = _metadata()
    path = BUNDLE / "atlas-image.tar"
    if not path.is_file() or path.is_symlink() or not path.stat().st_size:
        raise ValueError("Place atlas-image.tar from the offline bundle beside start.py.")
    with path.open("rb") as stream:
        digest = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
        if digest.hexdigest() != expected:
            raise ValueError("Image checksum mismatch. Replace the bundle with a trusted copy.")
        _local_engine()
        if not _installed(image):
            stream.seek(0)
            loaded = _docker("image", "load", stream=stream, timeout=300)
            if loaded.returncode or not _installed(image):
                raise ValueError("Docker could not load the expected image. Check the bundle and disk space.")
    return image


def launch(parent):
    image = _image()
    parent = parent.expanduser().resolve()
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    root = Path(mkdtemp(prefix="atlas-", dir=parent))
    uid = os.getuid() if hasattr(os, "getuid") else 10001
    gid = os.getgid() if hasattr(os, "getgid") else 10001
    if uid == 0:
        uid = gid = 10001
        os.chown(root, uid, gid)
    mount = StringIO()
    csv.writer(mount, lineterminator="").writerow(["type=bind", f"source={root}", "target=/out"])
    result = _docker(
        "run", "--rm", "--pull", "never", "--platform", PLATFORM, "--network", "none",
        "--read-only", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--memory", "1g", "--memory-swap", "1g", "--cpus", "1", "--pids-limit", "64",
        "--tmpfs", "/tmp:rw,noexec,nosuid,size=192m", "--user", f"{uid}:{gid or uid}",
        "--mount", mount.getvalue(), image, "demo", "--out", "/out", timeout=120)
    if result.returncode:
        raise ValueError("Demo failed. Check Docker file sharing, output permissions and linux/amd64 support.")
    runs = list(root.glob("run-*"))
    if len(runs) == 1 and runs[0].is_dir() and not runs[0].is_symlink():
        index = runs[0] / "index.html"
        if index.is_file() and not index.is_symlink() and index.resolve() == index and index.stat().st_size:
            return index
    raise ValueError("Expected one new run with a nonempty index.html. Demo output is incomplete.")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, metavar="PARENT",
                        help="parent for a fresh private folder (default ~/Atlas-Caliper-demo)")
    args = parser.parse_args(argv)
    try:
        print(launch(args.out if args.out is not None else Path.home() / "Atlas-Caliper-demo"))
        return 0
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
    except (OSError, RuntimeError):
        print("Check the bundle files and use --out with a writable local directory.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
