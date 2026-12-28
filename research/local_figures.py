"""Render the four-condition Atlas laptop study from reviewed report CSVs.

Run python -m research.local_figures --study REPORT [--out DIRECTORY] after
study.py report --focus gemma-v8 --cost calls. Review the evidence and update
REPORT/failure-review.csv first. This checks report consistency, not the truth
of the original traces or the model weights behind the recorded aliases.
"""
from collections import Counter
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import argparse
import math
import re
import sys
import tempfile

from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from research import check_release as gate


INK, TEAL, RUST = "#102e37", "#066657", "#9e441a"
PAPER, GRID, SLATE = "#f6f8f4", "#c9d9d4", "#475e69"
WIDTH = 1152  # Layout dimensions in points, independent of PNG resolution.
GEMMA, QWEN = "atlas-ple-gemma", "atlas-ple-qwen"
FOCUS = "gemma-v8"
PLAN = {
    FOCUS: (GEMMA, "verified", 8, TEAL),
    "gemma-v4": (GEMMA, "verified", 4, "#315ba3"),
    "gemma-b8": (GEMMA, "baseline", 8, RUST),
    "qwen-v8": (QWEN, "verified", 8, "#744584"),
}
UNRESOLVED, FULL = "Unresolved loss", "Full credit"


@dataclass(frozen=True)
class Point:
    letter: str
    model: str
    variant: str
    cap: int
    color: str
    calls: float
    score: float


def read_report(folder):
    """Use the release checks for cohort, paired controls, means and evidence."""
    folder = folder.absolute()
    conditions, tasks = gate._report(folder)
    if set(conditions) != set(PLAN):
        raise ValueError("Unexpected conditions")
    points = []
    for letter, (key, (alias, variant, cap, color)) in zip("ABCD", PLAN.items()):
        row = conditions[key]
        if (row["model"] != f"openai-compatible/{alias}" or row["judge"] != GEMMA
                or row["variant"] != variant or int(row["cap"]) != cap):
            raise ValueError("Model, judge or condition mismatch")
        model = "Gemma 3 4B" if alias == GEMMA else "Qwen3 4B"
        points.append(Point(letter, model, variant.title(), cap, color,
                            float(row["calls"]), float(row["score"])))
    if not gate._scaling(folder, conditions) or not gate._losses(folder, tasks):
        raise ValueError("Check scaling and annotated losses")

    counts = Counter()
    fields = ("condition", "score", "primary_cause")
    for row in gate.bench._rows(folder / "failure-review.csv", fields, 29):
        label = row["primary_cause"].strip()
        if row["condition"] != FOCUS:
            raise ValueError("Expected the Gemma verified 8-call review")
        # Only concise public category names can be displayed. Evidence paths,
        # raw task text, trial identifiers and model responses stay in the CSV.
        if label:
            if (not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ,()'-]{0,55}", label)
                    or label.casefold() in {FULL.casefold(), UNRESOLVED.casefold()}):
                raise ValueError("Use a short, distinct public category label")
            counts[label] += 1
        else:
            counts[FULL if float(row["score"]) == 1 else UNRESOLVED] += 1
    return points, counts, conditions[FOCUS]["source_commit"]


def _text(ax, x, y, value, size=14, color=INK, *, bold=False, align="left"):
    return ax.text(x, y, value, color=color, fontsize=size, va="center", ha=align,
                   fontfamily="DejaVu Sans", fontweight="bold" if bold else "normal",
                   parse_math=False, usetex=False)


def _page(number, title, description, source, height=648):
    fig = Figure(figsize=(WIDTH / 72, height / 72), dpi=150, facecolor=PAPER)
    FigureCanvasAgg(fig)
    page = fig.add_axes([0, 0, 1, 1], xlim=(0, WIDTH), ylim=(height, 0))
    page.set_axis_off()
    _text(page, 43, 35, "ATLAS CALIPER    /    PLE DEVELOPMENT SET", 13, TEAL, bold=True)
    _text(page, 1109, 35, f"LOCAL ESTIMATES     /     {number:02d}", 13, TEAL, bold=True, align="right")
    _text(page, 41, 85, title, 31, bold=True)
    _text(page, 43, 128, description, 16, SLATE)
    page.hlines([158, height - 57], 43, 1109, color=GRID, lw=1)
    _text(page, 43, height - 29, "Gemma 3 4B judged rubric and mixed tasks. Automated checks used the PLE graders.",
          13, SLATE)
    _text(page, 1109, height - 29, f"Atlas  /  {source[:7]}", 13, TEAL, align="right", bold=True)
    return fig, page


