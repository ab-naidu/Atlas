"""Configure isolated PLE runs and analyze the official evaluator's results."""

from __future__ import annotations

import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
import random
import shlex
import statistics
import subprocess
import sys
from urllib.parse import urlsplit

import yaml


def git(cwd, *args):
    return subprocess.check_output(["git", *args], cwd=cwd, text=True).strip()


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return number


def launch(args):
    source, kit, folder = (p.resolve() for p in (args.entry, args.kit, args.out))
    if source == folder or source in folder.parents:
        raise ValueError("place the experiment folder outside the entry")
    if source != Path(git(source, "rev-parse", "--show-toplevel")).resolve():
        raise ValueError("the entry must have its own git repository")
    if not (kit / "eval/run.py").is_file():
        raise ValueError("the kit directory must contain eval/run.py")
    if args.cap > 256:
        raise ValueError("FieldCheck supports a maximum of 256 model calls per task")
    if args.model_base_url:
        endpoint = urlsplit(args.model_base_url)
        if (endpoint.scheme not in {"http", "https"} or not endpoint.hostname
                or endpoint.username or endpoint.password or endpoint.query or endpoint.fragment):
            raise ValueError("supply a credential-free HTTP(S) model base URL")
    dev = yaml.safe_load((kit / "eval/dev_set.yaml").read_text(encoding="utf-8"))
    cohort = sorted(t["id"] for t in dev["tasks"])
    selected = args.tasks.split(",") if args.tasks else cohort
    if len(selected) != len(set(selected)) or set(selected) - set(cohort):
        raise ValueError("task selection contains an unknown or duplicate ID")
    source_commit = git(source, "rev-parse", "HEAD")
    kit_commit = git(kit, "rev-parse", "HEAD")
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
        spec["model_base_url"] = args.model_base_url
    else:
        spec.pop("model_base_url", None)
    env = spec.setdefault("env", {})
    env.update(PLE_VARIANT=args.variant, PLE_MAX_CALLS=str(args.cap))
    manifest.write_text(yaml.safe_dump(spec, sort_keys=False), encoding="utf-8")
    git(entry, "add", "submission.yaml")
    git(entry, "-c", "user.name=FieldCheck study", "-c", "user.email=study@localhost",
        "commit", "--quiet", "--allow-empty", "-m", "Configure study condition")
    meta = {
        "model": args.model, "variant": args.variant, "cap": args.cap,
        "source_commit": source_commit, "kit_commit": kit_commit,
        "condition_commit": git(entry, "rev-parse", "HEAD"),
        "cohort": cohort, "selected": sorted(selected),
        "domains": {t["id"]: t.get("domain", "") for t in dev["tasks"]},
        "grading": {t["id"]: t.get("grading", "") for t in dev["tasks"]},
    }
    (folder / "study.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    command = ["uv", "run", "python", "eval/run.py", str(entry), "--no-export",
               "--trials", str(args.trials), "--out", str(folder / "run")]
    if args.env_file:
        command.extend(["--env-file", str(args.env_file.resolve())])
    if args.tasks:
        command.extend(["--tasks", args.tasks])
    print(f"From {kit}\n{shlex.join(command)}", flush=True)
    return 0 if args.prepare_only else subprocess.run(command, cwd=kit).returncode


def telemetry(run_dir, row):
    trial = row.get("trial")
    if not trial:
        return {}
    log = (run_dir / trial / "agent/serve.log").resolve()
    if run_dir.resolve() not in log.parents or not log.is_file():
        return {}
    metrics = {}
    with log.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            if "PLE_METRICS " in line:
                try:
                    data = json.loads(line.split("PLE_METRICS ", 1)[1])
                    if isinstance(data, dict):
                        metrics = data
                except ValueError:
                    continue
    return metrics


def read_condition(folder, pilot):
    meta = load(folder / "study.json")
    official = load(folder / "run/results.json")
    if meta["model"] != official["model"] or official.get("artifacts"):
        raise ValueError(f"{folder}: expected a live run of {meta['model']}")
    if not official["complete"] or official.get("unmeasured"):
        raise ValueError(f"{folder}: finish or regrade unmeasured tasks before comparing runs")
    expected = sorted(meta["selected"] if pilot else meta["cohort"])
    rows = official["tasks"]
    if not rows or sorted(r["id"] for r in rows) != expected or len(expected) != len(set(expected)):
        raise ValueError(f"{folder}: results do not cover the complete requested cohort")
    if not official.get("tasks_revision") or not official.get("judge_model"):
        raise ValueError(f"{folder}: missing official dataset revision or judge model")
    tasks = {}
    for row in rows:
        score = row["score"]
        if row["measured"] is not True or not math.isfinite(score) or not 0 <= score <= 1:
            raise ValueError(f"{folder}: invalid or unmeasured score for {row['id']}")
        metrics = telemetry(folder / "run", row)
        if metrics.get("variant", meta["variant"]) != meta["variant"]:
            raise ValueError(f"{folder}: runtime variant differs from configured variant")
        usage = row.get("tokens") or {}
        # The kit omits zero-valued token fields. A provider may omit usage
        # for some model calls, which would make token costs look too low.
        calls = metrics.get("calls")
        full_usage = calls is not None and calls > 0 and calls == metrics.get("usage_calls")
        total = usage.get("input", 0) + usage.get("output", 0) if usage and full_usage else None
        tasks[row["id"]] = {
            "domain": meta.get("domains", {}).get(row["id"], ""),
            "grading": meta.get("grading", {}).get(row["id"], ""),
            "score": score, "seconds": row.get("seconds"), "tokens": total,
            "calls": calls, "checks": metrics.get("checks"), "repairs": metrics.get("repairs"),
            "stop": metrics.get("stop_reason", ""), "status": row["status"],
        }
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


