"""Prepare and audit a private, local-only PLE task image override.

This is for a disk-constrained development study. It does not edit the pinned
dataset, the official kit, or a scored run, and it never starts an evaluation.
The resulting task directory must be supplied explicitly with --tasks-dir.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import tempfile
import tomllib


SHA = re.compile(r"[0-9a-f]{40}\Z")
IMAGE_ID = re.compile(r"sha256:[0-9a-f]{64}\Z")
VERSION = 1


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_digest(path: pathlib.Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def files(folder: pathlib.Path) -> dict[str, str]:
    require(folder.is_dir(), f"missing directory: {folder}")
    result: dict[str, str] = {}
    for path in folder.rglob("*"):
        require(not path.is_symlink(), f"symlink in task: {path}")
        if path.is_file():
            result[path.relative_to(folder).as_posix()] = file_digest(path)
    return result


def tree_sha256(folder: pathlib.Path) -> str:
    """Match the pinned kit's sorted <file sha>  <relative path> manifest."""
    listing = "".join(
        f"{sha}  {name}\n" for name, sha in sorted(files(folder).items())
        if "__pycache__" not in pathlib.PurePosixPath(name).parts
    )
    return digest(listing.encode())


def run_json(command: list[str]) -> object:
    result = subprocess.run(
        command, check=True, capture_output=True, text=True, timeout=30
    )
    return json.loads(result.stdout)


def image(tag: str) -> dict[str, str]:
    raw = run_json(["docker", "image", "inspect", tag])
    require(isinstance(raw, list) and len(raw) == 1, f"image absent: {tag}")
    found = raw[0]
    image_id = found["Id"]
    require(bool(IMAGE_ID.fullmatch(image_id)), f"invalid image ID: {tag}")
    require(
        (found["Os"], found["Architecture"]) == ("linux", "amd64"),
        f"image platform is not linux/amd64: {tag}",
    )
    repo = tag.split(":", 1)[0]
    refs = sorted(
        ref for ref in found.get("RepoDigests", [])
        if ref.startswith(f"{repo}@sha256:")
    )
    require(refs, f"no pinned local repo digest for {tag}")
    ref = refs[0]
    via_ref = run_json(["docker", "image", "inspect", ref])
    require(via_ref[0]["Id"] == image_id, f"digest alias changed: {ref}")
    return {"tag": tag, "reference": ref, "image_id": image_id}


def insert_image(text: bytes, reference: str) -> bytes:
    decoded = text.decode("utf-8")
    parsed = tomllib.loads(decoded)
    require("docker_image" not in parsed.get("environment", {}),
            "source task already sets environment.docker_image")
    newline = "\r\n" if b"\r\n" in text else "\n"
    lines = decoded.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if line.strip() == "[environment]"]
    require(len(matches) == 1, "expected one [environment] table")
    line = f'docker_image = "{reference}"{newline}'
    lines.insert(matches[0] + 1, line)
    changed = "".join(lines).encode("utf-8")
    require(tomllib.loads(changed.decode("utf-8"))["environment"]["docker_image"]
            == reference, "override TOML failed to parse")
    require(changed.replace(line.encode("utf-8"), b"", 1) == text,
            "override changed more than one line")
    return changed


def selected_tasks(results: dict, mode: str, expected: int | None) -> list[str]:
    rows = results["tasks"]
    if mode == "failed":
        chosen = [row["id"] for row in rows
                  if not row["measured"] and row["kind"] == "grader failed"
                  and row.get("trial")]
    else:
        chosen = [row["id"] for row in rows]
    require(len(chosen) == len(set(chosen)), "duplicate task ID in results")
    require(bool(chosen), "no tasks selected")
    if expected is not None:
        require(len(chosen) == expected,
                f"expected {expected} tasks, selected {len(chosen)}")
    return chosen