def _score_strings(points):
    # Show enough decimals to distinguish even very close means from each
    # other, exact zero and full credit. A task score has six decimal places.
    values = {p.score for p in points} | {0.0, 1.0}
    for precision in range(4, 9):
        formatted = {v: f"{v:.{precision}f}" for v in values}
        if len(values) == len(set(formatted.values())):
            return [formatted[p.score] for p in points]
    raise ValueError("Scores exceed the evaluator's precision")


def _distance_to_line(point, start, end):
    dx, dy = end[0] - start[0], end[1] - start[1]
    fraction = ((point[0] - start[0]) * dx + (point[1] - start[1]) * dy) / (dx * dx + dy * dy)
    t = max(0, min(1, fraction))
    return math.dist(point, (start[0] + t * dx, start[1] + t * dy))


def _position_labels(points, width, height, top):
    """Place letter keys in display space. Never displace the measured points."""
    targets = [(p.calls * width / 8, p.score * height / top) for p in points]
    placed = []
    for x, y in targets:
        # Prefer short leaders. Allow room for a fan at the edges if multiple
        # conditions are coincident or within a marker width of each other.
        cluster = sum(math.dist((x, y), t) < 14 for t in targets)
        candidates = []
        for angle in (45, 135, 315, 225, *range(0, 360, 10)):
            theta = math.radians(angle)
            for radius in (28, 45, 64, 85, 110):
                u, v = x + radius * math.cos(theta), y + radius * math.sin(theta)
                spot = u, v
                if (not (13 <= u <= width - 13 and 13 <= v <= height - 13)
                        or any(math.dist(spot, t) < 18 for t in targets)
                        or any(math.dist(spot, t) < 28 for t in placed)):
                    continue
                touches = sum(_distance_to_line(t, (x, y), spot) < 13 for t in placed)
                touches += sum(_distance_to_line(spot, a, b) < 13 for a, b in zip(targets, placed))
                cost = abs(radius - (45 if cluster >= 3 else 28)) + 150 * touches
                candidates.append((cost, spot))
        placed.append(min(candidates, key=lambda item: item[0])[1])
    return [(u - x, v - y) for (u, v), (x, y) in zip(placed, targets)]


def score_figure(points, source):
    fig, page = _page(1, "Score vs. model calls",
                      "Each point averages the same 29 tasks. A normalized score of 1 earns full credit.", source)
    left, width, height, baseline = 110, 437, 285, 509
    top = max(p.score for p in points) or 1
    top = next(v for v in (.0001, .0002, .0005, .001, .002, .005, .01, .02, .05, .1, .2, .5, 1)
               if v >= top)
    ax = fig.add_axes([left / WIDTH, 1 - baseline / 648, width / WIDTH, height / 648],
                      xlim=(0, 8), ylim=(0, top), facecolor=PAPER)
    _text(page, left, 189, "Mean normalized score", 14, bold=True)
    _text(page, left + width / 2, 565, "Mean agent calls per task", 14, align="center", bold=True)
    ticks = [top * n / 5 for n in range(6)]
    ax.set_yticks(ticks, [f"{v:.6f}".rstrip("0").rstrip(".") for v in ticks])
    ax.set_xticks(range(9))
    ax.tick_params(colors=SLATE, labelsize=13, length=0, pad=10)
    ax.spines[:].set_visible(False)
    ax.grid(visible=True, color=GRID, lw=.85)
    ax.axhline(0, color=SLATE, lw=1.3, clip_on=False)
    for p, (du, dv) in zip(points, _position_labels(points, width, height, top)):
        ax.plot([p.calls, p.calls + du * 8 / width], [p.score, p.score + dv * top / height],
                color=p.color, lw=1.25, zorder=2)
        ax.plot(p.calls, p.score, marker="o", color=INK, markersize=8, clip_on=False, zorder=4)
        ax.annotate(p.letter, (p.calls, p.score), xytext=(du, dv), textcoords="offset points",
                    ha="center", va="center", weight="bold", fontsize=13, color="white",
                    bbox=dict(boxstyle="circle,pad=.25", fc=p.color, ec="none"), zorder=3)

    page.vlines(589, 183, 567, color=GRID)
    for x, name in [(657, "Model"), (869, "Cap"), (967, "Calls"), (1099, "Score")]:
        _text(page, x, 189, name, 14, bold=True, align="left" if name == "Model" else "right")
    page.hlines([211 + 76 * i for i in range(5)], 611, 1109, color=GRID)
    for index, (p, score) in enumerate(zip(points, _score_strings(points))):
        y = 249 + index * 76
        _text(page, 628, y, p.letter, 13, "white", align="center", bold=True).set_bbox(
            dict(boxstyle="circle,pad=.25", fc=p.color, ec="none"))
        _text(page, 657, y - 10, p.model, 15, bold=True)
        version = " · Instruct 2507" if p.model == "Qwen3 4B" else ""
        _text(page, 657, y + 12, p.variant + version, 13, SLATE)
        _text(page, 869, y, p.cap, 15, align="right")
        _text(page, 967, y, f"{p.calls:.2f}", 15, align="right")
        _text(page, 1099, y, score, 15 if len(score) <= 8 else 13, bold=True, align="right")
    _text(page, 615, 537, "Calls measure actual use and exclude the judge.", 13, SLATE)
    _text(page, 615, 560, "The cap limits agent calls on each task.", 13, SLATE)
    return fig


