"""Check Atlas draft evidence offline. Never submit or load provider settings.

Run python research/check_release.py --study REPORT [--sha SHA] [--writeup FILE].
REPORT is the output of study.py report, after reviewing failure-review.csv.
Checks local file structure and consistency. Raw traces, PNG meaning, the exact
published tree, official kit checks and Kaggle fields still need separate review.
"""

import argparse
from hashlib import sha256
from io import BytesIO
import math
import os
from pathlib import Path, PureWindowsPath
import re
import subprocess
import sys

from PIL import Image
import yaml

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from deploy import workspace_bench as bench


# PLE kit 5cf736f8. Recheck both pins if adopting a different public manifest.
# First is study.dev_set_digest. Second binds the sorted task IDs to this cohort.
DEV_SET = "85ad6d96fbf76ee64d9fb6339b3bf342b07128a2ebadc0a10f008c95dac01a48"
COHORT = "aea8d12e0369cbcf3c5f59f982f12530258ba35a52e9611354cfd0625867ae2a"
# google-research/ple 40357c9 adds Helium without changing the public cohort.
SPONSORED = {"google-cloud/" + model for model in (
    "gemini-4-argon", "gemini-4-carbon", "gemini-4-neon", "gemini-4-hydrogen", "gemini-helium",
    "gemini-3.8-flash", "gemini-3.1-pro-preview", "claude-opus-5-5", "gpt-oss-120b",
    "glm-5.2", "gemma-4-26b", "llama-4-maverick")}
INVALID = (OSError, *bench.INVALID)
MODEL_TODO = "Include measured 29-task rows for at least two models in the writeup table."
JUDGE_TODO = "Identify the common dev judge by model name in the writeup."
SCALING_TODO = "Generate scaling.csv from matched full runs at different call caps."
FAILURE_TODO = "Review failure-review.csv for all 29 tasks and regenerate the annotated breakdown."


def _label(text):
    return re.sub("[^a-z0-9]", "", text.casefold())


def _model(name):
    return _label(name.rsplit("/", 1)[-1])


def _table_models(draft, conditions):
    """Read the Model / Tasks scored / Score columns of Markdown tables."""
    fields = {}
    measured = set()
    for line in draft.splitlines():
        if not line.strip().startswith("|"):
            fields = {}
            continue
        cells = [c.strip(" *_`") for c in line.strip().strip("|").split("|")]
        names = [_label(c) for c in cells]
        if {"model", "score"} <= set(names):
            fields = {key: i for i, key in enumerate(names)}
            continue
        row = {k: cells[i] for k, i in fields.items() if i < len(cells)}
        if row.get("tasksscored", row.get("tasks")) != "29":
            continue
        value = row.get("score", "")
        if not re.fullmatch(r"[01](?:\.[0-9]+)?", value):
            continue
        for c in conditions.values():
            if (_model(row.get("model", "")) == _model(c["model"])
                    and row.get("calllimit", c["cap"]) == c["cap"]
                    and math.isclose(float(value), float(c["score"]), abs_tol=.0005)):
                measured.add(_model(c["model"]))
    return measured


def _report(folder):
    # The dashboard reader already cross-checks means, paired IDs, status, policy
    # stops, judge, dataset, source, evaluator and runtime budgets. It redacts
    # model names, so read just the required columns again for local matching.
    summary = bench._export(folder)
    columns = ("condition", "model", "variant", "cap", "score", "calls", "tokens", "seconds",
               "judge", "dev_set", "source_commit", "condition_commit")
    conditions = {r["condition"]: r for r in bench._rows(folder / "conditions.csv", columns, 24)}
    if (any(c["n"] != 29 for c in summary)
            or any(r["dev_set"] != DEV_SET for r in conditions.values())
            or {r["condition_commit"] for r in conditions.values()} != {c["condition_commit"] for c in summary}
            or len({c["condition_commit"] for c in summary}) != len(summary)
            or len({(_model(c["model"]), c["variant"], c["cap"]) for c in conditions.values()}) != len(summary)):
        raise ValueError()
    trials = {key: set() for key in conditions}
    tasks = {key: {} for key in conditions}
    for r in bench._rows(folder / "tasks.csv", ("condition", "task", "score", "trial"), 24 * 29):
        name, trial = r["condition"], PureWindowsPath(r["trial"])
        if not trial.parts or trial.anchor or ".." in trial.parts or trial in trials[name]:
            raise ValueError()
        trials[name].add(trial)
        tasks[name][r["task"]] = float(r["score"])
    for scores in tasks.values():
        if len(scores) != 29 or sha256("\n".join(sorted(scores)).encode()).hexdigest() != COHORT:
            raise ValueError()
    return conditions, tasks


