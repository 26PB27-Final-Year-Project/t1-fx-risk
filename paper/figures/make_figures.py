"""Generate the figures and audit values for the T+1 FX settlement paper.

All experiment figures are computed directly from the immutable study exports
under ``artifacts/paper-study/research_exports`` (override with the
``T1FX_RESEARCH_EXPORTS`` environment variable). Nothing in the experimental
figures is transcribed by hand; the only checked-in measurements are the systems
latencies in ``measured_systems.json``, whose provenance is recorded there.

Usage:
    uv run --no-project --with matplotlib --with numpy python make_figures.py

Outputs PDF + PNG into this directory, plus ``source_values.json`` for audit.
"""

from __future__ import annotations

import json
import os
import statistics
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Rectangle

# --------------------------------------------------------------------------- #
# Paths and shared configuration
# --------------------------------------------------------------------------- #
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
EXPORTS = Path(
    os.environ.get(
        "T1FX_RESEARCH_EXPORTS",
        REPO / "artifacts" / "paper-study" / "research_exports",
    )
)

RUN_MAIN = "run-8634cca0a13bdc54c2df"       # primary budget study
RUN_TIMING = "run-6da0b94c7b331e4fb929"     # timing-bias x cost-multiplier grid
RUN_LIQUIDITY = "run-5da33d449884c5ddb7e9"  # liquidity OOD cohort
RUN_OPERATIONAL = "run-d132b6805323b0670cf7"  # operational OOD cohort

BUDGET_ORDER = ["0.00", "30000.00", "100000.00", "250000.00"]
BUDGET_LABELS = ["0", "30k", "100k", "250k"]
POLICIES = ["fixed-0", "fixed-0.5", "fixed-1", "deterministic-lp-v1", "scenario-lp-v1"]

# Publication palette: restrained navy/teal anchor with warm accents.
C_INK = "#0F172A"
C_SLATE = "#475569"
C_MUTED = "#94A3B8"
C_GRID = "#E2E8F0"
C_LIGHT = "#CBD5E1"
C_NAVY = "#1E3A8A"
C_TEAL = "#0F766E"
C_AMBER = "#B45309"
C_ROSE = "#A63D40"
C_PALE = "#F8FAFC"

POLICY_STYLE = {
    "fixed-0": dict(color="#6B7280", marker="s", ls=(0, (4, 2)), ms=4.8,
                    lw=1.15, mfc="#6B7280", mec="white", mew=1.0),
    "fixed-0.5": dict(color=C_NAVY, marker="^", ls="-", ms=5.2,
                      lw=1.5, mfc=C_NAVY, mec="white", mew=1.0),
    "fixed-1": dict(color=C_AMBER, marker="D", ls=(0, (1.2, 1.35)), ms=4.8,
                    lw=1.2, mfc="white", mec=C_AMBER, mew=1.0),
    "deterministic-lp-v1": dict(color=C_MUTED, marker="s", ls="-", ms=4.6,
                                lw=1.2, mfc=C_MUTED, mec="white", mew=1.0),
    "scenario-lp-v1": dict(color=C_TEAL, marker="o", ls="-", ms=5.6,
                           lw=2.0, mfc=C_TEAL, mec="white", mew=1.0),
}
POLICY_LABEL = {
    "fixed-0": "fixed-0",
    "fixed-0.5": "fixed-0.5",
    "fixed-1": "fixed-1",
    "deterministic-lp-v1": "Deterministic LP",
    "scenario-lp-v1": "Scenario LP",
}

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "mathtext.fontset": "dejavusans",
        "font.size": 8.4,
        "axes.titlesize": 9.2,
        "axes.titleweight": "bold",
        "axes.labelsize": 8.2,
        "axes.labelweight": "medium",
        "xtick.labelsize": 7.8,
        "ytick.labelsize": 7.8,
        "legend.fontsize": 7.6,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.edgecolor": "#64748B",
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "axes.grid.axis": "y",
        "grid.color": C_GRID,
        "grid.alpha": 1.0,
        "grid.linestyle": "-",
        "grid.linewidth": 0.6,
        "axes.axisbelow": True,
        "xtick.color": C_SLATE,
        "ytick.color": C_SLATE,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,
        "legend.frameon": False,
        "legend.handlelength": 1.8,
        "figure.dpi": 300,
        "savefig.dpi": 300,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    }
)


def load(run: str) -> dict:
    path = EXPORTS / run / "study.json"
    if not path.exists():
        raise SystemExit(
            f"Missing study export: {path}\n"
            "Run the paper-study workflow first, or set T1FX_RESEARCH_EXPORTS."
        )
    return json.loads(path.read_text())


