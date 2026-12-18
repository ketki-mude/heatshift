"""Static figures for RESULTS.md and the README (matplotlib, PNG).

Colours follow one fixed mapping per policy (validated for colour-vision deficiency as an
adjacent set in the order joint, cap_only, shift_only, stacked); the baseline is a grey
reference. Every figure carries a footer stamp built from the result flags: SIMULATED always,
and PROVISIONAL when power-cap results rest on a synthetic GPU profile (D53).
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from heatshift.experiments.common import CHANGE_POLICIES, POLICY_NAMES

INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
POLICY_COLOURS = {
    "joint": "#257de0",
    "cap_only": "#f47230",
    "shift_only": "#00b894",
    "stacked": "#f2a600",
    "baseline": INK2,
}
DPI = 150

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica Neue", "Helvetica", "Arial", "DejaVu Sans"],
        "font.size": 9,
        "text.color": INK,
        "axes.labelcolor": INK2,
        "axes.edgecolor": AXIS,
        "axes.linewidth": 0.8,
        "axes.grid": True,
        "axes.axisbelow": True,
        "grid.color": GRID,
        "grid.linewidth": 0.6,
        "xtick.color": INK2,
        "ytick.color": INK2,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.titlesize": 10,
        "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "legend.frameon": False,
        "savefig.facecolor": "white",
    }
)


def _finish(fig: plt.Figure, title: str, subtitle: str, stamp: str, path: Path) -> Path:
    h_in = fig.get_figheight()  # place title and subtitle a fixed distance from the top
    fig.suptitle(title, x=0.01, y=1 - 0.1 / h_in, ha="left", va="top", fontsize=12, weight="bold")
    fig.text(0.01, 1 - 0.38 / h_in, subtitle, ha="left", va="top", color=INK2, fontsize=9)
    fig.text(0.01, 0.005, stamp, ha="left", va="bottom", color=INK2, fontsize=7.5, wrap=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=DPI)
    plt.close(fig)
    return path


def _pct_label(v: float) -> str:
    s = f"{v:+.1f}%"
    return "0.0%" if s in ("+0.0%", "-0.0%") else s


def savings_by_site(
    default: pd.DataFrame, site_names: dict[str, str], stamp: str, path: Path
) -> Path:
    """Small multiples: rows = metric, columns = site; bars = change vs baseline per policy."""
    metrics = [
        ("facility_kwh_vs_baseline_pct", "Facility energy"),
        ("water_l_vs_baseline_pct", "Water"),
        ("bill_usd_vs_baseline_pct", "Bill (electricity + water)"),
        ("carbon_high_kg_vs_baseline_pct", "Carbon (high bound)"),
    ]
    sites = list(dict.fromkeys(default["site_id"]))
    fig, axes = plt.subplots(
        len(metrics), len(sites), figsize=(10, 8.4), sharex="row", squeeze=False
    )
    fig.subplots_adjust(left=0.16, right=0.97, top=0.88, bottom=0.08, hspace=0.55, wspace=0.12)
    for i, (col, name) in enumerate(metrics):
        lo = min(0.0, default[col].min())
        hi = max(0.0, default[col].max())
        pad = 0.28 * (hi - lo or 1.0)
        for j, site in enumerate(sites):
            ax = axes[i][j]
            d = default[default["site_id"] == site].set_index("policy")
            y = np.arange(len(CHANGE_POLICIES))[::-1]
            vals = [float(d.loc[p, col]) for p in CHANGE_POLICIES]
            ax.barh(y, vals, height=0.62, color=[POLICY_COLOURS[p] for p in CHANGE_POLICIES])
            ax.axvline(0, color=AXIS, linewidth=0.8)
            for yy, v in zip(y, vals, strict=True):
                ax.text(
                    v + (0.02 if v >= 0 else -0.02) * (hi - lo or 1.0),
                    yy,
                    _pct_label(v),
                    va="center",
                    ha="left" if v >= 0 else "right",
                    fontsize=7.5,
                    color=INK,
                )
            ax.set_xlim(lo - pad, hi + pad)
            ax.set_yticks(y, [POLICY_NAMES[p] for p in CHANGE_POLICIES] if j == 0 else [])
            ax.tick_params(axis="y", length=0)
            ax.grid(axis="y", visible=False)
            ax.xaxis.set_major_formatter(lambda v, _: f"{v:g}%")
            if i == 0:
                ax.set_title(site_names.get(site, site), fontsize=10)
            if j == 0:
                ax.text(-0.62, 1.12, name, transform=ax.transAxes, fontsize=9, fontweight="bold")
    return _finish(
        fig,
        "Change against the baseline, default point",
        "One July 2024 week; busiest step at 80% of the latency headroom; 30% of work flexible.",
        stamp,
        path,
    )


def exponent_sweep(
    grid_default: pd.DataFrame, site_names: dict[str, str], stamp: str, path: Path
) -> Path:
    """Facility-energy change vs the placeholder's power exponent, one panel per site."""
    sites = list(dict.fromkeys(grid_default["site_id"]))
    fig, axes = plt.subplots(1, len(sites), figsize=(10, 3.9), sharey=True, squeeze=False)
    fig.subplots_adjust(left=0.07, right=0.86, top=0.78, bottom=0.2, wspace=0.08)
    col = "facility_kwh_vs_baseline_pct"
    for j, site in enumerate(sites):
        ax = axes[0][j]
        d = grid_default[grid_default["site_id"] == site]
        for p in CHANGE_POLICIES:
            dp = d[d["policy"] == p].sort_values("power_exponent")
            ax.plot(
                dp["power_exponent"],
                dp[col],
                color=POLICY_COLOURS[p],
                linewidth=1.8,
                marker="o",
                markersize=5,
                markeredgecolor="white",
                markeredgewidth=1.2,
            )
            if j == len(sites) - 1:
                last = dp.iloc[-1]
                ax.annotate(
                    POLICY_NAMES[p],
                    (last["power_exponent"], last[col]),
                    xytext=(8, 0),
                    textcoords="offset points",
                    va="center",
                    fontsize=7.5,
                    color=INK,
                )
        ax.axhline(0, color=AXIS, linewidth=0.8)
        ax.set_title(site_names.get(site, site))
        ax.set_xticks(sorted(d["power_exponent"].unique()))
        ax.set_xlabel("Placeholder exponent p")
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:g}%")
    axes[0][0].set_ylabel("Facility energy vs baseline")
    return _finish(
        fig,
        "How much the saving depends on the placeholder GPU curve",
        "Default load and flexible share. Placeholder throughput ~ power^p: a lower p means"
        " capped GPUs lose less speed.",
        stamp,
        path,
    )