def paired(conditions):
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
        diffs = [verified[t]["score"] - base[t]["score"] for t in sorted(base)]
        # Fixed-seed paired bootstrap across tasks; does not measure judge/run variance.
        rng = random.Random(1009)
        samples = sorted(statistics.mean(rng.choices(diffs, k=len(diffs))) for _ in range(2000))
        pairs.append(dict(model=model, cap=cap, tasks=len(diffs), mean_delta=statistics.mean(diffs),
                          lo95=samples[49], hi95=samples[1949],
                          improved=sum(d > 0 for d in diffs), tied=diffs.count(0),
                          regressed=sum(d < 0 for d in diffs)))
    return pairs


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
                seen.add(task)
                if not cause:
                    continue
                if tasks[task]["score"] == 1 or not note["evidence"].strip():
                    raise ValueError(f"{task}: a cause needs lost credit and an evidence locator")
                labels[task] = cause
    return labels


def analyze(args):
    conditions = [read_condition(path.resolve(), args.pilot) for path in args.conditions]
    first = conditions[0]
    for c in conditions:
        if any(c[k] != first[k] for k in ("judge", "revision", "source_commit", "kit_commit")):
            raise ValueError("comparisons require the same judge, dataset, code and evaluator revisions")
        if c["tasks"].keys() != first["tasks"].keys():
            raise ValueError("comparisons require identical task IDs")
    by_name = {c["name"]: c for c in conditions}
    if len(by_name) != len(conditions):
        raise ValueError("condition folder names must be distinct")
    if args.focus not in by_name:
        raise ValueError("--focus must be the folder name of a supplied condition")
    focus = by_name[args.focus]
    labels = loss_labels(focus, args.annotations)
    comparisons = paired(conditions)
    rows, summary, breakdown = [], [], []
    for c in conditions:
        by_task = c["tasks"]
        for task, row in sorted(by_task.items()):
            rows.append(dict(condition=c["name"], task=task, **row))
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
            "n": len(by_task), "judge": c["judge"], "dataset_revision": c["revision"],
            "source_commit": c["source_commit"], "kit_commit": c["kit_commit"],
            **{k: mean_metric(by_task.values(), k) for k in ("score", "seconds", "calls", "tokens")},
        })
    if any(r[args.cost] is None for r in summary):
        raise ValueError(f"incomplete {args.cost} evidence; select another measured cost axis")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    args.out.mkdir(parents=True, exist_ok=True)
    csv_write(args.out / "tasks.csv", rows, rows[0].keys())
    csv_write(args.out / "conditions.csv", summary, summary[0].keys())
    csv_write(args.out / "groups.csv", breakdown,
              ["condition", "grouping", "label", "n", "mean_score", "mean_seconds"])
    csv_write(args.out / "paired.csv", comparisons,
              ["model", "cap", "tasks", "mean_delta", "lo95", "hi95", "improved", "tied", "regressed"])
    fields = ["task", "score", "primary_cause", "evidence"]
    review_sheet = args.out / "failure-review.csv"
    if not review_sheet.exists():
        csv_write(review_sheet, [dict(task=t, score=focus["tasks"][t]["score"],
                                      primary_cause="", evidence="") for t in sorted(labels)], fields)
    cohort = f"{len(focus['tasks'])} " + ("pilot tasks" if args.pilot else "dev tasks")
    fig, ax = plt.subplots(figsize=(9, 5))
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
           ylabel="Mean normalized score", ylim=(-.04, 1.06))
    ax.grid(axis="y", alpha=.22)
    ax.legend(fontsize=8)
    fig.tight_layout()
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
    run.add_argument("--env-file", type=Path)
    run.add_argument("--tasks", help="optional comma-separated pilot task IDs")
    run.add_argument("--trials", type=positive, default=1)
    run.add_argument("--prepare-only", action="store_true")
    report = commands.add_parser("report", help="make paired comparisons and figures from completed runs")
    report.add_argument("conditions", type=Path, nargs="+")
    report.add_argument("--focus", required=True, help="condition folder name for failure breakdown")
    report.add_argument("--out", required=True, type=Path)
    report.add_argument("--cost", choices=("seconds", "calls", "tokens"), default="seconds")
    report.add_argument("--annotations", type=Path)
    report.add_argument("--pilot", action="store_true", help="allow identical subsets; label plots as pilot")
    args = parser.parse_args()
    try:
        return launch(args) if args.command == "run" else analyze(args)
    except (OSError, KeyError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"study: {exc}\n")


if __name__ == "__main__":
    sys.exit(main())