def save(fig: plt.Figure, stem: str) -> None:
    fig.savefig(HERE / f"{stem}.pdf")
    fig.savefig(HERE / f"{stem}.png", dpi=300)
    plt.close(fig)


def mean(values) -> float:
    return float(statistics.fmean(values))


def round_all(obj):
    """Recursively round floats for the audit dump."""
    if isinstance(obj, float):
        return round(obj, 6)
    if isinstance(obj, dict):
        return {k: round_all(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [round_all(v) for v in obj]
    return obj


def panel_title(ax, text: str) -> None:
    ax.set_title(text, loc="left", pad=6, color=C_INK, fontsize=9.2,
                 fontweight="bold")


# --------------------------------------------------------------------------- #
# Figure 1: system architecture
# --------------------------------------------------------------------------- #
def draw_box(ax, x, y, w, h, title, sub, accent):
    box = FancyBboxPatch(
        (x, y), w, h,
        boxstyle="round,pad=0.22,rounding_size=0.75",
        linewidth=0.85, edgecolor="#CBD5E1", facecolor="white", zorder=3,
    )
    ax.add_patch(box)
    # Thin accent rule gives each card a quiet visual anchor.
    ax.plot([x + 1.2, x + w - 1.2], [y + h - 0.55, y + h - 0.55],
            color=accent, lw=1.8, solid_capstyle="round", zorder=4)
    ax.text(x + w / 2, y + h * 0.63, title, ha="center", va="center",
            fontsize=8.4, fontweight="bold", color=C_INK, zorder=4)
    ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center",
            fontsize=6.9, color="#334155", linespacing=1.35, zorder=4)


def flow_arrow(ax, start, end, color="#94A3B8", dashed=False, lw=1.0):
    ax.add_patch(
        FancyArrowPatch(
            start, end, arrowstyle="-|>", mutation_scale=8.0,
            linewidth=lw, color=color, shrinkA=0.5, shrinkB=0.5,
            linestyle=(0, (4, 2.5)) if dashed else "solid", zorder=2,
        )
    )


def make_fig1_architecture() -> None:
    fig, ax = plt.subplots(figsize=(7.16, 3.25))
    fig.subplots_adjust(left=0.005, right=0.995, top=0.985, bottom=0.015)
    ax.set_xlim(0, 100)
    ax.set_ylim(0, 60)
    ax.axis("off")

    bw, bh = 20.8, 11.6
    xs = [2.0, 26.0, 50.0, 74.0]
    y_off, y_on = 40.2, 9.2

    # Lane backgrounds with a slim accent rule on the left edge.
    for y0, y1, fill, accent in (
        (35.0, 57.8, "#F4F7FB", C_NAVY),
        (3.8, 28.4, "#F0F9F7", C_TEAL),
    ):
        ax.add_patch(
            FancyBboxPatch(
                (1.0, y0), 97.2, y1 - y0,
                boxstyle="round,pad=0.2,rounding_size=1.0",
                linewidth=0.0, facecolor=fill, zorder=0,
            )
        )
        ax.plot([1.45, 1.45], [y0 + 1.4, y1 - 1.4], color=accent,
                lw=2.2, solid_capstyle="round", zorder=1)

    ax.text(2.2, 55.0, "OFFLINE  /  BUILD AND FREEZE", ha="left",
            va="center", fontsize=7.4, fontweight="bold", color=C_NAVY)
    ax.text(2.2, 25.7, "ONLINE  /  ALLOCATE AND REPLAY", ha="left",
            va="center", fontsize=7.4, fontweight="bold", color=C_TEAL)

    top = [
        ("Synthetic market", "trades · FX legs · calendars\nstress injection"),
        ("Chronological release", "train · tune · calibrate · test\nmaturity embargo"),
        ("Frozen predictors", "settlement risk (rules/LR/XGB)\nFX route timing"),
        ("Immutable bundles", "SHA-256 · config · metrics\nartifact checksums"),
    ]
    bottom = [
        ("Scenario sampling", "receipt-arrival draws\nshared-shock strata"),
        ("Reserve allocation", "fixed fractions\ndeterministic / scenario LP"),
        ("Event replay", "conserved cash ledgers\nbridge · late · route cost"),
        ("Paired study", "episode bootstrap CIs\nsign-flip tests · exports"),
    ]

    for x, (title, sub) in zip(xs, top):
        draw_box(ax, x, y_off, bw, bh, title, sub, C_NAVY)
    for x, (title, sub) in zip(xs, bottom):
        draw_box(ax, x, y_on, bw, bh, title, sub, C_TEAL)

    for i in range(3):
        flow_arrow(ax, (xs[i] + bw + 0.25, y_off + bh / 2),
                   (xs[i + 1] - 0.25, y_off + bh / 2))
        flow_arrow(ax, (xs[i] + bw + 0.25, y_on + bh / 2),
                   (xs[i + 1] - 0.25, y_on + bh / 2))

    # Held-out episodes flow from the generator to scenario sampling.
    flow_arrow(ax, (xs[0] + bw / 2, y_off - 0.1),
               (xs[0] + bw / 2, y_on + bh + 0.1), color="#64748B", dashed=True)
    ax.text(xs[0] + bw / 2 + 1.3, 31.6, "held-out\nepisodes", ha="left",
            va="center", fontsize=6.6, color=C_SLATE, linespacing=1.25)

    # Frozen bundles feed the allocator through an elbow in the lane gap.
    x_start = xs[3] + bw / 2
    x_end = xs[1] + bw / 2
    y_mid = 31.6
    connector = dict(color="#64748B", lw=1.0, ls=(0, (4, 2.5)), zorder=2)
    ax.plot([x_start, x_start], [y_off - 0.1, y_mid], **connector)
    ax.plot([x_start, x_end], [y_mid, y_mid], **connector)
    ax.annotate(
        "", xy=(x_end, y_on + bh + 0.1), xytext=(x_end, y_mid),
        arrowprops=dict(arrowstyle="-|>", color="#64748B", lw=1.0,
                        linestyle=(0, (4, 2.5)), mutation_scale=8.0),
        zorder=2,
    )
    ax.text((x_start + x_end) / 2, y_mid + 0.8, "frozen models · checksums",
            ha="center", va="bottom", fontsize=6.6, color=C_SLATE,
            bbox=dict(facecolor="white", edgecolor="none", pad=1.0))

    # Study feedback returns to the synthetic market around the outside.
    loop_y = 1.7
    loop = dict(color=C_AMBER, lw=1.0, ls=(0, (4, 2.5)), zorder=1)
    ax.plot([x_start, x_start], [y_on - 0.1, loop_y], **loop)
    ax.plot([x_start, 0.75], [loop_y, loop_y], **loop)
    ax.plot([0.75, 0.75], [loop_y, y_off + bh / 2], **loop)
    flow_arrow(ax, (0.75, y_off + bh / 2), (xs[0] - 0.25, y_off + bh / 2),
               color=C_AMBER, dashed=True, lw=1.0)
    ax.text(46.0, 0.75, "study feedback  /  new seeds and stress families",
            ha="center", va="center", fontsize=6.7, color=C_AMBER,
            bbox=dict(facecolor="white", edgecolor="none", pad=1.2))

    save(fig, "fig1_architecture")


# --------------------------------------------------------------------------- #
# Figure 2: budget frontier
# --------------------------------------------------------------------------- #
def study_means(study: dict) -> dict:
    """Mean replay outcomes per (budget, policy) computed from comparisons."""
    out = {}
    for b in BUDGET_ORDER:
        for p in POLICIES:
            rows = [r for r in study["comparisons"]
                    if r["budget_limit"] == b and r["policy_id"] == p]
            if not rows:
                continue
            out[(b, p)] = {
                "cost": mean(float(r["total_cost"]) for r in rows),
                "failed": mean(r["failed_count"] for r in rows),
                "used": mean(float(r["budget_used"]) for r in rows),
                "bridge": mean(float(r["bridge_cost"]) for r in rows),
                "late": mean(float(r["late_cost"]) for r in rows),
                "n": len(rows),
            }
    return out


def uncertainty_by_policy(study: dict) -> dict:
    """Cost-saved-vs-fixed-0 intervals keyed by (budget, policy)."""
    out = {}
    for u in study["uncertainty"]:
        cs = u["cost_saved"]
        out[(u["budget_limit"], u["policy_id"])] = {
            "mean": cs["mean"], "lo": cs["lower_95"], "hi": cs["upper_95"],
        }
    return out


def policy_handles(policies: list[str]) -> list[Line2D]:
    handles = []
    for p in policies:
        st = POLICY_STYLE[p]
        handles.append(
            Line2D([0], [0], color=st["color"], marker=st["marker"],
                   linestyle=st["ls"], linewidth=st["lw"], markersize=st["ms"],
                   markerfacecolor=st["mfc"], markeredgecolor=st["mec"],
                   markeredgewidth=st["mew"], label=POLICY_LABEL[p])
        )
    return handles


def make_fig2_budget_frontier() -> None:
    study = load(RUN_MAIN)
    means = study_means(study)
    unc = uncertainty_by_policy(study)

    fig, axes = plt.subplots(1, 3, figsize=(7.16, 2.95))
    fig.subplots_adjust(left=0.072, right=0.988, top=0.775, bottom=0.22,
                        wspace=0.40)
    ax1, ax2, ax3 = axes

    # (a) Mean replay cost across all four budgets.
    x = np.arange(len(BUDGET_ORDER))
    for p in ["fixed-0", "fixed-0.5", "fixed-1", "scenario-lp-v1"]:
        ax1.plot(x, [means[(b, p)]["cost"] for b in BUDGET_ORDER],
                 label=POLICY_LABEL[p], **POLICY_STYLE[p])
    ax1.set_xticks(x)
    ax1.set_xticklabels(BUDGET_LABELS)
    ax1.set_xlabel("Reserve budget (USD)")
    ax1.set_ylabel("Mean replay cost (USD)")
    ax1.set_ylim(0, 208)
    ax1.set_yticks([0, 50, 100, 150, 200])
    ax1.set_xlim(-0.25, 3.25)
    panel_title(ax1, "(a) Replay cost")

    # (b) Deadlines avoided relative to fixed-0 at non-zero budgets.
    xb = np.arange(3)
    budget_nonzero = BUDGET_ORDER[1:]
    width = 0.34
    for i, p in enumerate(["fixed-0.5", "scenario-lp-v1"]):
        vals = [means[(b, "fixed-0")]["failed"] - means[(b, p)]["failed"]
                for b in budget_nonzero]
        style = POLICY_STYLE[p]
        bars = ax2.bar(
            xb + (i - 0.5) * width, vals, width=width * 0.90,
            color=style["color"], edgecolor="white", linewidth=0.8, zorder=3,
        )
        for xi, v in zip(xb + (i - 0.5) * width, vals):
            ax2.text(xi, v + 0.07, f"{v:.1f}", ha="center", va="bottom",
                     fontsize=6.8, color=style["color"], fontweight="bold")
    ax2.set_xticks(xb)
    ax2.set_xticklabels(BUDGET_LABELS[1:])
    ax2.set_xlabel("Reserve budget (USD)")
    ax2.set_ylabel("Deadlines avoided vs fixed-0")
    ax2.set_ylim(0, 3.45)
    ax2.set_yticks([0, 1, 2, 3])
    ax2.set_xlim(-0.55, 2.55)
    panel_title(ax2, "(b) Deadlines avoided")

    # (c) Paired cost saved with 95% bootstrap intervals.
    offsets = {"fixed-0.5": -0.10, "fixed-1": 0.0, "scenario-lp-v1": 0.10}
    for p in ["fixed-0.5", "fixed-1", "scenario-lp-v1"]:
        vals = [unc[(b, p)] for b in budget_nonzero]
        y = np.array([v["mean"] for v in vals])
        lo = np.array([v["lo"] for v in vals])
        hi = np.array([v["hi"] for v in vals])
        style = POLICY_STYLE[p]
        ax3.errorbar(
            xb + offsets[p], y, yerr=[y - lo, hi - y], fmt=style["marker"],
            ls="none", color=style["color"], mfc=style["mfc"],
            mec=style["mec"], mew=style["mew"], ms=style["ms"] - 0.2,
            lw=style["lw"], capsize=2.4, elinewidth=0.9, zorder=3,
        )
    ax3.axhline(0, color="#64748B", lw=0.8, ls=(0, (4, 2)), zorder=1)
    ax3.set_xticks(xb)
    ax3.set_xticklabels(BUDGET_LABELS[1:])
    ax3.set_xlabel("Reserve budget (USD)")
    ax3.set_ylabel("Cost saved vs fixed-0 (USD)")
    ax3.set_ylim(0, 105)
    ax3.set_yticks([0, 25, 50, 75, 100])
    ax3.set_xlim(-0.45, 2.45)
    panel_title(ax3, "(c) Paired cost saved (95% CI)")

    legend_policies = ["fixed-0", "fixed-0.5", "fixed-1", "scenario-lp-v1"]
    fig.legend(
        handles=policy_handles(legend_policies),
        labels=[POLICY_LABEL[p] for p in legend_policies],
        loc="upper center", bbox_to_anchor=(0.5, 1.015), ncol=4,
        fontsize=7.6, handlelength=2.0, columnspacing=1.6,
        handletextpad=0.6,
    )

    save(fig, "fig2_budget_frontier")


# --------------------------------------------------------------------------- #
# Figure 3: out-of-distribution stress and timing sensitivity
# --------------------------------------------------------------------------- #
def ood_points(study: dict) -> dict:
    return {u["policy_id"]: u for u in study["uncertainty"]}


def make_fig3_stress_timing() -> None:
    liq = load(RUN_LIQUIDITY)
    ops = load(RUN_OPERATIONAL)
    timing = load(RUN_TIMING)

    fig, (ax1, ax2) = plt.subplots(
        1, 2, figsize=(7.16, 2.85),
        gridspec_kw={"width_ratios": [1.12, 1.0], "wspace": 0.34},
    )
    fig.subplots_adjust(left=0.082, right=0.985, top=0.85, bottom=0.20)

    # (a) Forest plot of the two frozen-model cohorts.
    order = ["scenario-lp-v1", "fixed-0.5", "deterministic-lp-v1"]
    groups = [
        ("Liquidity cohort", "USD 15k cap · funding stress", liq, 6.4, 7.80, 7.42),
        ("Operational cohort", "USD 15k cap · late/SSI/FX stress", ops, 2.1, 3.32, 2.95),
    ]
    ax1.axhspan(-0.50, 3.75, color=C_PALE, zorder=0)
    y_ticks, y_labels = [], []
    for _, _, study, top_y, header_y, sub_y in groups:
        pts = ood_points(study)
        for j, p in enumerate(order):
            u = pts[p]
            cs = u["cost_saved"]
            y = top_y - j
            style = POLICY_STYLE[p]
            ax1.errorbar(
                cs["mean"], y,
                xerr=[[cs["mean"] - cs["lower_95"]],
                      [cs["upper_95"] - cs["mean"]]],
                fmt=style["marker"], color=style["color"], mfc=style["mfc"],
                mec=style["mec"], mew=style["mew"], ms=5.0, lw=1.3,
                capsize=2.5, elinewidth=1.0, zorder=3,
            )
            y_ticks.append(y)
            y_labels.append(POLICY_LABEL[p])

    for title, subtitle, _, _, header_y, sub_y in groups:
        ax1.text(0.5, header_y, title, ha="left", va="bottom",
                 fontsize=7.6, fontweight="bold", color=C_INK)
        ax1.text(0.5, sub_y, subtitle, ha="left", va="bottom",
                 fontsize=6.5, color=C_SLATE)

    ax1.axvline(0, color=C_ROSE, lw=1.0, ls=(0, (4, 2)), zorder=1)
    ax1.axhline(3.75, color=C_LIGHT, lw=0.8, zorder=1)
    ax1.set_yticks(y_ticks)
    ax1.set_yticklabels(y_labels, fontsize=7.4)
    ax1.tick_params(axis="y", length=0)
    ax1.set_ylim(-0.50, 8.20)
    ax1.set_xlim(-2, 42)
    ax1.set_xticks([0, 10, 20, 30, 40])
    ax1.set_xlabel("Paired cost saved vs fixed-0 (USD, 95% CI)")
    ax1.grid(axis="x", color=C_GRID, lw=0.6)
    ax1.grid(axis="y", visible=False)
    panel_title(ax1, "(a) Mechanism-shift cohorts")

    # (b) Savings against the replay-cost multiplier. The band encodes the
    # forecast-bias range for scenario-LP, replacing three near-identical lines.
    biases = [-120, 0, 120]
    mults = [0.5, 1.0, 2.0]
    grouped = {}
    for r in timing["comparisons"]:
        grouped.setdefault(
            (int(r["timing_bias_minutes"]), float(r["cost_multiplier"]),
             r["policy_id"]), []
        ).append(float(r["cost_saved_vs_no_reserve"]))

    fixed = [mean(grouped[(0, m, "fixed-0.5")]) for m in mults]
    scen = {b: [mean(grouped[(b, m, "scenario-lp-v1")]) for m in mults]
            for b in biases}
    scen_mean = [mean(scen[b][i] for b in biases) for i in range(len(mults))]
    lo = [min(scen[b][i] for b in biases) for i in range(len(mults))]
    hi = [max(scen[b][i] for b in biases) for i in range(len(mults))]

    ax2.fill_between(mults, lo, hi, color=C_TEAL, alpha=0.16, lw=0, zorder=1)
    ax2.plot(mults, fixed, color="#6B7280", marker="^", ls=(0, (4, 2)),
             lw=1.35, ms=5.0, mfc="#6B7280", mec="white", mew=1.0, zorder=3)
    ax2.plot(mults, scen_mean, color=C_TEAL, marker="o", ls="-",
             lw=2.0, ms=5.4, mfc=C_TEAL, mec="white", mew=1.0, zorder=4)

    ax2.text(2.04, scen_mean[-1] + 2.8, "Scenario LP", ha="left", va="bottom",
             fontsize=7.2, fontweight="bold", color=C_TEAL)
    ax2.text(2.04, fixed[-1] + 2.8, "fixed-0.5", ha="left", va="bottom",
             fontsize=7.2, color="#6B7280")
    ax2.text(0.42, 84.0, "shaded: bias −120 to +120 min", ha="left",
             va="center", fontsize=6.6, color=C_TEAL)

    ax2.set_xticks(mults)
    ax2.set_xticklabels(["0.5×", "1×", "2×"])
    ax2.set_xlim(0.35, 2.55)
    ax2.set_ylim(0, 90)
    ax2.set_yticks([0, 20, 40, 60, 80])
    ax2.set_xlabel("Replay-cost multiplier")
    ax2.set_ylabel("Cost saved vs fixed-0 (USD)")
    panel_title(ax2, "(b) Cost multiplier and forecast bias")

    save(fig, "fig3_stress_timing")


# --------------------------------------------------------------------------- #
# Figure 4: predictive models, calibration, and systems scaling
# --------------------------------------------------------------------------- #
def risk_model_means(study: dict) -> dict:
    out = {}
    for model in ("xgboost", "logistic", "rules"):
        aucs, prs, briers = [], [], []
        for m in study["model_evaluation"].values():
            rm = m["risk_metrics"][model]
            aucs.append(rm["roc_auc"])
            prs.append(rm["pr_auc_average_precision"])
            if "brier" in rm:
                briers.append(rm["brier"])
        out[model] = {
            "roc": mean(aucs), "pr": mean(prs),
            "brier": mean(briers) if briers else None,
        }
    return out


def ablation_means(study: dict) -> dict:
    out = {}
    groups = next(iter(study["model_evaluation"].values()))["ablations"]["groups"]
    for g in groups:
        aucs, prs, briers = [], [], []
        for m in study["model_evaluation"].values():
            tm = m["ablations"]["groups"][g]["test_metrics"]
            aucs.append(tm["roc_auc"])
            prs.append(tm["pr_auc_average_precision"])
            briers.append(tm["brier"])
        out[g] = {"roc": mean(aucs), "pr": mean(prs), "brier": mean(briers)}
    return out


def calibration_bins(study: dict) -> list[dict]:
    """Pool reliability bins across seeds into deciles with counts."""
    acc: dict[int, dict] = {}
    for m in study["model_evaluation"].values():
        for b in m["ablations"]["groups"]["all_features"]["test_metrics"]["reliability_bins"]:
            k = int(round(b["lower"] * 10))
            rec = acc.setdefault(k, {"lower": b["lower"], "count": 0,
                                     "pred": 0.0, "obs": 0.0, "obs_n": 0})
            n = b["count"]
            rec["count"] += n
            if b["mean_probability"] is not None:
                rec["pred"] += n * b["mean_probability"]
            if b["failure_rate"] is not None:
                rec["obs"] += n * b["failure_rate"]
                rec["obs_n"] += n
    out = []
    for k in sorted(acc):
        r = acc[k]
        n = r["count"]
        if n == 0:
            continue
        out.append({
            "lower": r["lower"], "upper": r["lower"] + 0.1, "count": n,
            "pred": r["pred"] / n if n else None,
            "obs": r["obs"] / r["obs_n"] if r["obs_n"] else None,
        })
    return out


def make_fig4_models_systems() -> None:
    study = load(RUN_MAIN)
    risk = risk_model_means(study)
    abl = ablation_means(study)
    calib = calibration_bins(study)
    systems = json.loads((HERE / "measured_systems.json").read_text())

    fig = plt.figure(figsize=(7.16, 3.0))
    gs = fig.add_gridspec(
        1, 3, width_ratios=[1.28, 1.0, 1.1], wspace=0.56,
        left=0.078, right=0.988, top=0.86, bottom=0.19,
    )

    # (a) Horizontal dumbbell plot: ROC-AUC and PR-AUC on one score axis.
    ax1 = fig.add_subplot(gs[0, 0])
    rows = [
        ("XGBoost", risk["xgboost"]["roc"], risk["xgboost"]["pr"]),
        ("Logistic", risk["logistic"]["roc"], risk["logistic"]["pr"]),
        ("Rule score", risk["rules"]["roc"], risk["rules"]["pr"]),
        ("XGB − cash", abl["without_cash"]["roc"], abl["without_cash"]["pr"]),
        ("XGB − CP", abl["without_counterparty_history"]["roc"],
         abl["without_counterparty_history"]["pr"]),
        ("XGB − life", abl["without_lifecycle"]["roc"], abl["without_lifecycle"]["pr"]),
    ]
    y = np.arange(len(rows))[::-1]
    ax1.axhline(2.5, color=C_GRID, lw=0.8, zorder=0)
    for yi, (label, roc, pr) in zip(y, rows):
        ax1.plot([pr, roc], [yi, yi], color="#E2E8F0", lw=3.2,
                 solid_capstyle="round", zorder=1)
        ax1.scatter(roc, yi, s=34, color=C_NAVY, edgecolor="white",
                    linewidth=0.8, zorder=3)
        ax1.scatter(pr, yi, s=30, marker="D", color=C_TEAL, edgecolor="white",
                    linewidth=0.8, zorder=3)
        ax1.text(roc + 0.024, yi, f"{roc:.2f}", ha="left", va="center",
                 fontsize=6.8, color=C_NAVY, zorder=4)
        ax1.text(pr - 0.024, yi, f"{pr:.2f}", ha="right", va="center",
                 fontsize=6.8, color=C_TEAL, zorder=4)
    ax1.set_yticks(y)
    ax1.set_yticklabels([r[0] for r in rows], fontsize=7.6)
    ax1.set_ylim(-0.6, 5.95)
    ax1.set_xlim(0, 1.0)
    ax1.set_xticks([0, 0.25, 0.50, 0.75, 1.00])
    ax1.set_xticklabels(["0", "0.25", "0.50", "0.75", "1.00"])
    ax1.set_xlabel("Mean held-out score (3 seeds)")
    ax1.grid(axis="x", color=C_GRID, lw=0.6)
    ax1.grid(axis="y", visible=False)
    ax1.tick_params(axis="y", length=0)
    ax1.legend(
        handles=[
            Line2D([0], [0], marker="o", color=C_NAVY, lw=0, ms=4.8,
                   label="ROC-AUC"),
            Line2D([0], [0], marker="D", color=C_TEAL, lw=0, ms=4.2,
                   label="PR-AUC"),
        ],
        loc="upper left", bbox_to_anchor=(0.0, 1.0), ncol=2,
        fontsize=6.7, handlelength=0.8, handletextpad=0.3,
        columnspacing=0.9, borderaxespad=0.15,
    )
    panel_title(ax1, "(a) Risk models")

    # (b) Reliability diagram with a count histogram underneath.
    sub = gs[0, 1].subgridspec(2, 1, height_ratios=[3.0, 1.0], hspace=0.12)
    ax2 = fig.add_subplot(sub[0])
    ax2h = fig.add_subplot(sub[1], sharex=ax2)

    reliable = [b for b in calib if b["count"] >= 20]
    sparse = [b for b in calib if b["count"] < 20]
    ax2.plot([0, 1], [0, 1], color=C_MUTED, lw=0.9, ls=(0, (4, 2)), zorder=1)
    ax2.plot([b["pred"] for b in reliable], [b["obs"] for b in reliable],
             color=C_NAVY, lw=1.1, alpha=0.55, zorder=2)
    ax2.scatter([b["pred"] for b in reliable], [b["obs"] for b in reliable],
                s=30, color=C_NAVY, edgecolors="white", linewidths=0.8, zorder=3)
    ax2.scatter([b["pred"] for b in sparse], [b["obs"] for b in sparse],
                s=18, facecolors="white", edgecolors="#64748B", linewidths=0.8,
                zorder=2)
    ax2.set_xlim(0, 1)
    ax2.set_ylim(-0.05, 1.04)
    ax2.set_yticks([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    ax2.set_yticklabels(["0", "0.2", "0.4", "0.6", "0.8", "1.0"])
    ax2.set_xticks([0, 0.25, 0.50, 0.75, 1.00])
    ax2.tick_params(labelbottom=False)
    ax2.set_ylabel("Observed failure rate", labelpad=2)
    ax2.text(0.97, 0.05, f"Brier = {risk['xgboost']['brier']:.3f}",
             ha="right", va="bottom", fontsize=6.9, color=C_SLATE)
    panel_title(ax2, "(b) Reliability, XGBoost")

    counts = [b["count"] for b in calib]
    centers = [b["lower"] + 0.05 for b in calib]
    ax2h.bar(centers, counts, width=0.082, color="#CBD5E1",
             edgecolor="white", linewidth=0.5, zorder=2)
    ax2h.set_yscale("log")
    ax2h.set_ylim(1, 5000)
    ax2h.set_yticks([1, 10, 100, 1000])
    ax2h.set_yticklabels(["1", "10", "100", "1k"])
    ax2h.set_xticks([0, 0.25, 0.50, 0.75, 1.00])
    ax2h.set_xticklabels(["0", "0.25", "0.50", "0.75", "1.00"])
    ax2h.set_xlabel("Predicted probability")
    ax2h.set_ylabel("Trades", labelpad=2)
    ax2h.grid(axis="y", color=C_GRID, lw=0.5)
    ax2h.grid(axis="x", visible=False)
    ax2h.tick_params(axis="y", labelsize=6.8, length=2.4)

    # (c) Horizontal stacked latency with process peak RSS annotated as text.
    ax3 = fig.add_subplot(gs[0, 2])
    cfgs = systems["configs"]
    yc = np.arange(len(cfgs))[::-1]
    stages = [
        ("Generate", [c["generate_s"] for c in cfgs], "#64748B"),
        ("Timing", [c["train_timing_s"] for c in cfgs], C_AMBER),
        ("Risk", [c["train_risk_s"] for c in cfgs], C_NAVY),
        ("Replay", [c["compare_s"] for c in cfgs], C_TEAL),
    ]
    left = np.zeros(len(cfgs))
    for label, values, color in stages:
        vals = np.array(values)
        ax3.barh(yc, vals, left=left, height=0.55, color=color,
                 edgecolor="white", linewidth=0.7, label=label, zorder=2)
        left += vals
    rss = [c["peak_rss_mib"] for c in cfgs]
    for yi, total, mem in zip(yc, left, rss):
        ax3.text(total + 2.4, yi, f"{total:.1f} s · {mem / 1024:.2f} GiB",
                 ha="left", va="center", fontsize=6.6, color="#334155")

    ax3.set_yticks(yc)
    ax3.set_yticklabels(["20k\nbaseline", "20k\noptimized", "50k\noptimized"],
                        fontsize=7.4)
    ax3.set_ylim(-0.6, 2.85)
    ax3.set_xlim(0, 115)
    ax3.set_xticks([0, 25, 50, 75, 100])
    ax3.set_xlabel("Cumulative wall-clock time (s)")
    ax3.grid(axis="x", color=C_GRID, lw=0.6)
    ax3.grid(axis="y", visible=False)
    ax3.tick_params(axis="y", length=0)
    ax3.legend(loc="upper right", bbox_to_anchor=(1.0, 1.0), ncol=2,
               fontsize=6.5, handlelength=0.9, handletextpad=0.35,
               columnspacing=0.8, borderaxespad=0.1)
    panel_title(ax3, "(c) Systems scaling")

    save(fig, "fig4_models_systems")
    return {"risk": risk, "ablations": abl, "calibration": calib}


# --------------------------------------------------------------------------- #
# Audit dump
# --------------------------------------------------------------------------- #
def build_audit() -> dict:
    main = load(RUN_MAIN)
    timing = load(RUN_TIMING)
    liq = load(RUN_LIQUIDITY)
    ops = load(RUN_OPERATIONAL)

    payload = {
        "source_runs": {
            "main": RUN_MAIN,
            "timing": RUN_TIMING,
            "liquidity": RUN_LIQUIDITY,
            "operational": RUN_OPERATIONAL,
        },
        "main_code_hash": main["code_hash"],
        "main_protocol": main["protocol_checks"],
        "main_means": {
            f"budget={b}|policy={p}": v for (b, p), v in study_means(main).items()
        },
        "main_uncertainty_vs_fixed0": {
            f"budget={u['budget_limit']}|policy={u['policy_id']}": {
                "cost_saved": u["cost_saved"],
                "failures_avoided": u["failures_avoided"],
                "verdict": u["replay_cost_verdict"],
            }
            for u in main["uncertainty"]
        },
        "timing_sensitivity": timing["timing_sensitivity"],
        "ood": {
            "liquidity": {
                "overrides": liq.get("overrides"),
                "uncertainty": {
                    u["policy_id"]: u["cost_saved"] for u in liq["uncertainty"]
                },
            },
            "operational": {
                "overrides": ops.get("overrides"),
                "uncertainty": {
                    u["policy_id"]: u["cost_saved"] for u in ops["uncertainty"]
                },
            },
        },
        "systems": json.loads((HERE / "measured_systems.json").read_text()),
    }
    payload.update(make_fig4_models_systems())
    return round_all(payload)


def main() -> None:
    make_fig1_architecture()
    make_fig2_budget_frontier()
    make_fig3_stress_timing()
    payload = build_audit()
    (HERE / "source_values.json").write_text(json.dumps(payload, indent=2) + "\n")
    print("Wrote fig1-fig4 (PDF + PNG) and source_values.json to", HERE)


if __name__ == "__main__":
    main()
