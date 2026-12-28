"""Configure isolated PLE runs and analyze the official evaluator's results."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import random
import re
import shutil
import shlex
import statistics
import subprocess
import sys
from urllib.parse import urlsplit

import yaml


STUDY_PLAN = (
    ("a-base32", "a", "baseline", 32),
    ("a-verify32", "a", "verified", 32),
    ("b-base32", "b", "baseline", 32),
    ("b-verify32", "b", "verified", 32),
    ("a-verify16", "a", "verified", 16),
    ("a-verify64", "a", "verified", 64),
)
# The kit validates a static public HTTPS name in submission.yaml. Local
# addresses are valid only as runtime overrides, never in the committed entry.
LOCAL_PLACEHOLDER = "https://llm.example.org/v1"

# These are outcomes of the harness policy, including unsuccessful attempts
# within its own limits. Keep them in the denominator. An external refusal,
# exception or unrecognized termination cannot establish a comparable run.
POLICY_STOPS = frozenset({
    "finished", "checkpoint", "budget", "token_budget", "review_budget",
    "deadline", "invalid_turns", "unresolved_brief",
})
REGRADED = "ok; graded again from its deliverables"


def check_endpoint(model, url):
    if not model.startswith("openai-compatible/"):
        if url:
            raise ValueError("a model base URL requires openai-compatible/<model>")
        return
    if not url:
        raise ValueError("supply the runtime model base URL for openai-compatible/<model>")
    try:
        endpoint = urlsplit(url)
        if (endpoint.scheme in {"http", "https"} and endpoint.hostname and endpoint.port != 0
                and "@" not in endpoint.netloc and not endpoint.netloc.endswith(":")
                and not re.search(r"[\\?#\s\x00-\x1f\x7f]", url)
                and not endpoint.path.rstrip("/").endswith("/chat/completions")
                and endpoint.hostname != "llm.example.org"):
            return
    except ValueError:
        pass
    raise ValueError("supply a valid credential-free HTTP(S) model base URL without /chat/completions")


def git(cwd, *args):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def dev_set_digest(dev):
    # The kit hashes parsed YAML. This differs from the downloaded HF revision.
    canonical = json.dumps(dev, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def committed_harness_tree(entry):
    """Match kit.artifacts.harness_tree using the prepared Git commit."""
    listing = subprocess.check_output(["git", "ls-tree", "-rz", "HEAD"], cwd=entry)
    files = {}
    for item in listing.split(b"\0"):
        if not item:
            continue
        head, path = item.split(b"\t", 1)
        if (path == b".env" or re.match(rb"(dev[-_]?)?artifacts?(/|$)", path, re.I)
                or re.match(rb"runs/[^/]+/artifacts(/|$)", path)):
            continue
        mode, _, oid = head.split()
        files[path] = b" ".join((mode, oid, path)) + b"\n"
    return hashlib.sha256(b"".join(files[p] for p in sorted(files))).hexdigest()


def prepare_matrix(args):
    """Prepare configured clones and print the evaluator commands without starting inference."""
    if args.model_a == args.model_b:
        raise ValueError("choose two distinct models for the study")
    if args.out.exists():
        raise ValueError("choose a new study directory")
    models = {"a": args.model_a, "b": args.model_b}
    endpoints = {family: getattr(args, f"model_{family}_base_url", None) for family in models}
    for family, model in models.items():
        check_endpoint(model, endpoints[family])
    for name, family, variant, cap in STUDY_PLAN:
        env_file = getattr(args, f"model_{family}_env_file", None) or args.env_file
        launch(argparse.Namespace(
            entry=args.entry, kit=args.kit, env_file=env_file, out=args.out / name,
            model=models[family], model_base_url=endpoints[family], variant=variant, cap=cap,
            tasks=None, trials=1, attempts=1, prepare_only=True,
        ))
    return 0


def launch(args):
    source, kit, folder = (p.resolve() for p in (args.entry, args.kit, args.out))
    if source == folder or source in folder.parents:
        raise ValueError("place the experiment folder outside the entry")
    if source != Path(git(source, "rev-parse", "--show-toplevel")).resolve():
        raise ValueError("the entry must have its own git repository")
    if not (kit / "eval/run.py").is_file():
        raise ValueError("the kit directory must contain eval/run.py")
    if args.cap > 256:
        raise ValueError("Atlas Caliper supports a maximum of 256 model calls per task")
    check_endpoint(args.model, args.model_base_url)
    structured = getattr(args, "structured_turns", False)
    if structured and not args.model.startswith("openai-compatible/"):
        raise ValueError("structured turns require an openai-compatible development endpoint")
    dev = yaml.safe_load((kit / "eval/dev_set.yaml").read_text(encoding="utf-8"))
    cohort = sorted(t["id"] for t in dev["tasks"])
    selected = args.tasks.split(",") if args.tasks else cohort
    if len(selected) != len(set(selected)) or set(selected) - set(cohort):
        raise ValueError("task selection contains an unknown or duplicate ID")
    source_commit = git(source, "rev-parse", "HEAD")
    kit_commit = git(kit, "rev-parse", "HEAD")
    if git(source, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("commit tracked source changes before launching a study")
    if git(kit, "status", "--porcelain", "--untracked-files=no"):
        raise ValueError("the evaluator has tracked edits; use a clean kit revision")
    folder.mkdir(parents=True, exist_ok=False)
    entry = folder / "entry"
    git(folder, "clone", "--quiet", "--local", "--no-hardlinks", "--", str(source), str(entry))
    git(entry, "checkout", "--quiet", "--detach", source_commit)
    manifest = entry / "submission.yaml"
    spec = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    spec["model_api"] = args.model
    if args.model_base_url:
        spec["model_base_url"] = LOCAL_PLACEHOLDER
    else:
        spec.pop("model_base_url", None)
    env = spec.setdefault("env", {})
    env.update(PLE_VARIANT=args.variant, PLE_MAX_CALLS=str(args.cap))
    if structured:
        env.update(PLE_STRUCTURED_TURNS="1", PLE_MAX_OUTPUT_TOKENS="1200", PLE_TEXT_ONLY="1")
    manifest.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    git(entry, "add", "submission.yaml")
    git(entry, "-c", "user.name=Atlas Caliper study", "-c", "user.email=study@localhost",
        "commit", "--quiet", "--allow-empty", "-m", "Configure study condition")
    meta = {
        "model": args.model, "variant": args.variant, "cap": args.cap,
        "turn_settings": {k: env.get(k) for k in ("PLE_STRUCTURED_TURNS", "PLE_MAX_OUTPUT_TOKENS", "PLE_TEXT_ONLY")},
        "submission": spec["name"], "dev_set": dev_set_digest(dev), "tasks_repo": dev["tasks_repo"],
        "source_commit": source_commit, "kit_commit": kit_commit,
        "condition_commit": git(entry, "rev-parse", "HEAD"),
        "harness_tree": committed_harness_tree(entry),
        "cohort": cohort, "selected": sorted(selected),
        "domains": {t["id"]: t.get("domain", "") for t in dev["tasks"]},
        "grading": {t["id"]: t.get("grading", "") for t in dev["tasks"]},
    }
    (folder / "study.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    command = ["uv", "run", "python", "eval/run.py", str(entry), "--no-export",
               "--trials", str(args.trials), "--out", str(folder / "run")]
    if args.model_base_url:
        command.extend(["--model-base-url", args.model_base_url])
    if getattr(args, "attempts", None):
        command.extend(["--attempts", str(args.attempts)])
    if args.env_file:
        command.extend(["--env-file", str(args.env_file.resolve())])
    if args.tasks:
        command.extend(["--tasks", args.tasks])
    print(f"From {kit}\n{shlex.join(command)}", flush=True)
    return 0 if args.prepare_only else subprocess.run(command, cwd=kit).returncode


def validate_export(folder, meta, official):
    """Bind the kit's normalized rewards and harness provenance to this condition."""
    record = load(folder / "run/export.json")
    harness = record["harness"]
    if harness.get("dirty") is not False:
        raise ValueError(f"{folder}: a clean harness at the time of the run is required")
    for key in ("source_commit", "condition_commit", "kit_commit"):
        if not re.fullmatch("[0-9a-f]{40}", meta.get(key, "")):
            raise ValueError(f"{folder}: missing or invalid {key}")
    if (harness.get("commit") != meta["condition_commit"]
            or not re.fullmatch("[0-9a-f]{64}", meta.get("harness_tree") or "")
            or harness.get("tree") != meta["harness_tree"]):
        raise ValueError(f"{folder}: exported harness commit or tree does not match the prepared condition")
    if (harness.get("model_api") != meta["model"] or harness.get("name") != meta["submission"]
            or official.get("submission") != meta["submission"]):
        raise ValueError(f"{folder}: exported model or submission differs from the prepared condition")
    if (not re.fullmatch("[0-9a-f]{64}", meta.get("dev_set", ""))
            or record.get("dev_set") != meta["dev_set"]
            or official.get("tasks_repo") != meta["tasks_repo"]
            or not re.fullmatch("[0-9a-f]{40}", official.get("tasks_revision") or "")):
        raise ValueError(f"{folder}: invalid dataset provenance or dev set mismatch")
    by_task = {item["task"]: item for item in record["rows"]}
    if len(by_task) != len(record["rows"]) or set(by_task) != set(meta["selected"]):
        raise ValueError(f"{folder}: export rows do not match the selected cohort")
    for row in official["tasks"]:
        saved = by_task[row["id"]]
        # export.json calls the normalized score 'reward'. results.json also
        # includes a separate raw reward, which may use a different scale.
        if (saved.get("measured") is not True or type(saved.get("reward")) not in (int, float)
                or saved["reward"] != row["score"]
                or saved.get("trial") != row["trial"] or saved.get("ended") != row["status"]):
            raise ValueError(f"{folder}: export and result disagree for {row['id']}")