def _git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=ROOT, timeout=10, stderr=subprocess.DEVNULL,
        env={**os.environ, "GIT_NO_LAZY_FETCH": "1"})


def _mapping(node, *, allow_env=False):
    """Accept only string fields and the nested string env map. Reject duplicates."""
    if not isinstance(node, yaml.MappingNode) or node.tag != "tag:yaml.org,2002:map":
        raise ValueError()
    fields = {}
    for key, value in node.value:
        if key.tag != "tag:yaml.org,2002:str" or key.value in fields:
            raise ValueError()
        if allow_env and key.value == "env":
            fields[key.value] = _mapping(value)
        elif isinstance(value, yaml.ScalarNode) and value.tag == "tag:yaml.org,2002:str":
            fields[key.value] = value.value
        else:
            raise ValueError()
    return fields


def _model_switch(diff, measured_model):
    # Only an in-place change of the ordinary submission file is eligible.
    # Checking the raw diff also catches file mode changes and renamed files.
    match = re.fullmatch(rb":(100644|100755) \1 ([a-f0-9]{40}) ([a-f0-9]{40}) M\0submission\.yaml\0", diff)
    if not match or measured_model.partition("/")[0] not in ("openai-compatible", "openai", "gemini", "anthropic"):
        return False
    manifests = []
    for blob in match.groups()[1:]:
        oid = blob.decode("ascii")
        if not 0 < int(_git("cat-file", "-s", oid)) <= 262144:
            return False
        node = yaml.compose(_git("cat-file", "blob", oid), Loader=yaml.SafeLoader)
        manifests.append(_mapping(node, allow_env=True))
    old, new = manifests
    if old.pop("model_api", None) != measured_model or new.pop("model_api", None) not in SPONSORED:
        return False
    if measured_model.startswith("openai-compatible/"):
        if not old.pop("model_base_url", None):
            return False
    return "model_base_url" not in new and old == new


def _related(sha, conditions):
    """Permit artifacts and a local-to-sponsored model change only."""
    if not re.fullmatch("[a-f0-9]{40}", sha):
        return False
    if any(sha in (r["source_commit"], r["condition_commit"]) for r in conditions.values()):
        return True
    for r in conditions.values():
        try:
            diff = _git("diff", "--raw", "-z", "--no-abbrev", "--no-renames", "--ignore-submodules=none",
                        "--no-ext-diff", "--no-textconv", r["condition_commit"], sha, "--", ".", ":(exclude)artifacts/")
            if not diff or _model_switch(diff, r["model"]):
                return True
        except (*INVALID, subprocess.SubprocessError, yaml.YAMLError):
            continue
    return False


def _scaling(folder, conditions):
    fields = ("model", "variant", "low_cap", "high_cap", "cost_axis", "tasks", "from_score", "to_score",
              "mean_delta", "from_calls", "to_calls", "from_seconds", "to_seconds", "from_tokens", "to_tokens")
    index = {(r["model"], r["variant"], r["cap"]): r for r in conditions.values()}
    seen = set()
    for r in bench._rows(folder / "scaling.csv", fields, 24):
        axis = r["cost_axis"]
        step = r["model"], r["variant"], r["low_cap"], r["high_cap"]
        if (r["tasks"] != "29" or axis not in ("calls", "seconds", "tokens")
                or int(r["low_cap"]) >= int(r["high_cap"]) or step in seen):
            return False
        seen.add(step)
        for cap, prefix in ((r["low_cap"], "from_"), (r["high_cap"], "to_")):
            measured = index[r["model"], r["variant"], cap]
            if any(not math.isclose(float(measured[key]), float(r[prefix + key])) for key in ("score", axis)):
                return False
        if not math.isclose(float(r["mean_delta"]), float(r["to_score"]) - float(r["from_score"]), abs_tol=1e-12):
            return False
    return bool(seen)


