"""Run real synthetic acceptance checks against one immutable local Docker image ID."""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory


def require(condition, label):
    if not condition:
        raise ValueError(label)


def fingerprint(project, plan, tag):
    """Independent implementation of the documented canonical manifest for test fixtures."""
    snapshot = {"project_id": tag, "plan_sha256": sha256(plan.read_bytes()).hexdigest(),
                "files": {p.name: sha256(p.read_bytes()).hexdigest() for p in project.iterdir()}}
    serialized = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(serialized.encode()).hexdigest()


def check(image, root):
    require(re.fullmatch(r"sha256:[a-f0-9]{64}", image), "Expected an immutable local image ID")
    require(os.name == "posix" and os.getuid() != 0, "Use an unprivileged Linux or WSL shell")
    require("," not in str(root), "Use a temporary path without commas")
    common = ["docker", "run", "--rm", "--pull", "never", "--network", "none", "--read-only",
              "--security-opt", "no-new-privileges", "--cap-drop", "ALL", "--memory", "1g",
              "--cpus", "1", "--pids-limit", "64", "--tmpfs", "/tmp:rw,noexec,nosuid,nodev,size=192m"]
    owner = ["--user", f"{os.getuid()}:{os.getgid()}"]
    inputs, outputs = root / "sample", root / "reports"
    outputs.mkdir()
    input_mount = ["--mount", f"type=bind,source={inputs},target=/in,readonly"]
    output_mount = ["--mount", f"type=bind,source={outputs},target=/out"]
    cases = []

    def run(label, arguments, *, flags=(), code=0):
        result = subprocess.run([*common, *flags, image, *arguments], capture_output=True,
                                text=True, timeout=75, stdin=subprocess.DEVNULL)
        require(result.returncode == code, f"{label} returned unexpected status {result.returncode}")
        require("ATLAS_SYNTHETIC_PRIVATE" not in result.stdout + result.stderr, "Fixture contents in logs")
        return result.stdout.strip()

    guard = (
        "import os,pathlib,sys; p=pathlib.Path; "
        "s=dict(line.split(':',1) for line in p('/proc/self/status').read_text().splitlines() if ':' in line); "
        "sys.exit(0 if os.getuid()==10001 and int(s['CapEff'],16)==0 and int(s['NoNewPrivs'])==1 "
        "and os.statvfs('/').f_flag & os.ST_RDONLY and set(os.listdir('/sys/class/net'))=={'lo'} "
        "and not p('harness.py').exists() and not p('deploy/workspace_server.py').exists() else 1)"
    )
    run("image isolation", ["-c", guard], flags=["--entrypoint", "python"])
    cases.append("runtime_isolation")
    run("initialize", ["init", "/out/sample"],
        flags=[*owner, "--mount", f"type=bind,source={root},target=/out"])
    project, plan = inputs / "project", inputs / "policy/checks.json"
    issued = project / "issued.csv"
    original, approved_plan = issued.read_bytes(), plan.read_bytes()
    tag = "Plant-11"
    source = ["--project", "/in/project", "--plan", "/in/policy/checks.json", "--project-id"]
    approved = run("fingerprint", ["fingerprint", *source, tag], flags=[*owner, *input_mount])
    require(approved == fingerprint(project, plan, tag), "Unexpected example fingerprint")
    cases.append("independent_fingerprint")
    run("unapproved_rejected", ["review", *source, tag, "--out", "/out/unapproved"],
        flags=[*owner, *input_mount, *output_mount], code=2)
    require(not (outputs / "unapproved").exists(), "Unapproved review created output")
    cases.append("unapproved_rejected")

    def review(label, digest, *, status="hold", project_id=tag, reason="Snapshot approval", advice=False):
        before = fingerprint(project, plan, project_id)
        invocation = ["review", *source, project_id, "--approved-digest", digest, "--out", "/out/" + label]
        if advice:
            invocation.append("--advise")
        stdout = run(label, invocation, flags=[*owner, *input_mount, *output_mount],
                     code=0 if status == "checked" else 1)
        require(before == fingerprint(project, plan, project_id), "Input bytes changed")
        folder = outputs / label
        require({f.name for f in folder.iterdir()} == {"report.json", "report.html"}, "Incomplete publication")
        r = json.loads((folder / "report.json").read_bytes())
        require(r["human_review_required"] is True and r["approval_mode"] == "approved_batch"
                and r["status"] == json.loads(stdout)["status"] == status,
                "Incorrect or inconsistent decision")
        require("Human review required" in (folder / "report.html").read_text(), "Review notice missing")
        if reason:
            require(r.get("stage") == reason and not r["files"] and not r["results"]
                    and "approved_digest" not in r and r["advisor"] == "off", "Approval fail-open")
        else:
            require(r["approved_digest"] == digest and r["approved_files"] == 2
                    and r["results"][0]["expected"] == 1000, "Incorrect fixture evidence")
        cases.append(label)
        return r

    valid = review("approved", approved, status="checked", reason=None)
    target = outputs / "approved/report.json"
    first = target.read_bytes()
    run("retry", ["review", *source, tag, "--approved-digest", approved, "--out", "/out/approved"],
        code=2, flags=[*owner, *input_mount, *output_mount])
    require(target.read_bytes() == first, "Retry altered evidence")
    cases.append("overwrite_rejected")
    review("wrong_project", approved, project_id="Plant-12")
    plan.write_bytes(b"ATLAS_SYNTHETIC_PRIVATE")
    review("changed_plan", approved, advice=True)
    plan.write_bytes(approved_plan)
    extra = project / "unexpected.csv"
    extra.write_bytes(b"ATLAS_SYNTHETIC_PRIVATE")
    review("extra_file", approved)
    extra.unlink()
    link = project / "linked.csv"
    link.symlink_to("issued.csv")
    review("linked_input", approved)
    link.unlink()
    issued.write_bytes(b"total_cm\n10\n")
    review("changed_input", approved)
    changed = fingerprint(project, plan, tag)
    wrong = review("wrong_quantity", changed, reason=None)
    require(wrong["calculations"] == ["mismatch"] and wrong["results"][0]["residual"] == -990,
            "Wrong measurement held for an unrelated reason")
    issued.write_bytes(original)
    error = review("advisor_unavailable", approved, reason=None, advice=True)
    require(error["advisor"] == "unavailable", "Unavailable advice did not fail closed")
    restored = review("restored", approved, status="checked", reason=None)
    require(all(restored[key] == valid[key] for key in ("files", "results", "plan_sha256", "calculations")),
            "Restored review differs")
    require(first == target.read_bytes(), "Original report changed")
    return {"image": image, "scope": "synthetic isolated batch", "passed": cases, "count": len(cases)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="sha256 ID from docker build --iidfile")
    try:
        with TemporaryDirectory(prefix="atlas-batch-") as directory:
            result = check(parser.parse_args().image, Path(directory).resolve())
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, TypeError) as exc:
        print("Batch acceptance failed.", str(exc) if type(exc) is ValueError else type(exc).__name__,
              file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
