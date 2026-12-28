"""Render the cover, verified workflow and measured single-task diagnostic."""

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon
from matplotlib.transforms import Affine2D


HERE = Path(__file__).resolve().parent / "figures"
INK = "#102e37"
TEAL = "#066657"
PAPER = "#f6f8f4"
MINT = "#95edd0"
GOLD = "#ffbb70"
REPAIR = "#9e441a"


def canvas(width, height, background):
    fig = plt.figure(figsize=(width / 100, height / 100), facecolor=background)
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, width), ylim=(height, 0))
    ax.set_axis_off()
    return fig, ax


def label(ax, x, y, text, size, color=INK, *, bold=False, align="left"):
    ax.text(x, y, text, fontsize=size, color=color, va="top", ha=align,
            family="DejaVu Sans", weight="bold" if bold else "normal", linespacing=1.32)


def panel(ax, x, y, w, h, fill="white", border="#aac3bc"):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=16",
                                edgecolor=border, facecolor=fill, linewidth=1.25))


def arrow(ax, start, end, color=TEAL):
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=18,
                                 linewidth=2.2, color=color, shrinkB=0))


def architecture():
    """The normal verified path and its two ways to leave work unresolved."""
    fig, ax = canvas(1600, 940, PAPER)
    label(ax, 54, 42, "One agent, six roles", 35, bold=True)
    label(ax, 1542, 59, "ATLAS CALIPER    /    VERIFIED MODE", 15, TEAL, bold=True, align="right")
    label(ax, 57, 116, "One model changes roles. Python routes each turn and checks the saved files.", 20)
    ax.plot([58, 1542], [171, 171], color="#b6c9c2", lw=1)

    panel(ax, 56, 271, 266, 278)
    label(ax, 81, 300, "ROLE  1", 14, TEAL, bold=True)
    label(ax, 81, 343, "Intake", 22, bold=True)
    label(ax, 81, 399, "Read the brief.\nList the outputs,\nconstraints and\nsources to check.", 15)
    arrow(ax, (322, 407), (373, 407))

    panel(ax, 373, 207, 375, 408)
    label(ax, 399, 234, "ROLES  2–5", 14, TEAL, bold=True)
    label(ax, 399, 278, "Choose as needed", 20, bold=True)
    for i, role in enumerate(["Drawing", "Spreadsheet", "Project app", "General engineering"]):
        y = 337 + i * 45
        ax.plot([399, 722], [y - 10, y - 10], color="#d5e4de", lw=1)
        label(ax, 399, y, f"0{i + 2}", 14, TEAL, bold=True)
        label(ax, 447, y, role, 15, bold=True)
    label(ax, 399, 528, "Share sources, units and\nfile paths within this task.", 15)
    arrow(ax, (748, 407), (799, 407))

    panel(ax, 799, 246, 328, 322, "#e1f3eb", "#96c7b5")
    label(ax, 826, 274, "PYTHON ONLY", 14, TEAL, bold=True)
    label(ax, 826, 317, "File checks", 21, bold=True)
    label(ax, 826, 376, "Reopen saved outputs.\nCheck ZIP members,\nsheets and data rows.\nRepeat registered unit\nand quantity checks.", 15)
    arrow(ax, (1127, 407), (1210, 407))
    label(ax, 1168, 366, "Pass", 14, TEAL, align="center")

    panel(ax, 1210, 271, 334, 278)
    label(ax, 1236, 300, "ROLE  6", 14, TEAL, bold=True)
    label(ax, 1236, 343, "Reviewer", 22, bold=True)
    label(ax, 1236, 399, "Start a fresh conversation.\nCompare the brief with\nsaved evidence and\nfile checks.", 15)
    arrow(ax, (1447, 549), (1447, 743))
    label(ax, 1428, 594, "Accept", 14, TEAL, align="right")
    ax.plot([1260, 1260, 559], [549, 686, 686], color=REPAIR, lw=2.2)
    ax.plot([963, 963], [568, 686], color=REPAIR, lw=2.2)
    ax.add_patch(Circle((963, 686), 5, color=REPAIR, zorder=3))
    arrow(ax, (559, 687), (559, 615), REPAIR)
    label(ax, 587, 642, "Repair if calls remain", 15, REPAIR, bold=True)
    label(ax, 985, 642, "Unresolved issue", 14, REPAIR)

    panel(ax, 56, 743, 1071, 148, INK, INK)
    label(ax, 84, 768, "One shared call budget", 17, MINT, bold=True)
    label(ax, 84, 810, "Atlas initially sets aside 2 of 4 calls or 3 of 8 for review and repairs.\nIf time or calls run out, Atlas reports what remains unconfirmed.", 16, PAPER)
    panel(ax, 1210, 743, 334, 148, TEAL, TEAL)
    label(ax, 1236, 769, "Return the result", 17, PAPER, bold=True)
    label(ax, 1236, 811, "List saved files and\nremaining limitations.", 15, PAPER)
    fig.savefig(HERE / "architecture.png", dpi=120)
    plt.close(fig)