def _losses(folder, tasks):
    fields = ("condition", "task", "score", "primary_cause", "evidence")
    rows = list(bench._rows(folder / "failure-review.csv", fields, 29))
    if len(rows) != 29 or len({r["condition"] for r in rows}) != 1:
        return False
    scores = tasks[rows[0]["condition"]]
    if {r["task"] for r in rows} != scores.keys():
        return False
    reviewed = False
    for r in rows:
        score = scores[r["task"]]
        if float(r["score"]) != score:
            return False
        if r["primary_cause"].strip():
            if score == 1 or not r["evidence"].strip():
                return False
            reviewed = True
    # Ambiguous losses can remain unlabeled, per the report instructions.
    return reviewed or all(s == 1 for s in scores.values())


def _figure(path):
    raw = bench._read(path, 16 * 1024**2)
    with Image.open(BytesIO(raw), formats=["PNG"]) as image:
        image.verify()
    return sha256(raw).digest()


def check(writeup, sha, study=None, *, figures=ROOT / "research/figures"):
    problems = []
    try:
        draft = bench._read(writeup.absolute(), 262144).decode("utf-8-sig").strip()
    except INVALID:
        draft = ""
    words = len(draft.split())
    if not 0 < words < 2000:
        problems.append("Supply a readable draft under 2,000 words including Markdown syntax.")
    if (not re.fullmatch("[a-f0-9]{40}", sha)
            or re.findall(r"\b[a-f0-9]{40}\b", draft.partition("\n")[0]) != [sha]):
        problems.append("Put the single exact 40-character release commit on the first line.")
    if not re.search(r"https://github\.com/ab-naidu/Atlas/?(?=[)\s]|$)", draft):
        problems.append("Include the Atlas repository URL and verify it in Project Links.")
    folder = study.absolute() if study else None
    images = set()
    for name in ("cover.png", "architecture.png", "score-vs-cost.png", "failure-breakdown.png"):
        base = figures if name in ("cover.png", "architecture.png") else folder
        try:
            if base is None:
                raise ValueError()
            digest = _figure(base / name)
            if digest in images:
                raise ValueError()
            images.add(digest)
        except (*INVALID, SyntaxError, Image.DecompressionBombError):
            problems.append(f"Supply a distinct readable {name} and check its gallery placement.")
    try:
        if folder is None:
            raise ValueError()
        conditions, tasks = _report(folder)
    except INVALID:
        problems.append("Supply --study with a complete, consistent 29-task study.py report from the pinned kit.")
        return words, problems + [MODEL_TODO, JUDGE_TODO, SCALING_TODO, FAILURE_TODO]
    if not _related(sha, conditions):
        problems.append("Match the draft SHA to the study. Only artifacts and a local-to-sponsored model switch may differ.")
    if len(_table_models(draft, conditions)) < 2:
        problems.append(MODEL_TODO)
    judge = _model(next(iter(conditions.values()))["judge"])
    if (judge in ("", "none", "pending", "unknown", "na", "tbd")
            or not any("judg" in line.casefold() and judge in _label(line) for line in draft.splitlines())):
        problems.append(JUDGE_TODO)
    for test, source, todo in ((_scaling, conditions, SCALING_TODO), (_losses, tasks, FAILURE_TODO)):
        try:
            valid = test(folder, source)
        except INVALID:
            valid = False
        if not valid:
            problems.append(todo)
    return words, problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, help="Directory generated by study.py report")
    parser.add_argument("--writeup", type=Path, default=ROOT / "research/writeup.md")
    parser.add_argument("--sha", help="Expected release SHA, defaults to local Git HEAD")
    args = parser.parse_args(argv)
    if args.sha is None:
        try:
            args.sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True,
                                               stderr=subprocess.DEVNULL).strip()
        except (OSError, subprocess.CalledProcessError):
            args.sha = ""
    words, problems = check(args.writeup, args.sha, args.study)
    print(f"Local draft evidence check. {words} words including Markdown syntax.")
    for item in problems:
        print(f"TODO  {item}")
    print("Review the published commit, kit checks, source evidence, figures and Kaggle fields separately.")
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
