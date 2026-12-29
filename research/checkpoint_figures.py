"""Render honest interim figures from the pinned, incomplete PLE checkpoint."""
import json
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "evidence/729e278-first-fifteen.json"
OUT = ROOT / "figures"


def save(fig, name):
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / name, dpi=220, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def main():
    facts = json.loads(SOURCE.read_text(encoding="utf-8"))
    rows = facts["measured_rows"]
    assert facts["measured"] == len(rows) == 15
    assert facts["unmeasured"] == 14 and len(rows) + facts["unmeasured"] == 29
    assert sum(r["calls"] for r in rows) == facts["calls"] == 118
    assert len({r["task"] for r in rows}) == 15
    assert [(r["task"], r["score"]) for r in rows if r["score"]] == [("les-mesh-resolution", 1)]

    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 10, "axes.spines.top": False,
                         "axes.spines.right": False})
    counts = Counter((r["calls"], r["score"]) for r in rows)
    fig, ax = plt.subplots(figsize=(9.3, 5.5), layout="constrained")
    for (calls, score), n in sorted(counts.items()):
        color = "#b4552a" if score else "#007768"
        ax.scatter(calls, score, s=210 + 170*n, c=color, alpha=.83, edgecolors="white", linewidths=2)
        if n > 1:
            ax.annotate(f"{n} tasks", (calls, score), xytext=(0, 0),
                        textcoords="offset points", ha="center", va="center",
                        color="white", weight="bold", fontsize=10)
        elif not score:
            ax.annotate("1 task", (calls, score), xytext=(19, 16),
                        textcoords="offset points", color="#17303a", fontsize=9)
    ax.annotate("1 task, full local credit\nInvalid 877-byte .docx", (8, 1),
                xytext=(-18, -48), textcoords="offset points", ha="right",
                color="#89401d", fontsize=9)
    ax.set(xlim=(5.4, 8.6), ylim=(-.15, 1.17), xticks=[6, 7, 8], yticks=[0, .5, 1],
           xlabel="Atlas worker calls per task", ylabel="Recorded local judge score (0 to 1)",
           title="Score versus calls at an incomplete checkpoint")
    ax.grid(alpha=.15)
    fig.text(.07, -.01, "15 of 29 tasks measured in one Gemma condition. 14 have no grade. No 29-task mean or model comparison.",
             color="#4b5c65", fontsize=9)
    save(fig, "checkpoint-score-vs-calls.png")

    categories = Counter(r["primary_failure"] for r in rows)
    order = ["Missing ZIP archive", "Unchanged submission stub", "Missing deliverable rendering",
             "No deliverable captured", "Invalid IFC file", "Invalid Word package despite full credit"]
    assert [categories[k] for k in order] == [7, 2, 2, 2, 1, 1]
    names = order + ["Judge failures, no grade", "Evaluator or unstarted, no grade"]
    values = [categories[k] for k in order] + [4, 10]
    assert sum(values) == 29
    fig, ax = plt.subplots(figsize=(10.8, 5.7), layout="constrained")
    colors = ["#007768"]*5 + ["#b4552a"] + ["#8997a0"]*2
    bars = ax.barh(names[::-1], values[::-1], color=colors[::-1])
    ax.bar_label(bars, labels=[str(v) for v in values[::-1]], padding=4)
    ax.set(xlim=(0, 11.5), xlabel="Tasks", title="Failure and missing-grade breakdown across the 29 dev tasks")
    ax.text(9, 2.8, "Measured 15\nUnmeasured 14", fontsize=10,
            bbox={"boxstyle": "round", "facecolor": "#f2f5f5", "edgecolor": "#d5dede"})
    fig.text(.07, -.01, "Primary measured failure from saved files and verifier. Grey bars are unmeasured tasks, not failures.",
             color="#4b5c65", fontsize=9)
    save(fig, "checkpoint-failure-breakdown.png")


if __name__ == "__main__":
    main()