def prepare(args: argparse.Namespace) -> None:
    run = args.run.resolve(strict=True)
    results_path = run / "results.json"
    result_bytes = results_path.read_bytes()
    results = json.loads(result_bytes)
    revision = results["tasks_revision"]
    require(bool(SHA.fullmatch(revision)), "run has no pinned dataset revision")
    if args.expected_revision:
        require(revision == args.expected_revision, "dataset revision mismatch")
    source = args.cache.resolve(strict=True) / revision / "tasks"
    require(source.is_dir(), f"pinned task cache missing: {source}")
    kit = args.kit.resolve(strict=True)
    kit_sha = subprocess.run(
        ["git", "-C", str(kit), "rev-parse", "HEAD"], check=True,
        capture_output=True, text=True,
    ).stdout.strip()
    if args.expected_kit_sha:
        require(kit_sha == args.expected_kit_sha, "kit commit mismatch")
    chosen = selected_tasks(results, args.mode, args.expected)
    output = args.output.resolve()
    require(not output.exists(), f"output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)

    planned: list[dict] = []
    for task_id in chosen:
        require(bool(re.fullmatch(r"[a-z0-9][a-z0-9-]*", task_id)),
                f"unsafe task ID: {task_id}")
        task = source / task_id
        config = tomllib.loads((task / "task.toml").read_text("utf-8"))
        source_sha = tree_sha256(task)
        env_sha = tree_sha256(task / "environment")
        row = {"id": task_id, "source_sha256": source_sha,
               "environment_sha256": env_sha, "image": None}
        if config.get("metadata", {}).get("verifier_image") == "task":
            tag = f"plebench-task-{task_id}:{env_sha[:20]}"
            row["image"] = image(tag)
            original_verifier = run / "tasks" / task_id / "tests" / "Dockerfile"
            require(original_verifier.read_bytes() ==
                    f"FROM {tag}\nCOPY . /tests\n".encode(),
                    f"original verifier base differs: {task_id}")
        elif args.mode == "failed":
            raise ValueError(f"failed task lacks pinned prebuilt image: {task_id}")
        planned.append(row)

    with tempfile.TemporaryDirectory(prefix="ple-prebuilt-", dir=output.parent) as tmp:
        staging = pathlib.Path(tmp)
        target = staging / "tasks"
        target.mkdir()
        for row in planned:
            task_id = row["id"]
            shutil.copytree(source / task_id, target / task_id)
            if row["image"]:
                toml = target / task_id / "task.toml"
                toml.write_bytes(insert_image(
                    toml.read_bytes(), row["image"]["reference"]
                ))
        manifest = {
            "version": VERSION, "purpose": "local-only prebuilt image override",
            "mode": args.mode, "run": str(run),
            "results_sha256": digest(result_bytes),
            "dataset_revision": revision, "source_tasks": str(source),
            "kit_sha": kit_sha, "tasks": planned,
        }
        (staging / "manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        verify(staging / "manifest.json")
        staging.rename(output)
    print(f"Prepared {len(chosen)} private task copies; "
          f"{sum(bool(row['image']) for row in planned)} use pinned images.")
    print(f"Manifest: {output / 'manifest.json'}")


def verify(manifest_path: pathlib.Path) -> None:
    manifest_path = manifest_path.resolve(strict=True)
    manifest = json.loads(manifest_path.read_text("utf-8"))
    require(manifest["version"] == VERSION, "unsupported manifest version")
    run = pathlib.Path(manifest["run"])
    require(digest((run / "results.json").read_bytes()) ==
            manifest["results_sha256"], "original result changed")
    source = pathlib.Path(manifest["source_tasks"])
    target = manifest_path.parent / "tasks"
    expected = {row["id"] for row in manifest["tasks"]}
    require({path.name for path in target.iterdir()} == expected,
            "task directory set changed")
    for row in manifest["tasks"]:
        task_id = row["id"]
        original = source / task_id
        copied = target / task_id
        require(tree_sha256(original) == row["source_sha256"],
                f"pinned source changed: {task_id}")
        require(tree_sha256(original / "environment") ==
                row["environment_sha256"],
                f"environment changed: {task_id}")
        before = files(original)
        after = files(copied)
        require(before.keys() == after.keys(), f"file set changed: {task_id}")
        for name in before.keys() - {"task.toml"}:
            require(before[name] == after[name], f"file changed: {task_id}/{name}")
        source_toml = (original / "task.toml").read_bytes()
        copy_toml = (copied / "task.toml").read_bytes()
        if row["image"]:
            info = row["image"]
            require(copy_toml == insert_image(source_toml, info["reference"]),
                    f"task metadata changed beyond one line: {task_id}")
            current = image(info["tag"])
            require(current == info, f"pinned image changed: {task_id}")
            require(tree_sha256(copied / "environment")[:20] ==
                    info["tag"].rsplit(":", 1)[1],
                    f"image tag does not match environment: {task_id}")
            verifier = run / "tasks" / task_id / "tests" / "Dockerfile"
            require(verifier.read_bytes() ==
                    f"FROM {info['tag']}\nCOPY . /tests\n".encode(),
                    f"original verifier base changed: {task_id}")
        else:
            require(copy_toml == source_toml,
                    f"unoptimized task metadata changed: {task_id}")
    print(f"Verified {len(expected)} task copies, image IDs and verifier bases.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prep = commands.add_parser("prepare")
    prep.add_argument("--run", type=pathlib.Path, required=True)
    prep.add_argument("--cache", type=pathlib.Path, required=True,
                      help="parent of <dataset-revision>/tasks")
    prep.add_argument("--kit", type=pathlib.Path, required=True)
    prep.add_argument("--output", type=pathlib.Path, required=True)
    prep.add_argument("--mode", choices=("failed", "all"), default="failed")
    prep.add_argument("--expected", type=int)
    prep.add_argument("--expected-revision")
    prep.add_argument("--expected-kit-sha")
    check = commands.add_parser("verify")
    check.add_argument("manifest", type=pathlib.Path)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args)
    else:
        verify(args.manifest)


if __name__ == "__main__":
    main()
