"""Build the offline Atlas web demo from an existing, trusted hash-locked image.

From the repository root in Bash, create a private, empty output directory,
then use a read-only source mount and disable pulls and networking.

    docker build -t atlas-caliper:review -f deploy/Dockerfile .
    out=$(mktemp -d)
    docker run --rm --pull=never --network none --read-only --cap-drop ALL \
        --security-opt no-new-privileges --user "$(id -u):$(id -g)" \
        --mount "type=bind,src=$PWD,dst=/src,readonly" \
        --mount "type=bind,src=$out,dst=/out" --entrypoint python \
        atlas-caliper:review -I -B /src/scripts/pack_web.py \
        --source /src --out /out/Atlas.zip

Extract the entire archive. Double-click Atlas.py or run "python Atlas.py"
using standard CPython 3.11 or 3.12. For unattended QA use "python Atlas.py
--no-browser". No installer, network access or Docker is needed to launch it.

The image build verifies the wheel hashes in deploy/requirements.lock. Here
we check installed versions, pure wheel tags and the individual RECORD hashes.
Rebuilding from identical source bytes and the same image fixes ZIP metadata,
ordering and compression. Never source the dependencies from a customer host.
"""

import argparse
import base64
from hashlib import sha256
from importlib import metadata
from pathlib import Path
import re
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


SITE = Path("/usr/local/lib/python3.12/site-packages")
SOURCES = (
    "LICENSE", "engineering_tools.py", "reconciliation.py", "present_worth.py",
    "deploy/requirements.lock", "deploy/__main__.py", "deploy/demo_server.py",
    "deploy/ui/index.html", "deploy/ui/app.js", "deploy/ui/app.css",
    "deploy/advisor.py", "deploy/history.py", "deploy/demo_page.py", "deploy/verify.py",
    "deploy/example/policy/checks.json", "deploy/example/project/issued.csv",
    "deploy/example/project/survey.csv",
)
PACKAGES = {
    "anyio", "certifi", "defusedxml", "et-xmlfile", "flexcache", "flexparser", "h11",
    "httpcore", "httpx", "idna", "openpyxl", "pint", "platformdirs", "typing-extensions",
}
DATA = {"certifi/cacert.pem", "pint/constants_en.txt", "pint/default_en.txt", "pint/xtranslated.txt"}
LAUNCHER = b'''"""Run the bundled Atlas review demo using an isolated Python interpreter."""
import sys

if sys.version_info[:2] not in ((3, 11), (3, 12)):
    sys.exit("Atlas requires Python 3.11 or 3.12. See START-HERE.md.")

if not (sys.flags.isolated and sys.flags.no_site):
    import subprocess
    try:
        sys.exit(subprocess.call([sys.executable, "-I", "-S", "-B", __file__, *sys.argv[1:]]))
    except KeyboardInterrupt:
        sys.exit(130)

import runpy
from pathlib import Path

root = Path(__file__).resolve().parent
sys.path.extend([str(root / "vendor"), str(root)])
sys.argv.insert(1, "web")
runpy.run_module("deploy", run_name="__main__", alter_sys=True)
'''


def canonical(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(lock):
    versions = {}
    records = re.sub(r"\\\r?\n", " ", lock.decode("utf-8"))
    for line in records.splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        match = re.fullmatch(r"([\w.-]+)==([\w.]+)(?:\s+--hash=sha256:[a-f0-9]{64})+", line.strip())
        if not match:
            raise ValueError("Expected exact version pins and wheel hashes")
        name, version = canonical(match[1]), match[2]
        if name in versions:
            raise ValueError("Duplicate dependency")
        versions[name] = version
    if versions.keys() != PACKAGES:
        raise ValueError("Expected exactly the approved hash-locked dependencies")
    return versions


def read_file(base, relative):
    path = base / relative
    if path.resolve(strict=True) != path or not path.is_relative_to(base) or not path.is_file():
        raise ValueError(f"Unexpected path {relative}")
    return path.read_bytes()


def vendor(site, versions):
    remaining = set(versions)
    files = {}
    for dist in metadata.distributions(path=[str(site)]):
        name = canonical(dist.name)
        if name not in versions:
            continue
        if name not in remaining or versions[name] != dist.version:
            raise ValueError(f"Duplicate or mismatched installation of {name}")
        remaining.remove(name)
        module = name.replace("-", "_")
        info = f"{module}-{dist.version}.dist-info"
        included = set()
        for entry in dist.files or ():
            top = entry.parts[0]
            if top.lower() == info.lower():
                if entry.name not in {"METADATA", "WHEEL"} and not entry.name.upper().startswith(
                        ("LICENCE", "LICENSE", "AUTHORS", "NOTICE", "COPYING")):
                    continue
            elif top == module or str(entry) == module + ".py":
                if any(part in {"test", "tests", "testsuite", "__pycache__"} for part in entry.parts):
                    continue
                if entry.suffix != ".py" and str(entry) not in DATA:
                    continue
            else:
                continue
            if ".." in entry.parts or "\\" in str(entry) or entry.is_absolute():
                raise ValueError("Unsafe wheel path")
            data = read_file(site, str(entry))
            digest = base64.urlsafe_b64encode(sha256(data).digest()).decode("ascii").rstrip("=")
            if not entry.hash or entry.hash.mode != "sha256" or entry.hash.value != digest:
                raise ValueError(f"Installed file differs from wheel RECORD for {name}: {entry}")
            if entry.name == "WHEEL":
                if b"root-is-purelib: true" not in data.lower() or not re.search(rb"(?m)^Tag: py3-none-any\r?$", data):
                    raise ValueError(f"Expected a pure Python wheel for {name}")
            key = "vendor/" + str(entry)
            if key in files:
                raise ValueError("Duplicate wheel file")
            files[key] = data
            included.add(entry.name)
        if (not {"METADATA", "WHEEL"} <= included
                or not any(n.upper().startswith(("LICENCE", "LICENSE", "COPYING")) for n in included)
                or not any(n.endswith(".py") for n in included)):
            raise ValueError(f"Incomplete installation or missing license for {name}")
    if remaining:
        raise ValueError(f"Missing distributions: {sorted(remaining)}")
    return files


def pack(source, output):
    source = source.resolve(strict=True)
    files = {name: read_file(source, name) for name in SOURCES}
    files["START-HERE.md"] = read_file(source, "deploy/ui/START-HERE.md")
    files["Atlas.py"] = LAUNCHER
    files.update(vendor(SITE, pins(files["deploy/requirements.lock"])))
    with output.open("xb") as stream, ZipFile(stream, "w") as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
    return sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Assemble the offline Atlas demo in its pinned build image")
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out", type=Path, required=True, help="a new ZIP file in an existing directory")
    args = parser.parse_args()
    print(pack(args.source, args.out), args.out)