def memo_diagnostic():
    """Plot aggregate call counts, never a reconstruction of their order."""
    record = json.loads((HERE.parent / "evidence/729e278-memo.json").read_text(encoding="utf-8"))
    counts, memo = record["counts"], record["memo"]
    roles = {"intake": "Intake", "drawing": "Drawing", "spreadsheet": "Spreadsheet"}
    if (record["stop"] != "budget" or record["judge"] != "atlas-ple-gemma"
            or record["model"] != "openai-compatible/" + record["judge"]
            or record["role_calls"] != {"intake": 1, "drawing": 2, "spreadsheet": 5}
            or sum(record["role_calls"].values()) != counts["calls"] or counts["calls"] != record["cap"]
            or counts["verifier_passes"] != 0 or counts["changed_file_rechecks"] != 0
            or counts["preflights"] != counts["repairs"] or counts["preflights"] != 2
            or memo["zip_container"] or not memo["printable_utf8"] or not memo["matches_both_verifier_copies"]):
        raise ValueError("Review the memo evidence before plotting this diagnostic.")
    fig, ax = canvas(1600, 730, PAPER)
    label(ax, 55, 43, "The memo used all eight calls", 33, bold=True)
    label(ax, 1544, 58, "SINGLE TASK   /   LOCAL DIAGNOSTIC", 14, TEAL, bold=True, align="right")
    label(ax, 58, 112, "Gemma 3 4B wrote the memo and graded it in a separate step.", 19)
    ax.plot([58, 1542], [167, 167], color="#b6c9c2", lw=1)

    label(ax, 58, 208, "Model calls by role", 20, bold=True)
    for i, (role, caption) in enumerate(roles.items()):
        y, n = 279 + i * 76, record["role_calls"][role]
        label(ax, 58, y + 5, caption, 17)
        for j in range(n):
            ax.barh(y + 20, 80, left=303 + j * 89, height=40, color=TEAL, edgecolor="none")
        label(ax, 312 + n * 89, y + 4, str(n), 18, bold=True)
    label(ax, 58, 518, "No call reached the Reviewer role.", 17, TEAL, bold=True)
    label(ax, 58, 575, "Each block represents one call. The separate\nrubric judge is outside the agent’s budget.", 16)
    ax.plot([831, 831], [207, 646], color="#b6c9c2", lw=1)

    label(ax, 884, 208, "What reached the evaluator", 20, bold=True)
    label(ax, 884, 275, f"{memo['bytes']:,} bytes of plain text", 21, REPAIR, bold=True)
    label(ax, 884, 328, "The file ended in .docx but lacked the ZIP\npackage required for a Word document.", 16)
    label(ax, 884, 424, "Both checks requested a repair.", 18, bold=True)
    label(ax, 884, 471, "Neither verified a changed file.", 16)
    panel(ax, 884, 541, 660, 105, INK, INK)
    label(ax, 913, 573, "Local rubric score", 19, PAPER, bold=True)
    label(ax, 1513, 565, f"{record['score']:.3f} / 1", 25, MINT, bold=True, align="right")
    fig.savefig(HERE / "memo-diagnostic.png", dpi=120)
    plt.close(fig)