def measured_scores(official):
    """Return evaluator measurements for diagnostics, independent of run eligibility."""
    scores = {}
    for row in official["tasks"]:
        if row.get("measured") is not True:
            continue
        task, score = row["id"], row.get("score")
        if (task in scores or type(score) not in (int, float)
                or not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError(f"duplicate or invalid measured score for {task}")
        scores[task] = score
    return scores


def check_ending(row):
    # A grader replay can succeed (kind=ok) even if the original harness
    # failed. The kit preserves the original ending in the text status.
    grade = row.get("graded_by", "")
    if (row.get("kind") != "ok" or row.get("status") != (REGRADED if grade else "ok")
            or not isinstance(grade, str) or row.get("artifact") or row.get("claimed") is not None
            or grade and (Path(grade).is_absolute() or ".." in Path(grade).parts
                          or Path(grade) == Path(row["trial"]))):
        raise ValueError(f"{row['id']}: measured score {row['score']} is diagnostic only; "
                         "missing or unsuccessful live harness ending")


def telemetry(run_dir, row, meta):
    trial = row.get("trial")
    if not trial or Path(trial).is_absolute() or ".." in Path(trial).parts:
        raise ValueError(f"{row['id']}: missing or invalid trial path")
    log = (run_dir / trial / "agent/serve.log").resolve()
    if run_dir.resolve() not in log.parents or not log.is_file():
        raise ValueError(f"{row['id']}: missing or unsafe trial log")
    records = []
    with log.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            if "PLE_METRICS " in line:
                records.append(json.loads(line.split("PLE_METRICS ", 1)[1]))
    if len(records) != 1 or not isinstance(records[0], dict):
        raise ValueError(f"{row['id']}: expected one PLE_METRICS record")
    metrics = records[0]
    if type(metrics.get("max_calls")) is not int or metrics["max_calls"] != meta["cap"]:
        raise ValueError(f"{row['id']}: runtime budget differs from configured cap")
    if (metrics.get("model") != meta["model"].split("/", 1)[-1]
            or metrics.get("variant") != meta["variant"]):
        raise ValueError(f"{row['id']}: runtime model or variant differs from configuration")
    for key in ("calls", "usage_calls", "prompt_tokens", "completion_tokens", "checks", "repairs"):
        if type(metrics.get(key)) is not int or metrics[key] < 0:
            raise ValueError(f"{row['id']}: invalid or missing counter {key}")
    if not 0 <= metrics["usage_calls"] <= metrics["calls"] <= meta["cap"] or not metrics.get("stop_reason"):
        raise ValueError(f"{row['id']}: inconsistent call counts or missing stop reason")
    if (not isinstance(metrics["stop_reason"], str) or metrics["stop_reason"] not in POLICY_STOPS
            or metrics.get("last_http_error") == 402):
        raise ValueError(f"{row['id']}: measured score {row['score']} is diagnostic only; "
                         "unexpected harness or endpoint stop")
    if type(metrics.get("token_budget")) is not int or metrics["token_budget"] < 1:
        raise ValueError(f"{row['id']}: invalid or missing runtime token budget")
    usage = row.get("tokens") or {}
    for name, key in (("input", "prompt_tokens"), ("output", "completion_tokens")):
        # The evaluator omits zero-valued usage fields.
        if type(usage.get(name, 0)) is not int or usage.get(name, 0) != metrics[key]:
            raise ValueError(f"{row['id']}: {name} token count differs between evaluator and harness")
    return metrics


def read_condition(folder, pilot):
    meta = load(folder / "study.json")
    official = load(folder / "run/results.json")
    if (any(not isinstance(meta.get(k), str) or not meta[k].strip()
            for k in ("model", "submission", "tasks_repo"))
            or meta.get("variant") not in ("baseline", "verified")
            or type(meta.get("cap")) is not int or not 1 <= meta["cap"] <= 256):
        raise ValueError(f"{folder}: missing or invalid study configuration")
    if meta["model"] != official["model"] or official.get("artifacts"):
        raise ValueError(f"{folder}: expected a live run of {meta['model']}")
    if official["complete"] is not True or official.get("unmeasured") != []:
        raise ValueError(f"{folder}: finish or regrade unmeasured tasks before comparing runs")
    expected = sorted(meta["selected"] if pilot else meta["cohort"])
    rows = official["tasks"]
    if (not rows or sorted(r["id"] for r in rows) != expected or len(expected) != len(set(expected))
            or sorted(meta["selected"]) != expected or not set(expected).issubset(meta["cohort"])):
        raise ValueError(f"{folder}: results do not cover the complete requested cohort")
    scores = measured_scores(official)
    if set(scores) != set(expected):
        raise ValueError(f"{folder}: unmeasured scores in requested cohort")
    if any(not isinstance(r.get("trial"), str) or not r["trial"].strip() for r in rows):
        raise ValueError(f"{folder}: missing or invalid trial path")
    for row in rows:
        check_ending(row)
    if (official.get("tasks_dir") is not None or not isinstance(official.get("tasks_revision"), str)
            or not official["tasks_revision"].strip()
            or not isinstance(official.get("judge_model"), str) or not official["judge_model"].strip()):
        raise ValueError(f"{folder}: missing official dataset revision or judge model")
    if len({(folder / "run" / r["trial"]).resolve() for r in rows}) != len(rows):
        raise ValueError(f"{folder}: multiple tasks share a trial")
    validate_export(folder, meta, official)
    tasks = {}
    for row in rows:
        seconds = row.get("seconds")
        if seconds is not None and (type(seconds) not in (int, float) or not math.isfinite(seconds) or seconds < 0):
            raise ValueError(f"{folder}: invalid runtime for {row['id']}")
        metrics = telemetry(folder / "run", row, meta)
        calls = metrics["calls"]
        # Treat partial provider usage as unavailable for token comparisons.
        full_usage = calls > 0 and calls == metrics["usage_calls"] and row.get("tokens")
        total = metrics["prompt_tokens"] + metrics["completion_tokens"] if full_usage else None
        tasks[row["id"]] = {
            "domain": meta.get("domains", {}).get(row["id"], ""),
            "grading": meta.get("grading", {}).get(row["id"], ""),
            "score": scores[row["id"]], "seconds": seconds, "tokens": total,
            "token_budget": metrics["token_budget"],
            "calls": calls, "checks": metrics["checks"], "repairs": metrics["repairs"],
            "stop": metrics["stop_reason"], "status": row["status"],
            "trial": row.get("trial", ""), "graded_by": row.get("graded_by", ""),
        }
    if len({r["token_budget"] for r in tasks.values()}) != 1:
        raise ValueError(f"{folder}: inconsistent runtime token budgets")
    return {
        **meta, "name": folder.name, "tasks": tasks,
        "judge": official["judge_model"], "revision": official["tasks_revision"],
    }


def mean_metric(rows, key):
    values = [r[key] for r in rows]
    return statistics.mean(values) if all(v is not None for v in values) else None


def csv_write(path, rows, fields):
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def check_task_pair(before, after):
    if not before or before.keys() != after.keys():
        raise ValueError("comparisons require identical nonempty task IDs")
    if any(before[t].get("token_budget") != after[t].get("token_budget") for t in before):
        raise ValueError("comparisons require the same runtime token budget")


def change(before, after):
    """Within-task score change and paired bootstrap over the measured tasks."""
    check_task_pair(before, after)
    diffs = [after[t]["score"] - before[t]["score"] for t in sorted(before)]
    rng = random.Random(1009)
    samples = sorted(statistics.mean(rng.choices(diffs, k=len(diffs))) for _ in range(2000))
    result = dict(tasks=len(diffs), mean_delta=statistics.mean(diffs),
                  lo95=samples[49], hi95=samples[1949],
                  improved=sum(d > 0 for d in diffs), tied=diffs.count(0),
                  regressed=sum(d < 0 for d in diffs))
    for metric in ("score", "seconds", "calls", "tokens"):
        left = mean_metric(before.values(), metric)
        right = mean_metric(after.values(), metric)
        result[f"from_{metric}"] = left
        result[f"to_{metric}"] = right
        if metric != "score":
            result[f"delta_{metric}"] = None if left is None or right is None else right - left
    return result


def check_comparison(conditions):
    """Validate the common controls before grouping or computing differences."""
    if not conditions:
        return
    first = conditions[0]
    for c in conditions:
        if any(c.get(k) != first.get(k) for k in ("judge", "tasks_repo", "dev_set", "revision",
                                                  "source_commit", "kit_commit", "submission", "turn_settings")):
            raise ValueError("comparisons require the same judge, dataset, code and evaluator revisions")
        check_task_pair(first["tasks"], c["tasks"])


def paired(conditions):
    check_comparison(conditions)
    groups = defaultdict(dict)
    for c in conditions:
        bucket = groups[c["model"], c["cap"]]
        if c["variant"] in bucket:
            raise ValueError("duplicate model/variant/budget condition; compare one replicate per report")
        bucket[c["variant"]] = c
    pairs = []
    for (model, cap), group in sorted(groups.items()):
        if set(group) != {"baseline", "verified"}:
            continue
        base, verified = group["baseline"]["tasks"], group["verified"]["tasks"]
        pairs.append(dict(model=model, cap=cap, **change(base, verified)))
    return pairs


def scaling(conditions, cost):
    check_comparison(conditions)
    groups = defaultdict(list)
    for c in conditions:
        groups[c["model"], c["variant"]].append(c)
    steps = []
    for (model, variant), group in sorted(groups.items()):
        group.sort(key=lambda c: c["cap"])
        for low, high in zip(group, group[1:]):
            if low["cap"] == high["cap"]:
                raise ValueError("duplicate model/variant/budget condition")
            stats = change(low["tasks"], high["tasks"])
            # Only call a step flat if the whole interval stays within one score point.
            flat = (len(group) >= 3 and stats["tasks"] == 29 and stats[f"delta_{cost}"] > 0
                    and stats["lo95"] >= -0.01 and stats["hi95"] <= 0.01)
            steps.append(dict(model=model, variant=variant, low_cap=low["cap"], high_cap=high["cap"],
                              cost_axis=cost, plateau_supported=flat, **stats))
    return steps


def loss_labels(focus, annotation_path):
    tasks = focus["tasks"]
    labels = {task: "Full credit" if r["score"] == 1 else "Unreviewed lost credit"
              for task, r in tasks.items()}
    if annotation_path:
        seen = set()
        with annotation_path.open(encoding="utf-8-sig", newline="") as f:
            for note in csv.DictReader(f):
                task = note["task"]
                cause = note["primary_cause"].strip()
                if task not in tasks or task in seen:
                    raise ValueError(f"unknown or duplicate annotated task: {task}")
                if note.get("condition", focus["name"]) != focus["name"] or (
                        note.get("score") and float(note["score"]) != tasks[task]["score"]):
                    raise ValueError(f"{task}: annotation belongs to a different condition or score")
                seen.add(task)
                if not cause:
                    continue
                if tasks[task]["score"] == 1 or not note["evidence"].strip():
                    raise ValueError(f"{task}: a cause needs lost credit and an evidence locator")
                labels[task] = cause
    return labels


def report_conditions(args):
    """Keep kit exports untouched and opt in to first-measurement recovery."""
    batches = defaultdict(list)
    names = {p.resolve().name for p in args.conditions}
    for name, retry in getattr(args, "retry", None) or ():
        if args.pilot or name not in names:
            raise ValueError("--retry needs a named full condition, not a pilot")
        batches[name].append(Path(retry).resolve())
    if not batches:
        return [read_condition(p.resolve(), args.pilot) for p in args.conditions]
    if __package__:
        from .study_retries import read_recovered_condition
    else:
        from study_retries import read_recovered_condition
    return [read_recovered_condition(p.resolve(), batches[p.resolve().name])
            if p.resolve().name in batches else read_condition(p.resolve(), False)
            for p in args.conditions]


def analyze(args):
    conditions = report_conditions(args)
    first = conditions[0]
    if not args.pilot and len(first["tasks"]) != 29:
        raise ValueError("expected 29 dev tasks for a full report; use --pilot for a subset")
    by_name = {c["name"]: c for c in conditions}
    if len(by_name) != len(conditions):
        raise ValueError("condition folder names must be distinct")
    if args.focus not in by_name:
        raise ValueError("--focus must be the folder name of a supplied condition")
    focus = by_name[args.focus]
    labels = loss_labels(focus, args.annotations)
    comparisons = paired(conditions)
    rows, summary, breakdown = [], [], []
    baselines = {(c["model"], c["cap"]): c["tasks"] for c in conditions if c["variant"] == "baseline"}
    for c in conditions:
        by_task = c["tasks"]
        baseline = baselines.get((c["model"], c["cap"])) if c["variant"] == "verified" else None
        for task, row in sorted(by_task.items()):
            delta = row["score"] - baseline[task]["score"] if baseline else None
            rows.append(dict(condition=c["name"], task=task, delta_vs_baseline=delta, **row))
        for axis in ("domain", "grading"):
            groups = defaultdict(list)
            for row in by_task.values():
                if row[axis]:
                    groups[row[axis]].append(row)
            for label, members in sorted(groups.items()):
                breakdown.append(dict(condition=c["name"], grouping=axis, label=label,
                                      n=len(members), mean_score=mean_metric(members, "score"),
                                      mean_seconds=mean_metric(members, "seconds")))
        summary.append({
            "condition": c["name"], "model": c["model"], "variant": c["variant"], "cap": c["cap"],
            "token_budget": next(iter(by_task.values()))["token_budget"],
            "n": len(by_task), "judge": c["judge"], "dataset_revision": c["revision"],
            "source_commit": c["source_commit"], "kit_commit": c["kit_commit"],
            "condition_commit": c["condition_commit"], "harness_tree": c["harness_tree"], "dev_set": c["dev_set"],
            **{k: mean_metric(by_task.values(), k) for k in ("score", "seconds", "calls", "tokens")},
        })
    if any(r[args.cost] is None for r in summary):
        raise ValueError(f"incomplete {args.cost} evidence; select another measured cost axis")
    steps = scaling(conditions, args.cost)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    args.out.mkdir(parents=True, exist_ok=True)
    diagram = Path(__file__).resolve().parent / "figures" / "architecture.png"
    if diagram.resolve() != (args.out / diagram.name).resolve():
        shutil.copyfile(diagram, args.out / diagram.name)
    csv_write(args.out / "tasks.csv", rows, rows[0].keys())
    csv_write(args.out / "conditions.csv", summary, summary[0].keys())
    csv_write(args.out / "groups.csv", breakdown,
              ["condition", "grouping", "label", "n", "mean_score", "mean_seconds"])
    change_fields = ["tasks", "mean_delta", "lo95", "hi95", "improved", "tied", "regressed",
                     "from_score", "to_score", "from_seconds", "to_seconds", "delta_seconds",
                     "from_calls", "to_calls", "delta_calls", "from_tokens", "to_tokens", "delta_tokens"]
    csv_write(args.out / "paired.csv", comparisons, ["model", "cap", *change_fields])
    csv_write(args.out / "scaling.csv", steps,
              ["model", "variant", "low_cap", "high_cap", "cost_axis", "plateau_supported", *change_fields])
    fields = ["condition", "task", "score", "primary_cause", "evidence"]
    review_sheet = args.out / "failure-review.csv"
    if not review_sheet.exists():
        csv_write(review_sheet, [dict(condition=focus["name"], task=t, score=focus["tasks"][t]["score"],
                                      primary_cause="", evidence="") for t in sorted(labels)], fields)
    cohort = f"{len(focus['tasks'])} " + ("pilot tasks" if args.pilot else "dev tasks")
    fig, ax = plt.subplots(figsize=(10, 5.7))
    for (model, variant) in sorted({(r["model"], r["variant"]) for r in summary}):
        group = sorted((r for r in summary if r["model"] == model and r["variant"] == variant),
                       key=lambda r: r["cap"])
        ax.plot([r[args.cost] for r in group], [r["score"] for r in group], marker="o",
                linestyle="-" if variant == "verified" else "--", label=f"{model} · {variant}")
        for r in group:
            ax.annotate(f"{r['cap']}-call cap", (r[args.cost], r["score"]),
                        xytext=(3, 6), textcoords="offset points", fontsize=8)
    cost_names = {"seconds": "Harness runtime (seconds)", "calls": "Model calls",
                  "tokens": "Input + output tokens"}
    ax.set(title=f"Score and compute over {cohort}", xlabel=f"{cost_names[args.cost]} per task",
           ylabel="Mean normalized score")
    ax.margins(x=.12, y=.24)
    focus_steps = [step for step in steps
                   if (step["model"], step["variant"]) == (focus["model"], focus["variant"])]
    if focus_steps:
        last = focus_steps[-1]
        verdict = "Within ±0.01" if last["plateau_supported"] else "Plateau unresolved"
        note = (f"{focus['model']} · {focus['variant']} · {last['low_cap']} → {last['high_cap']} calls"
                f"    Δ score {last['mean_delta']:+.3f}    "
                f"95% task interval [{last['lo95']:+.3f}, {last['hi95']:+.3f}]    {verdict}")
        fig.text(.5, .025, note, ha="center", fontsize=9)
    ax.grid(axis="y", alpha=.22)
    ax.legend(fontsize=8)
    fig.tight_layout(rect=(0, .065 if focus_steps else 0, 1, 1))
    fig.savefig(args.out / "score-vs-cost.png", dpi=180)
    plt.close(fig)

    counts = Counter(labels.values()).most_common()
    fig, ax = plt.subplots(figsize=(9, max(3.4, 1.8 + .55 * len(counts))))
    bars = ax.barh([k for k, v in counts], [v for k, v in counts],
                   color=["#64858a" if k == "Full credit" else "#bf7640" for k, v in counts])
    ax.invert_yaxis()
    ax.bar_label(bars, padding=4)
    ax.set(title=f"{focus['name']} · accounting for all {cohort}", xlabel="Task count")
    ax.margins(x=.12)
    fig.tight_layout()
    fig.savefig(args.out / "failure-breakdown.png", dpi=180)
    plt.close(fig)
    print(f"Analyzed {len(conditions)} condition(s) over {cohort}. {args.out.resolve()}")
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="configure an isolated committed entry and start the kit")
    run.add_argument("--entry", type=Path, required=True)
    run.add_argument("--kit", type=Path, required=True)
    run.add_argument("--out", type=Path, required=True, help="a new experiment folder outside the entry")
    run.add_argument("--model", required=True)
    run.add_argument("--model-base-url", help="base URL for a local openai-compatible/model")
    run.add_argument("--variant", choices=("baseline", "verified"), required=True)
    run.add_argument("--cap", type=positive, required=True)
    run.add_argument("--structured-turns", action="store_true",
                     help="local diagnostic with constrained intake and recovery, text only, 1200 output tokens")
    run.add_argument("--env-file", type=Path)
    run.add_argument("--tasks", help="optional comma-separated pilot task IDs")
    run.add_argument("--trials", type=positive, default=1)
    run.add_argument("--attempts", type=positive, help="maximum evaluator attempts per task")
    run.add_argument("--prepare-only", action="store_true")
    matrix = commands.add_parser("matrix", help="prepare the six full conditions without running the evaluator")
    matrix.add_argument("--entry", type=Path, required=True)
    matrix.add_argument("--kit", type=Path, required=True)
    matrix.add_argument("--out", type=Path, required=True)
    matrix.add_argument("--model-a", default="google-cloud/gemini-4-neon")
    matrix.add_argument("--model-b", default="google-cloud/gpt-oss-120b")
    matrix.add_argument("--model-a-base-url", help="runtime URL for a self-hosted model A")
    matrix.add_argument("--model-b-base-url", help="runtime URL for a self-hosted model B")
    matrix.add_argument("--env-file", type=Path)
    matrix.add_argument("--model-a-env-file", type=Path, help="override --env-file for model A only")
    matrix.add_argument("--model-b-env-file", type=Path, help="override --env-file for model B only")
    report = commands.add_parser("report", help="make paired comparisons and figures from completed runs")
    report.add_argument("conditions", type=Path, nargs="+")
    report.add_argument("--focus", required=True, help="condition folder name for failure breakdown")
    report.add_argument("--out", required=True, type=Path)
    report.add_argument("--cost", choices=("seconds", "calls", "tokens"), default="seconds")
    report.add_argument("--annotations", type=Path)
    report.add_argument("--retry", action="append", nargs=2, metavar=("CONDITION", "FOLDER"),
                        help="append a missing-task retry, in execution order, to a full condition")
    report.add_argument("--pilot", action="store_true", help="allow identical subsets; label plots as pilot")
    args = parser.parse_args()
    try:
        if args.command == "matrix":
            return prepare_matrix(args)
        return launch(args) if args.command == "run" else analyze(args)
    except (OSError, KeyError, TypeError, ValueError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"study: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