def failure_figure(counts, source):
    causes = sorted(set(counts) - {UNRESOLVED, FULL}, key=lambda s: (-counts[s], s.casefold()))
    categories = [*causes, UNRESOLVED, FULL]
    height = max(648, 325 + 59 * len(categories))
    fig, page = _page(2, "Task outcomes by primary cause",
                      "Gemma 3 4B in verified mode ran all 29 tasks with a cap of 8 agent calls per task.",
                      source, height)
    x0, x1 = 458, 915
    y0, y1 = 216, height - 122
    row_height = (y1 - y0) / len(categories)
    _text(page, 43, 187, "Outcome", 14, bold=True)
    _text(page, 1003, 187, "Tasks", 14, bold=True, align="right")
    _text(page, 1109, 187, "Share", 14, bold=True, align="right")
    for tick in (0, 5, 10, 15, 20, 25, 29):
        x = x0 + tick / 29 * (x1 - x0)
        page.vlines(x, y0, y1, color=GRID, lw=1)
        _text(page, x, 187, tick, 13, SLATE, align="center")
    for i, label in enumerate(categories):
        y = y0 + (i + .5) * row_height
        n = counts[label]
        color = {UNRESOLVED: SLATE, FULL: TEAL}.get(label, RUST)
        text = _text(page, 43, y, label, 14, color, bold=True)
        # Fit even a single long word without truncating the reviewed category.
        renderer = fig.canvas.get_renderer()
        pts = text.get_window_extent(renderer).width * 72 / fig.dpi
        if pts > 393:
            words = label.split()
            split = min(range(1, len(words)), key=lambda j: abs(len(" ".join(words[:j])) - len(label) / 2),
                        default=0)
            if split:
                text.set_text(" ".join(words[:split]) + "\n" + " ".join(words[split:]))
                pts = text.get_window_extent(renderer).width * 72 / fig.dpi
            if pts > 393:
                text.set_fontsize(14 * 393 / pts)
        if n:
            page.add_patch(Rectangle((x0, y - 12), n / 29 * (x1 - x0), 24, fc=color, ec="none", zorder=3))
        _text(page, 1003, y, n, 16, color, bold=True, align="right")
        _text(page, 1109, y, f"{n / 29:.1%}", 14, align="right")
    _text(page, 43, height - 88,
          "Each task counts once. A loss stays unresolved when the evidence does not establish a primary cause.",
          13, SLATE)
    return fig


def render(folder, out):
    points, counts, source = read_report(folder)
    images = {}
    for name, draw, data in (("score-vs-cost.png", score_figure, points),
                             ("failure-breakdown.png", failure_figure, counts)):
        figure = draw(data, source)
        image = BytesIO()
        figure.canvas.print_png(image)
        figure.clear()
        images[name] = image.getvalue()
    # Finish both renders before replacing either report image.
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as stage:
        for name, data in images.items():
            (Path(stage) / name).write_bytes(data)
        for name in images:
            (Path(stage) / name).replace(out / name)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True, help="complete study.py report directory")
    parser.add_argument("--out", type=Path, help="PNG destination, defaults to the study report")
    args = parser.parse_args(argv)
    try:
        render(args.study, args.out or args.study)
    except gate.INVALID:
        print("Could not render. Check the four matching 29-task reports, scaling, reviewed labels, "
              "evidence and output directory.", file=sys.stderr)
        return 2
    print("Rendered score-vs-cost.png and failure-breakdown.png for the local 29-task study.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