def week_view(
    hourly: pd.DataFrame, site: str, site_name: str, tz: str, stamp: str, path: Path
) -> Path:
    """Inputs and the joint plan over the week: temperature, price, facility power, mean cap."""
    h = hourly[hourly["in_week"]].copy()
    h["local"] = pd.to_datetime(h["hour"], utc=True).dt.tz_convert(tz).dt.tz_localize(None)
    base = h[h["policy"] == "baseline"].sort_values("local")
    joint = h[h["policy"] == "joint"].sort_values("local")
    fig, axes = plt.subplots(4, 1, figsize=(10, 7.6), sharex=True)
    fig.subplots_adjust(left=0.09, right=0.84, top=0.88, bottom=0.08, hspace=0.32)
    axes[0].plot(base["local"], base["temp_c"], color=INK2, linewidth=1.4)
    axes[0].set_ylabel("Outside °C")
    axes[1].step(base["local"], base["price_usd_per_kwh"], where="post", color=INK2, linewidth=1.4)
    axes[1].set_ylabel("Price $/kWh")
    for d, p in ((base, "baseline"), (joint, "joint")):
        axes[2].plot(
            d["local"],
            d["facility_kwh"],
            color=POLICY_COLOURS[p],
            linewidth=1.4,
            label=POLICY_NAMES[p],
        )
        axes[3].plot(d["local"], d["mean_busy_cap_w"], color=POLICY_COLOURS[p], linewidth=1.4)
        axes[3].annotate(
            POLICY_NAMES[p],
            (d["local"].iloc[-1], d["mean_busy_cap_w"].iloc[-1]),
            xytext=(6, 0),
            textcoords="offset points",
            va="center",
            fontsize=7.5,
        )
    axes[2].set_ylabel("Facility kW")
    axes[2].legend(loc="lower left", ncol=2, fontsize=7.5, bbox_to_anchor=(0, 0.98))
    axes[3].set_ylabel("Mean GPU cap W")
    axes[3].set_xlabel(f"Local time ({tz})")
    for ax in axes:
        ax.set_ylim(bottom=0 if ax is not axes[0] else None)
    return _finish(
        fig,
        f"{site_name}: the week, hour by hour",
        "Default point. Facility power counts the week's arrivals only.",
        stamp,
        path,
    )