def cover():
    fig, ax = canvas(1600, 800, INK)
    # A dimensioned sketch of a vernier caliper measuring a ring.
    for x in range(735, 1600, 45):
        ax.plot([x, x], [0, 800], color="#21424b", lw=.6, zorder=0)
    for y in range(0, 800, 45):
        ax.plot([735, 1600], [y, y], color="#21424b", lw=.6, zorder=0)
    drawing = Affine2D().rotate_deg_around(1080, 410, -20) + ax.transData

    def part(vertices, fill, stroke=MINT):
        ax.add_patch(Polygon(vertices, facecolor=fill, edgecolor=stroke, linewidth=2,
                             transform=drawing, closed=True))

    def line(x1, y1, x2, y2, stroke=MINT, width=1, style="-"):
        ax.plot([x1, x2], [y1, y2], color=stroke, linewidth=width, linestyle=style,
                transform=drawing, zorder=1.5)

    # Fixed beam, graduated scale, then the two opposing jaws.
    part([(847, 270), (1553, 270), (1553, 357), (847, 357)], "#24535a")
    for step in range(80):
        x = 907 + 8 * step
        tick = 31 if step % 5 == 0 else 15
        line(x, 270, x, 270 + tick)
    line(906, 323, 1150, 323)
    line(1364, 323, 1538, 323)
    part([(825, 183), (846, 183), (905, 239), (905, 326), (919, 326),
          (919, 609), (898, 609), (852, 518), (825, 358)], "#286263")
    part([(1199, 239), (1258, 183), (1279, 183), (1279, 358), (1252, 518),
          (1206, 609), (1185, 609), (1185, 326), (1199, 326)], "#286263")
    part([(1150, 246), (1364, 246), (1364, 378), (1150, 378)], "#346f6f")
    part([(1167, 265), (1347, 265), (1347, 322), (1167, 322)], INK)
    for step in range(21):
        x = 1177 + 8 * step
        line(x, 322, x, 287 if step % 5 == 0 else 305, GOLD, 1.3)
    for x in (1177, 1337):
        ax.add_patch(Circle((x, 350), 8, transform=drawing, edgecolor=MINT, facecolor=INK))
        line(x - 5, 350, x + 5, 350)

    for radius, face, edge in [(133, "#854d33", GOLD), (113, "#854d33", "#ef9a58"), (76, INK, GOLD)]:
        ax.add_patch(Circle((1052, 505), radius, transform=drawing,
                            facecolor=face, edgecolor=edge, linewidth=2.2))
    line(1052, 349, 1052, 655, PAPER, .9, (0, (10, 5, 2, 5)))
    line(892, 505, 1212, 505, PAPER, .9, (0, (10, 5, 2, 5)))
    for x in (919, 1185):
        line(x, 620, x, 710, GOLD)
    ax.add_patch(FancyArrowPatch((919, 684), (1185, 684), transform=drawing,
                                 arrowstyle="<|-|>", mutation_scale=18, color=GOLD, lw=1.7))

    label(ax, 80, 154, "Physical-Engineering’s Last Exam", 21, MINT)
    label(ax, 74, 224, "Atlas", 98, PAPER, bold=True)
    label(ax, 74, 371, "Caliper", 98, GOLD, bold=True)
    label(ax, 83, 570, "An AI agent that checks\nits engineering deliverables", 25, PAPER)
    fig.savefig(HERE / "cover.png", dpi=120)
    plt.close(fig)


if __name__ == "__main__":
    HERE.mkdir(exist_ok=True)
    architecture()
    memo_diagnostic()
    cover()
