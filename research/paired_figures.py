"""Render the local two-worker comparison from sanitized task rows, offline.

Run python -m research.paired_figures [--input JSON] [--out DIRECTORY].
Validation checks internal consistency. It cannot verify the private trials.
"""
import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re
from statistics import fmean

from matplotlib.figure import Figure


ROOT = Path(__file__).resolve().parent
GEMMA, QWEN = "Gemma 3 4B", "Qwen3 4B Instruct"
PINNED = {
    "source_commit": "729e278351c1439a036cae7480acb125489ef599",
    "kit_commit": "40357c967e22240509792623c54ffd4a61e044d3",
    "dataset_revision": "a10b6d1b56534e2b029615b9df903e13d0a20ad7",
    "scope": "local-only modified prebuilt-image staging, separate from unmodified evaluator",
    "judge": "local Gemma 3 4B for both worker models",
}
INVALID = "Positive rubric grade; invalid DOCX"
POSITIVE = {INVALID, "Positive rubric grade; DOCX structure passed",
            "Positive rubric grade; format unassessed"}
MISSING = {"Solar app startup; no grade", "Judge failed; no grade",
           "Unattempted; no grade", "Other missing grade"}
ZERO = {"Missing ZIP archive", "Invalid IFC file", "Unchanged submission stub",
        "Missing deliverable rendering", "No deliverable captured", "Verifier found no submission",
        "No rubric criterion passed", "Measured zero; cause under review"}
INK, TEAL, VIOLET, RED, GREY = "#102e37", "#007768", "#70469b", "#ad3734", "#697e88"


def check_row(row):
    fields = {"task", "measured", "score", "calls", "tokens", "category"}
    if (not fields <= row.keys() <= fields | {"missing_kind"}
            or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", row["task"])
            or type(row["measured"]) is not bool):
        raise ValueError("Expected a sanitized task row")
    score, calls, tokens = row["score"], row["calls"], row["tokens"]
    if not row["measured"]:
        if (score, calls, tokens) != (None, None, None) or row["category"] not in MISSING:
            raise ValueError("Missing grades require null score and cost")
    elif (type(score) not in (float, int) or not 0 <= score <= 1
          or type(calls) is not int or not 0 <= calls <= 8
          or tokens is not None and (type(tokens) is not int or tokens < 0
                                     or (calls == 0) != (tokens == 0))
          or row["category"] not in (POSITIVE if score else ZERO)
          or "missing_kind" in row):
        raise ValueError("Inconsistent measured score, cost or outcome")


def compare(data):
    """Match by task ID. A missing token count excludes only the cost point."""
    if (any(data.get(k) != v for k, v in PINNED.items())
            or set(data["models"]) != {GEMMA, QWEN}):
        raise ValueError("Expected the pinned local study and both worker models")
    cohorts = {}
    for name, condition in data["models"].items():
        rows = condition["rows"]
        for row in rows:
            check_row(row)
        cohort = {r["task"]: r for r in rows}
        count = sum(r["measured"] for r in rows)
        if (len(rows) != 29 or len(cohort) != 29 or count != condition["measured"]
                or 29 - count != condition["unmeasured"]):
            raise ValueError("Expected 29 unique tasks and matching measured counts")
        mean = condition.get("full_cohort_mean")
        if mean is not None and (count != 29 or type(mean) not in (float, int)
                                 or not math.isclose(mean, fmean(r["score"] for r in rows))):
            raise ValueError("Unsupported full-cohort mean")
        cohorts[name] = cohort
    if cohorts[GEMMA].keys() != cohorts[QWEN].keys():
        raise ValueError("Worker task sets differ")
    ids = sorted(t for t in cohorts[GEMMA] if all(rows[t]["measured"] for rows in cohorts.values()))
    if not ids:
        raise ValueError("No tasks measured for both workers")
    pairs = {name: [rows[t] for t in ids] for name, rows in cohorts.items()}
    summary = {"tasks_measured_for_both": len(ids),
               "means_on_those_tasks": {k: fmean(r["score"] for r in v) for k, v in pairs.items()}}
    return pairs, summary


