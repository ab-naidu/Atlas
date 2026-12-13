"""Render the original Kaggle cover and the FieldCheck architecture figure."""

from pathlib import Path
import matplotlib

matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.patches import Circle, FancyArrowPatch, FancyBboxPatch, Polygon


HERE = Path(__file__).resolve().parent / "figures"
INK = "#152e38"
TEAL = "#097064"
GOLD = "#bc6827"


def node(ax, x, y, w, h, label, detail, fill="#ffffff", color=INK):
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=.004,rounding_size=.014",
                                edgecolor="#aac4c0", facecolor=fill, linewidth=1.2))
    ax.text(x+.018, y+h-.044, label, weight="bold", fontsize=13, color=color, va="top")
    ax.text(x+.018, y+h-.096, detail, fontsize=10.3, color=INK, va="top", linespacing=1.4)


def arrow(ax, start, end, color=TEAL):
    ax.add_patch(FancyArrowPatch(start, end, arrowstyle="-|>", mutation_scale=16,
                                linewidth=1.8, color=color))


def architecture():
    fig = plt.figure(figsize=(12, 6.45), facecolor="#fbfbf7")
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 1), ylim=(0, 1))
    ax.set_axis_off()
    ax.text(.035, .945, "FieldCheck", fontsize=29, weight="bold", color=INK, va="top")
    ax.text(.035, .845, "How the harness checks a saved engineering deliverable",
            fontsize=14.5, color=TEAL)
    node(ax, .035, .565, .255, .19, "Survey the task",
         "Read the brief and list the\nsource files and available tools.")
    node(ax, .37, .565, .255, .19, "Record requirements",
         "Identify the requested outputs,\nconstraints and source locations.")
    node(ax, .71, .565, .255, .19, "Build the deliverable",
         "Use the task container or MCP\ntools to produce the files.")
    arrow(ax, (.293, .661), (.365, .661))
    arrow(ax, (.629, .661), (.704, .661))
    arrow(ax, (.838, .561), (.838, .424))
    ax.text(.848, .493, "Completion proposed", fontsize=9, color=TEAL, va="center")
    node(ax, .71, .223, .255, .195, "Reopen the output",
         "Inspect the saved files and\nrevisit recorded checks.", fill="#e6f1ec")
    node(ax, .37, .223, .255, .195, "Review when needed",
         "A fresh model call checks the\nbrief against observed evidence.", fill="#e6f1ec")
    node(ax, .035, .223, .255, .195, "Return the result",
         "Send the final message and\nidentify the delivered files.")
    arrow(ax, (.707, .318), (.63, .318))
    arrow(ax, (.367, .318), (.295, .318))
    ax.plot([.495, .495, .75], [.42, .483, .483], color=GOLD, lw=1.6)
    arrow(ax, (.75, .48), (.75, .562), GOLD)
    ax.text(.51, .495, "Repair & recheck", color=GOLD, fontsize=9.5)
    ax.text(.035, .103, "The same model-call budget covers drafting, review and repairs.",
            color=INK, fontsize=12)
    fig.savefig(HERE / "architecture.png", dpi=160, facecolor=fig.get_facecolor())
    plt.close(fig)


def cover():
    fig = plt.figure(figsize=(12, 6.75), facecolor="#123743")
    ax = fig.add_axes([0, 0, 1, 1], xlim=(0, 12), ylim=(0, 6.75))
    ax.set_aspect("equal")
    ax.set_axis_off()
    pale, warm = "#d0e2d8", "#ffc777"
    # Oblique projections of three original schematic sheets.
    for index in range(3):
        rise = index*.64

        def project(u, v):
            return (5.48 + u*4.19 + v*1.84, 1.15 + rise - u*.60 + v*2.1)

        def line(points, color, width=1, style="-"):
            xs, ys = zip(*(project(u, v) for u, v in points))
            ax.plot(xs, ys, color=color, lw=width, ls=style, solid_capstyle="round")

        corners = [project(u, v) for u, v in [(0, 0), (1, 0), (1, 1), (0, 1)]]
        ax.add_patch(Polygon(corners, closed=True, facecolor=["#234b53", "#27555a", "#2b6263"][index],
                             edgecolor="#8ab6ab", lw=1.55))
        for u in (.14, .32, .5, .68, .86):
            line([(u,.09),(u,.91)], "#64918c", .7)
        for v in (.17, .39, .61, .83):
            line([(.05,v),(.95,v)], "#64918c", .7)
        if index == 2:
            for u in (.14, .5, .86):
                line([(u,.17),(u,.39),(u+.045,.39)], pale, 2)
                line([(u,.61),(u,.83)], pale, 2)
            line([(.14,.17),(.5,.17),(.5,.39),(.68,.39),(.68,.7),(.86,.7)], warm, 3.3)
            x, y = project(.68,.39)
            ax.add_patch(Circle((x,y), .115, facecolor="#27555a", edgecolor=warm, lw=2))
            ax.plot([x+.085,x+.76,x+1.48],[y+.11,y+1.15,y+1.15], color=warm, lw=1.6)
            ax.plot([x+1.14,x+1.22,x+1.41],[y+1.34,y+1.25,y+1.48], color=warm, lw=2.8)
    ax.text(.61, 4.79, "Physical-Engineering’s Last Exam", color=pale, fontsize=14)
    ax.text(.55, 3.7, "FieldCheck", color="#f8f2df", fontsize=55, weight="bold")
    ax.text(.64, 2.63, "Verifying engineering\ndeliverables", color="#ecdec5",
            fontsize=23, linespacing=1.17)
    fig.savefig(HERE / "cover.png", dpi=150, facecolor=fig.get_facecolor())
    plt.close(fig)


if __name__ == "__main__":
    HERE.mkdir(exist_ok=True)
    architecture()
    cover()