def carbon_price_sweep(
    sweep: pd.DataFrame, site_names: dict[str, str], stamp: str, path: Path
) -> Path:
    """Carbon (high bound) change vs the what-if carbon price, one panel per site."""
    sites = list(dict.fromkeys(sweep["site_id"]))
    fig, axes = plt.subplots(1, len(sites), figsize=(10, 3.9), sharey=True, squeeze=False)
    fig.subplots_adjust(left=0.07, right=0.86, top=0.78, bottom=0.2, wspace=0.08)
    col = "carbon_high_kg_vs_baseline_pct"
    for j, site in enumerate(sites):
        ax = axes[0][j]
        d = sweep[sweep["site_id"] == site]
        for p in ("joint", "shift_only"):
            dp = d[d["policy"] == p].sort_values("carbon_price_usd_per_t")
            ax.plot(
                dp["carbon_price_usd_per_t"],
                dp[col],
                color=POLICY_COLOURS[p],
                linewidth=1.8,
                marker="o",
                markersize=5,
                markeredgecolor="white",
                markeredgewidth=1.2,
            )
            if j == len(sites) - 1:
                last = dp.iloc[-1]
                ax.annotate(
                    POLICY_NAMES[p],
                    (last["carbon_price_usd_per_t"], last[col]),
                    xytext=(8, 0),
                    textcoords="offset points",
                    va="center",
                    fontsize=7.5,
                )
        ax.axhline(0, color=AXIS, linewidth=0.8)
        ax.set_title(site_names.get(site, site))
        ax.set_xlabel("Carbon price, $ per tonne CO2 (what-if)")
        ax.yaxis.set_major_formatter(lambda v, _: f"{v:g}%")
    axes[0][0].set_ylabel("Carbon (high bound) vs baseline")
    return _finish(
        fig,
        "What a carbon price changes",
        "Default point. $0 is the default (a real bill has no carbon price).",
        stamp,
        path,
    )


def sensitivity_dots(
    sens: pd.DataFrame, site_names: dict[str, str], stamp: str, path: Path
) -> Path:
    """HeatShift's facility-energy change under each sensitivity run, against the default."""
    sites = list(dict.fromkeys(sens["site_id"]))
    labels = list(dict.fromkeys(sens["run_label"]))
    fig, axes = plt.subplots(
        1, len(sites), figsize=(10, 0.42 * len(labels) + 1.9), sharey=True, squeeze=False
    )
    fig.subplots_adjust(left=0.27, right=0.98, top=0.8, bottom=0.17, wspace=0.08)
    col = "facility_kwh_vs_baseline_pct"
    y = {lab: i for i, lab in enumerate(labels[::-1])}
    for j, site in enumerate(sites):
        ax = axes[0][j]
        d = sens[sens["site_id"] == site]
        ref = d.loc[d["run_name"] == "default", col]
        if len(ref):
            ax.axvline(float(ref.iloc[0]), color=INK2, linewidth=1.0, linestyle=(0, (6, 4)))
        ax.scatter(
            d[col],
            d["run_label"].map(y),
            s=36,
            color=POLICY_COLOURS["joint"],
            edgecolors="white",
            linewidths=1.2,
            zorder=3,
        )
        ax.set_yticks(list(y.values()), list(y.keys()))
        ax.tick_params(axis="y", length=0)
        ax.set_title(site_names.get(site, site))
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:g}%")
        ax.set_xlabel("Facility energy vs baseline")
    return _finish(
        fig,
        "HeatShift (joint) under other assumptions",
        "Each dot is one run at the default point; the dashed line is the default run.",
        stamp,
        path,
    )