def page(title, subtitle):
    fig = Figure(figsize=(11, 6.6), facecolor="white")
    fig.text(.045, .94, title, size=20, color=INK, weight="bold")
    fig.text(.046, .885, subtitle, size=11, color=TEAL, weight="bold")
    fig.text(.045, .035, "Atlas Caliper   /   729e278     •     Local PLE study with modified task staging"
             "     •     Gemma 3 4B graded rubric items for both workers", color=GREY, size=9)
    return fig


def render(data, out):
    pairs, summary = compare(data)
    count = summary["tasks_measured_for_both"]
    fig = page("Task score versus worker tokens",
               f"Descriptive means use the same {count} of 29 tasks with grades for both workers.")
    axes = fig.subplots(2, 1, sharex=True)
    fig.subplots_adjust(left=.10, right=.96, top=.77, bottom=.22, hspace=.58)
    for ax, name, color in zip(axes, (GEMMA, QWEN), (TEAL, VIOLET)):
        points = [r for r in pairs[name] if r["tokens"] is not None]
        mean = summary["means_on_those_tasks"][name]
        ax.set_title(f"{name}    /    paired mean {mean:.3f}    /    {len(points)} tasks with token counts",
                     loc="left", color=color, size=11, weight="bold")
        ax.scatter([r["tokens"] / 1000 for r in points], [r["score"] for r in points],
                   color=color, s=62, alpha=.75, edgecolors="white", zorder=3)
        invalid = [r for r in points if r["category"] == INVALID]
        ax.scatter([r["tokens"] / 1000 for r in invalid], [r["score"] for r in invalid],
                   edgecolors=RED, facecolors="none", s=130, linewidths=1.5, zorder=4)
        ax.set(ylim=(-.12, 1.12), yticks=[0, .5, 1], ylabel="Local score")
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(alpha=.2)
    axes[-1].set_xlim(left=0)
    axes[-1].set_xlabel("Worker input and output tokens per task (thousands)")
    fig.text(.045, .085, "Red rings mark invalid Word files. Points can overlap. Token counts exclude judging and setup.",
             size=10, color=INK)
    out.mkdir(parents=True, exist_ok=True)
    fig.savefig(out / "local-score-vs-tokens.png", dpi=200)

    gemma = data["models"][GEMMA]
    counts = Counter(r["category"] for r in gemma["rows"])
    fig = page("Gemma outcomes across 29 development tasks",
               f"{gemma['measured']} measured   /   {gemma['unmeasured']} without a grade   /   One outcome per task")
    ax = fig.add_axes([.405, .17, .53, .64])
    labels = sorted(counts, key=lambda s: (s in MISSING, s in POSITIVE, -counts[s], s))
    colors = [GREY if s in MISSING else RED if s == INVALID else TEAL if s in POSITIVE else "#ae5529"
              for s in labels]
    bars = ax.barh([s.replace("; ", " · ") for s in labels], [counts[s] for s in labels], color=colors)
    ax.invert_yaxis()
    ax.bar_label(bars, padding=5)
    ax.set_xlim(0, max(counts.values()) + 1)
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, labelsize=10)
    ax.set_xticks([])
    fig.text(.045, .085, "Grey marks missing grades. Red marks positive scores with Word files that failed the separate format check.",
             size=10, color=INK)
    fig.savefig(out / "local-failure-breakdown.png", dpi=200)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "evidence/729e278-local-pair.json")
    parser.add_argument("--out", type=Path, default=ROOT / "figures")
    args = parser.parse_args()
    print(json.dumps(render(json.loads(args.input.read_text(encoding="utf-8")), args.out), indent=2))


if __name__ == "__main__":
    main()
