"""Draw the Atlas Caliper competition cover and verified-mode architecture."""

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
    fig, ax = canvas(1600, 900, PAPER)
    label(ax, 56, 43, "Atlas Caliper", 36, bold=True)
    label(ax, 58, 114, "The worker and reviewer share a model. Python checks saved work before review.", 19)
    label(ax, 1540, 60, "VERIFIED MODE", 14, TEAL, bold=True, align="right")
    ax.plot([58, 1542], [175, 175], color="#b6c9c2", lw=1)

    panel(ax, 58, 298, 270, 242)
    label(ax, 82, 327, "Intake", 21, bold=True)
    label(ax, 82, 381, "Read the brief.\nRecord filenames,\nrequired sheets,\nunits and criteria.", 15)
    arrow(ax, (328, 418), (385, 418))

    panel(ax, 385, 218, 352, 400)
    label(ax, 410, 244, "Route each turn", 20, bold=True)
    label(ax, 410, 285, "Choose a role from the files\nand available project apps.", 14)
    for index, role in enumerate(["Spreadsheets and units", "Drawings and IFC models",
                                  "Project apps via MCP", "General calculations"]):
        y = 367 + index * 46
        ax.plot([411, 711], [y - 11, y - 11], color="#cdded7", lw=1)
        label(ax, 411, y, role, 14, TEAL, bold=True)
    label(ax, 411, 560, "Save work in the task space.", 14)
    arrow(ax, (737, 418), (794, 418))

    panel(ax, 794, 266, 328, 305, "#e1f3eb", "#96c7b5")
    label(ax, 820, 296, "File checks", 21, bold=True)
    label(ax, 820, 350, "Reopen saved outputs.\nCheck ZIP members,\nsheets and data rows.\nRepeat registered unit\nand quantity checks.", 15)
    label(ax, 820, 519, "Python only", 14, TEAL, bold=True)
    arrow(ax, (1122, 418), (1211, 418))
    label(ax, 1167, 377, "Pass", 14, TEAL, align="center")

    panel(ax, 1211, 298, 331, 242)
    label(ax, 1237, 327, "Fresh review", 21, bold=True)
    label(ax, 1237, 381, "Compare the brief with\nobservations from files\nand apps. Request extra\nread-only checks as needed.", 14)
    arrow(ax, (1430, 540), (1430, 747))
    label(ax, 1410, 595, "Accept", 14, TEAL, align="right")

    # Both automated failures and reviewer objections return to the same worker.
    ax.plot([1260, 1260, 561], [540, 693, 693], color=REPAIR, lw=2.2)
    ax.plot([948, 948], [571, 693], color=REPAIR, lw=2.2)
    ax.add_patch(Circle((948, 693), 5, color=REPAIR, zorder=3))
    arrow(ax, (561, 695), (561, 618), REPAIR)
    label(ax, 604, 650, "Repair and check again", 15, REPAIR, bold=True)
    label(ax, 968, 650, "Missing or incorrect evidence", 13, REPAIR)

    panel(ax, 58, 747, 1064, 106, INK, INK)
    label(ax, 84, 768, "One shared call budget", 17, MINT, bold=True)
    label(ax, 84, 810, "With a cap of 6 or more calls, reserve 3 for review, repair and recheck.", 16, PAPER)
    panel(ax, 1211, 747, 331, 106, TEAL, TEAL)
    label(ax, 1237, 768, "Return the result", 17, PAPER, bold=True)
    label(ax, 1237, 810, "List files and limitations.", 14, PAPER)
    fig.savefig(HERE / "architecture.png", dpi=120)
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
    cover()