def forecast_modes(
    kept: pd.DataFrame,
    site_names: dict[str, str],
    mode_names: dict[str, str],
    stamp: str,
    path: Path,
) -> Path:
    """HeatShift's facility-energy change per planning mode, one panel per site."""
    sites = list(dict.fromkeys(kept["site_id"]))
    modes = [m for m in mode_names if m in set(kept["mode"])]
    fig, axes = plt.subplots(1, len(sites), figsize=(10, 3.4), sharex=True, squeeze=False)
    fig.subplots_adjust(left=0.27, right=0.97, top=0.74, bottom=0.2, wspace=0.1)
    lo = min(0.0, kept["change"].min())
    for j, site in enumerate(sites):
        ax = axes[0][j]
        d = kept[kept["site_id"] == site].set_index("mode")
        y = np.arange(len(modes))[::-1]
        vals = [float(d.loc[m, "change"]) for m in modes]
        ax.barh(y, vals, height=0.6, color=POLICY_COLOURS["joint"])
        span = abs(lo) or 1.0
        for yy, v, m in zip(y, vals, modes, strict=True):
            miss = float(d.loc[m, "interactive_miss_pct"])
            label = _pct_label(v) + (f", {miss:.2f}% misses" if miss > 0.005 else "")
            ax.text(0.03 * span, yy, label, va="center", ha="left", fontsize=7.5)
        ax.axvline(0, color=AXIS, linewidth=0.8)
        ax.set_xlim(lo * 1.12, 0.95 * span)
        ax.set_yticks(y, [mode_names[m] for m in modes] if j == 0 else [])
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="y", visible=False)
        ax.set_title(site_names.get(site, site))
        ax.xaxis.set_major_formatter(lambda v, _: f"{v:g}%")
        ax.set_xlabel("Facility energy vs baseline")
    return _finish(
        fig,
        "HeatShift (joint) with real forecasts",
        "Default point, carbon price $0. Misses: interactive tokens above the latency headroom.",
        stamp,
        path,
    )


def peak_margin_sweep(
    worst: pd.DataFrame,
    mode_names: dict[str, str],
    chosen: float | None,
    stamp: str,
    path: Path,
) -> Path:
    """Saving and latency misses against the planner's safety margin for traffic peaks (D63).

    `worst` holds, per mode and margin, HeatShift's facility-energy change at the least
    favourable site (`change`) and the largest miss share of any planned policy and site
    (`miss`). Two panels share the margin axis, so no chart has two y-scales.
    """
    styles = {
        "rolling_lightgbm": {"linestyle": "-", "marker": "o"},
        "rolling_seasonal_naive": {"linestyle": "--", "marker": "s"},
    }
    modes = [m for m in styles if m in set(worst["mode"])]
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.9), sharex=True)
    fig.subplots_adjust(left=0.08, right=0.97, top=0.76, bottom=0.21, wspace=0.28)
    panels = (
        ("change", "HeatShift facility energy vs baseline", lambda v, _: f"{v:g}%"),
        ("miss", "Interactive tokens missing the target", lambda v, _: f"{v:.2f}%"),
    )
    for ax, (col, ylabel, fmt) in zip(axes, panels, strict=True):
        for m in modes:
            d = worst[worst["mode"] == m].sort_values("peak_margin")
            ax.plot(
                100 * d["peak_margin"],
                d[col],
                color=POLICY_COLOURS["joint"],
                linewidth=1.8,
                markersize=5,
                markeredgecolor="white",
                markeredgewidth=1.0,
                **styles[m],
            )
            if ax is axes[0]:  # label where the two lines are far apart
                at = d[d["peak_margin"] >= d["peak_margin"].max() / 6].iloc[0]
                below = m == "rolling_lightgbm"
                name = mode_names[m].removeprefix("Real forecasts, ")
                ax.annotate(
                    name[0].upper() + name[1:],
                    (100 * at["peak_margin"], at[col]),
                    xytext=(6, -10 if below else 10),
                    textcoords="offset points",
                    va="top" if below else "bottom",
                    fontsize=7.5,
                )
        if chosen is not None:
            ax.axvline(100 * chosen, color=INK2, linewidth=0.8, linestyle=":")
            ax.annotate(
                f"default +{100 * chosen:g}%",
                (100 * chosen, 1.0),
                xycoords=("data", "axes fraction"),
                xytext=(4, -2),
                textcoords="offset points",
                va="top",
                fontsize=7.5,
                color=INK2,
            )
        ax.axhline(0, color=AXIS, linewidth=0.8)
        ax.set_ylabel(ylabel)
        ax.yaxis.set_major_formatter(fmt)
        ax.xaxis.set_major_formatter(lambda v, _: f"+{v:g}%" if v > 0 else "0%")
        ax.set_xlabel("Extra headroom for the forecast busiest 5 minutes")
    axes[0].set_title("Energy saving (least favourable site)")
    axes[1].set_title("Latency misses (worst planned policy and site)")
    return _finish(
        fig,
        "Safety margin for traffic peaks: saving against latency misses",
        "Real forecasts, re-planned hourly; default point, carbon price $0. Solid: LightGBM"
        " traffic forecast; dashed: seasonal naive.",
        stamp,
        path,
    )
