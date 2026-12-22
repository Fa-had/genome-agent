"""Bar chart of the E-02 metrics table, sized for a printed report (matplotlib, dev-only)."""

from collections.abc import Mapping
from pathlib import Path

from matplotlib.figure import Figure

COLOURS = ("#257de0", "#f47230", "#00b894")  # colour-blind safe, in this order
INK = "#191919"
BAR = 0.26
SEES_LABELS = {"clinvar_on", "full pipeline job"}  # these scores read the answer labels


def save_chart(
    table: Mapping[str, Mapping[str, float]], n_pos: int, n_all: int, path: str | Path
) -> None:
    """One group of bars per table row, one colour per metric, the value on every bar."""
    fig = Figure(figsize=(10, 5.6), layout="constrained")
    ax = fig.add_subplot()
    for i, (metric, colour) in enumerate(zip(next(iter(table.values())), COLOURS, strict=True)):
        x = [group + (i - 1) * BAR for group in range(len(table))]
        # The white edge leaves a gap between bars, so they stay apart in a black-and-white print.
        bars = ax.bar(
            x, [row[metric] for row in table.values()], BAR,
            label=metric, color=colour, edgecolor="white", linewidth=2,
        )
        ax.bar_label(bars, fmt="%.2f", fontsize=12, color=INK, padding=2)
    names = [f"{name}*" if name in SEES_LABELS else name for name in table]
    ax.set_xticks(range(len(table)), names, fontsize=13)
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Score (0 to 1, higher is better)", fontsize=13)
    ax.tick_params(axis="y", labelsize=12)
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="y", color="#dddddd", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right", "left"]].set_visible(False)
    fig.suptitle(f"Finding {n_pos} pathogenic variants among {n_all:,}", fontsize=16, color=INK)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1), ncols=3, fontsize=13, frameon=False)
    footer = (
        "* Optimistic: this score reads the same ClinVar labels as the answer key.\n"
        f"recall@20 can be at most {min(20, n_pos) / n_pos:.2f}. "
        "Research use only. Not a clinical classification."
    )
    fig.supxlabel(footer, fontsize=12, color=INK)
    fig.savefig(path, dpi=200)
