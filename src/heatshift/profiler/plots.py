"""Plots of GPU profiles (placeholder or measured) and of a profiling run.

Every figure says where its numbers come from. Rows with is_synthetic = True are labelled
"PLACEHOLDER (not measured)" in the title, in a watermark on every panel and in the footer, which
also prints each row's `source`. Measured rows are labelled with their run id.

Used by notebooks/profile_plots.ipynb, and from the command line to save PNGs:

    uv run python -m heatshift.profiler.plots                       # placeholder profiles
    uv run python -m heatshift.profiler.plots profiler_runs/<run_id> # a measured run

Colours: batch sizes use one blue ramp, light to dark (ordinal); profiles use fixed categorical
slots, with measured profiles drawn solid and placeholder profiles dashed. Both palettes were
checked with a colour-vision-deficiency validator (adjacent lightness steps, contrast).
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd
from matplotlib.figure import Figure

from heatshift import config
from heatshift.ingestion.gpu_profile import placeholder_profile
from heatshift.profiler import results

PLACEHOLDER_LABEL = "PLACEHOLDER (not measured)"

INK = "#191919"
INK_2 = "#666666"
GRID = "#e7e7e7"
AXIS = "#c2c2c2"
# Ordinal blue ramp for batch sizes, light -> dark (lightest step clears 2:1 on white).
BATCH_RAMP = ["#84b9f3", "#519ced", "#2370cd", "#1757ac", "#0e3d7e", "#0a2a5a"]
# Categorical slots: measured profiles first, then placeholder variants by exponent.
MEASURED_SLOTS = ["#257de0", "#6a4ce2", "#008a17"]  # blue, violet, green
PLACEHOLDER_SLOTS = ["#f47230", "#00b894", "#f2a600", "#ee7fac"]  # orange, aqua, yellow, magenta
MARKERS = ["o", "s", "^", "D", "v", "P"]


# ----------------------------------------------------------------------------- loading


def placeholder_profiles(cfg: dict | None = None) -> pd.DataFrame:
    """The default placeholder profile and its sensitivity variants, built from config."""
    cfg = cfg if cfg is not None else config.load("gpu_placeholder")
    p = cfg["placeholder"]
    exponents = [float(p["power_exponent"]), *map(float, p.get("sensitivity_exponents", []))]
    return pd.concat([placeholder_profile(cfg, e) for e in exponents], ignore_index=True)


def measured_profile(run_dir: Path) -> pd.DataFrame:
    """The `gpu_profile` rows of a complete run (written only when every point finished)."""
    path = Path(run_dir) / "gpu_profile.parquet"
    if not path.exists():
        raise FileNotFoundError(f"{path} missing: the run did not complete")
    return pd.read_parquet(path)


# --------------------------------------------------------------------------- provenance


def is_placeholder(df: pd.DataFrame) -> bool:
    return bool(df["is_synthetic"].any())


def provenance(df: pd.DataFrame) -> str:
    """A one-line label for the title: what kind of numbers these are."""
    synthetic = df["is_synthetic"].astype(bool)
    if synthetic.all():
        return PLACEHOLDER_LABEL
    if not synthetic.any():
        return "Measured"
    return f"Measured and {PLACEHOLDER_LABEL}"


def profile_label(rows: pd.DataFrame) -> str:
    """Legend label for one profile_id."""
    first = rows.iloc[0]
    if bool(first["is_synthetic"]):
        return f"placeholder, exponent {first['power_exponent']:g} (not measured)"
    return f"measured, {str(first['source']).removeprefix(results.SOURCE_PREFIX)}"


def _stamp(fig: Figure, df: pd.DataFrame, title: str) -> None:
    """Title with the provenance label, a footer with every source, watermark if synthetic."""
    fig.suptitle(f"{provenance(df)}\n{title}", color=INK, fontsize=11, fontweight="bold")
    sources = sorted(df["source"].astype(str).unique())
    footer = "\n".join(f"Source: {s}" for s in sources)
    height_in = fig.get_size_inches()[1]
    reserve = (len(sources) * 0.13 + 0.12) / height_in  # ~0.13 in per 7 pt line, plus margin
    fig.get_layout_engine().set(rect=(0, reserve, 1, 1 - reserve))
    fig.text(0.01, 0.01, footer, color=INK_2, fontsize=7, va="bottom", linespacing=1.3)
    if is_placeholder(df):
        for ax in fig.axes:
            ax.text(
                0.5,
                0.5,
                "PLACEHOLDER\nNOT MEASURED",
                transform=ax.transAxes,
                ha="center",
                va="center",
                rotation=25,
                fontsize=16,
                fontweight="bold",
                color=INK_2,
                alpha=0.18,
                zorder=0,
            )


def _style(ax, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel, color=INK_2)
    ax.set_ylabel(ylabel, color=INK_2)
    ax.tick_params(colors=INK_2, labelsize=8)
    ax.grid(True, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(AXIS)


def _one_profile(df: pd.DataFrame, profile_id: str | None) -> pd.DataFrame:
    ids = df["profile_id"].unique()
    if profile_id is None:
        if len(ids) == 1:
            return df
        default = df[df["is_default"].astype(bool)]
        if default["profile_id"].nunique() != 1:
            raise ValueError(f"several profiles {list(ids)}: pass profile_id")
        return default
    if profile_id not in ids:
        raise ValueError(f"profile_id {profile_id!r} not in {list(ids)}")
    return df[df["profile_id"] == profile_id]


# ------------------------------------------------------------------------------ figures


def plot_profile(df: pd.DataFrame, profile_id: str | None = None) -> Figure:
    """Four panels against the power cap, one line per batch size.

    Throughput, throughput relative to the highest cap, energy per output token
    (average power / output tokens per second) and time per output token.
    """
    p = _one_profile(df, profile_id).sort_values(["batch_size", "power_cap_w"])
    batches = sorted(p["batch_size"].unique())
    if len(batches) > len(BATCH_RAMP):
        raise ValueError(f"at most {len(BATCH_RAMP)} batch sizes per figure")
    fig = Figure(figsize=(11, 7.5), layout="constrained")
    axes = fig.subplots(2, 2, sharex=True).ravel()
    for i, b in enumerate(batches):
        rows = p[p["batch_size"] == b]
        cap = rows["power_cap_w"].to_numpy()
        tput = rows["decode_tokens_per_s"].to_numpy()
        top = tput[np.argmax(cap)]
        series = [
            tput,
            tput / top,
            rows["avg_power_w"].to_numpy() / tput,
            rows["tpot_s"].to_numpy() * 1000,
        ]
        for ax, y in zip(axes, series, strict=True):
            ax.plot(
                cap,
                y,
                color=BATCH_RAMP[i],
                marker=MARKERS[i],
                markersize=5,
                linewidth=2,
                label=f"{b}",
            )
    ylabels = [
        "Output tokens/s",
        "Throughput / throughput at highest cap",
        "Energy per output token (J)",
        "Time per output token, p50 (ms)",
    ]
    for ax, ylabel in zip(axes, ylabels, strict=True):
        _style(ax, "GPU power cap (W)" if ax in axes[2:] else "", ylabel)
    axes[0].set_yscale("log")
    axes[2].set_yscale("log")
    axes[1].set_ylim(0, 1.05)
    # The relative-throughput panel has room below its lines; keep the legend off the data.
    handles, labels = axes[0].get_legend_handles_labels()
    axes[1].legend(
        handles,
        labels,
        title="Batch size",
        loc="lower right",
        fontsize=8,
        title_fontsize=8,
        frameon=False,
        ncol=3,
    )
    first = p.iloc[0]
    _stamp(fig, p, f"{first['model']} on {first['gpu']} ({first['profile_id']})")
    return fig


def plot_relative_throughput(df: pd.DataFrame, batch_size: int | None = None) -> Figure:
    """Throughput relative to each profile's highest cap, one line per profile, at one batch.

    Compares placeholder exponents (dashed) with measured runs (solid).
    """
    common = set.intersection(*(set(g["batch_size"]) for _, g in df.groupby("profile_id")))
    if batch_size is None:
        batch_size = max(common)
    if batch_size not in common:
        raise ValueError(f"batch size {batch_size} is not in every profile ({sorted(common)})")
    d = df[df["batch_size"] == batch_size]
    measured = [
        i for i in d["profile_id"].unique() if not d[d["profile_id"] == i]["is_synthetic"].any()
    ]
    synthetic = sorted(
        set(d["profile_id"]) - set(measured),
        key=lambda i: d[d["profile_id"] == i]["power_exponent"].iloc[0],
    )
    if len(measured) > len(MEASURED_SLOTS) or len(synthetic) > len(PLACEHOLDER_SLOTS):
        raise ValueError("too many profiles for one figure: filter by profile_id")
    fig = Figure(figsize=(7.5, 5), layout="constrained")
    ax = fig.subplots()
    plan = [(i, c, "-") for i, c in zip(sorted(measured), MEASURED_SLOTS, strict=False)]
    plan += [(i, c, "--") for i, c in zip(synthetic, PLACEHOLDER_SLOTS, strict=False)]
    for k, (pid, colour, style) in enumerate(plan):
        rows = d[d["profile_id"] == pid].sort_values("power_cap_w")
        cap = rows["power_cap_w"].to_numpy()
        tput = rows["decode_tokens_per_s"].to_numpy()
        ax.plot(
            cap,
            tput / tput[np.argmax(cap)],
            color=colour,
            linestyle=style,
            marker=MARKERS[k % len(MARKERS)],
            markersize=5,
            linewidth=2,
            label=profile_label(rows),
        )
    _style(ax, "GPU power cap (W)", "Throughput / throughput at highest cap")
    ax.set_ylim(0, 1.05)
    ax.legend(fontsize=8, frameon=False, loc="lower right")
    _stamp(fig, d, f"Throughput kept under a power cap (batch size {batch_size})")
    return fig


def plot_run_timeline(run_dir: Path) -> Figure:
    """A measured run over time: power against the enforced limit, temperature, SM clock."""
    metadata, frames = results.load_run(Path(run_dir))
    s = frames["samples"].sort_values("t")
    minutes = (s["t"] - s["t"].iloc[0]) / 60
    fig = Figure(figsize=(11, 7.5), layout="constrained")
    ax_p, ax_t, ax_c = fig.subplots(3, 1, sharex=True)
    ax_p.plot(minutes, s["power_w"], color=BATCH_RAMP[2], linewidth=1, label="power (sampled)")
    ax_p.plot(
        minutes, s["enforced_limit_w"], color=INK_2, linewidth=1.2, linestyle="--", label="limit"
    )
    ax_p.legend(fontsize=8, frameon=False, loc="upper right")
    ax_t.plot(minutes, s["temp_c"], color=BATCH_RAMP[2], linewidth=1)
    ax_c.plot(minutes, s["sm_clock_mhz"], color=BATCH_RAMP[2], linewidth=1)
    _style(ax_p, "", "Power (W)")
    _style(ax_t, "", "GPU temperature (°C)")
    _style(ax_c, "Minutes since the run started", "SM clock (MHz)")
    label = pd.DataFrame(
        {"is_synthetic": [False], "source": [f"{results.SOURCE_PREFIX}{metadata['run_id']}"]}
    )
    _stamp(fig, label, f"{metadata['model']} on {metadata['gpu']['name']} ({metadata['status']})")
    return fig


# ----------------------------------------------------------------------------------- CLI


def save_all(run_dir: Path | None, out: Path) -> list[Path]:
    """Write every figure for the placeholder (run_dir None) or for a measured run."""
    out.mkdir(parents=True, exist_ok=True)
    figures: dict[str, Figure] = {}
    profiles = placeholder_profiles()
    if run_dir is None:
        figures["placeholder_profile"] = plot_profile(profiles)
        figures["placeholder_relative_throughput"] = plot_relative_throughput(profiles)
    else:
        measured = measured_profile(run_dir)
        figures["measured_profile"] = plot_profile(measured)
        both = pd.concat([measured, profiles], ignore_index=True)
        figures["measured_vs_placeholder"] = plot_relative_throughput(both)
        figures["run_timeline"] = plot_run_timeline(run_dir)
    paths = []
    for name, fig in figures.items():
        path = out / f"{name}.png"
        fig.savefig(path, dpi=130)
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m heatshift.profiler.plots", description=__doc__)
    p.add_argument("run_dir", nargs="?", type=Path, help="a profiler_runs/<run_id> folder")
    p.add_argument("--out", type=Path, help="folder for the PNGs (default: <run_dir>/plots)")
    args = p.parse_args(argv)
    out = args.out or (args.run_dir / "plots" if args.run_dir else Path("profiler_runs/plots"))
    for path in save_all(args.run_dir, out):
        print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
