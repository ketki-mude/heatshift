"""The Forecasts section of RESULTS.md and its README line (Phase 5), from results/forecast_*.

Every number and data-dependent sentence is computed here from forecast_summary.parquet,
forecast_accuracy.parquet and forecast_margin.parquet (the peak-margin sweep, D63).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from heatshift.experiments import common, figures
from heatshift.experiments.common import (
    MODE_NAMES,
    POLICY_NAMES,
    SERIES_NAMES,
)
from heatshift.forecasting import site as site_fc

REAL_MODES = ("rolling_lightgbm", "rolling_seasonal_naive")
PLANNED = ("joint", "cap_only", "shift_only", "stacked")  # every policy that follows a plan
ZERO_PCT = 0.005  # a share below this prints as 0.00%: "zero to two decimals"


@dataclass
class ForecastFacts:
    summary: pd.DataFrame
    accuracy: pd.DataFrame
    site_names: dict[str, str]
    margin: pd.DataFrame | None = None  # the peak-margin sweep (D63)

    @property
    def sites(self) -> list[str]:
        return list(dict.fromkeys(self.summary["site_id"]))

    def kept(self, metric: str = "facility_kwh", carbon: float = 0.0) -> pd.DataFrame:
        """Per site, policy and mode: change vs baseline and share of the perfect saving kept."""
        return common.kept(self.summary, metric, carbon)


def load(results_dir: Path, site_names: dict[str, str]) -> ForecastFacts | None:
    s, a = results_dir / "forecast_summary.parquet", results_dir / "forecast_accuracy.parquet"
    if not (s.exists() and a.exists()):
        return None
    m = results_dir / "forecast_margin.parquet"
    margin = pd.read_parquet(m) if m.exists() else None
    return ForecastFacts(pd.read_parquet(s), pd.read_parquet(a), site_names, margin)


def _pct(v: float) -> str:
    if v is None or np.isnan(v):
        return "n/a"
    s = f"{v:+.1f}%"
    return s[1:] if float(s[1:-1]) == 0 else s


def _share(v: float) -> str:
    return "n/a" if v is None or np.isnan(v) else f"{100 * v:.0f}%"


def _span(values, fmt) -> str:
    lo, hi = fmt(min(values)), fmt(max(values))
    return lo if lo == hi else f"{lo} to {hi}"


def _table(df: pd.DataFrame) -> list[str]:
    cols = list(df.columns)
    out = ["| " + " | ".join(cols) + " |"]
    out.append("| " + " | ".join("---" if i == 0 else "---:" for i in range(len(cols))) + " |")
    out += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for _, r in df.iterrows()]
    return out


def headline(ff: ForecastFacts) -> list[str]:
    k = ff.kept()
    j = k[k["policy"] == "joint"]
    lines = []
    rp = j[j["mode"] == "rolling_perfect"]
    window = int(ff.summary["window_hours"].dropna().max())
    if len(rp):
        lines.append(
            f"- **Re-planning every hour** over a {window} h window, with a perfect forecast,"
            f" HeatShift keeps {_span(rp['kept'], _share)} of the one-plan-per-week"
            " facility-energy saving."
        )
    for mode in REAL_MODES:
        m = j[j["mode"] == mode]
        if not len(m):
            continue
        miss = m["interactive_miss_pct"].max()
        late = m["batch_late_pct"].max()
        text = (
            f"- **{MODE_NAMES[mode]}:** HeatShift keeps {_span(m['kept'], _share)} of its"
            " perfect-forecast facility-energy saving"
        )
        clean = _perfect_service_clean(ff)
        parts = []
        if miss > 0.005:
            parts.append(f"{miss:.2f}% of interactive tokens miss the latency target")
        if late > 0.005:
            parts.append(f"{late:.2f}% of batch tokens finish late")
        if parts:
            text += ", but " + " and ".join(parts) + " (worst site"
            text += "; none with a perfect forecast)" if clean else ")"
        lines.append(text + ".")
    more = k[(k["mode"].isin(REAL_MODES)) & (k["change"] < k["perfect"] - 0.05)]
    more = more[more["interactive_miss_pct"] > 0.005]
    if len(more):
        names = sorted({POLICY_NAMES[p] for p in more["policy"]})
        lines.append(
            f"- With real forecasts, {', '.join(names)} save **more** energy than with a perfect"
            " forecast in some runs. That extra saving is paid for with latency misses: the"
            " traffic forecasts miss peaks, so the planner keeps too little headroom and runs"
            " at lower caps than the traffic needs."
        )
    return lines


def _perfect_service_clean(ff: ForecastFacts) -> bool:
    p = ff.summary[ff.summary["mode"].isin(["perfect", "rolling_perfect"])]
    return bool(p["interactive_miss_pct"].max() < 0.005 and p["batch_late_pct"].max() < 0.005)


def kept_table(ff: ForecastFacts, carbon: float) -> list[str]:
    k = ff.kept(carbon=carbon)
    k_cost = ff.kept("weighted_cost_usd", carbon)
    rows = []
    for s in ff.sites:
        for mode in MODE_NAMES:
            r = k[(k["site_id"] == s) & (k["policy"] == "joint") & (k["mode"] == mode)]
            if not len(r):
                continue
            r = r.iloc[0]
            c = k_cost[
                (k_cost["site_id"] == s) & (k_cost["policy"] == "joint") & (k_cost["mode"] == mode)
            ].iloc[0]
            rows.append(
                {
                    "Site": ff.site_names.get(s, s),
                    "Planning": MODE_NAMES[mode],
                    "Facility energy": _pct(r["change"]),
                    "Kept": _share(r["kept"]),
                    "Planner's cost": _pct(c["change"]),
                    "Kept (cost)": _share(c["kept"]),
                    "Latency misses": f"{r['interactive_miss_pct']:.2f}%",
                    "Late batch": f"{r['batch_late_pct']:.2f}%",
                }
            )
    return _table(pd.DataFrame(rows))


def policy_table(ff: ForecastFacts) -> list[str]:
    k = ff.kept()
    rows = []
    for p in ("joint", "cap_only", "shift_only", "stacked"):
        row = {"Policy": POLICY_NAMES[p]}
        for mode in MODE_NAMES:
            m = k[(k["policy"] == p) & (k["mode"] == mode)]
            row[MODE_NAMES[mode]] = (
                _span(m["change"], _pct) + f" (misses ≤ {m['interactive_miss_pct'].max():.2f}%)"
                if len(m)
                else "-"
            )
        rows.append(row)
    return _table(pd.DataFrame(rows))


def accuracy_lines(ff: ForecastFacts, fc_cfg: dict) -> list[str]:
    a = ff.accuracy
    t = a[(a["kind"] == "traffic") & (a["metric"] == "wape")]
    t = t[t["site_id"] == t["site_id"].iloc[0]]  # traffic is the same trace at every site
    rows = []
    for s in SERIES_NAMES:
        row = {"Series": SERIES_NAMES[s]}
        for model in ("lightgbm", "seasonal_naive"):
            for lead in ("0-23 h", "24-47 h"):
                v = t[(t["series"] == s) & (t["model"] == model) & (t["lead"] == lead)]["value"]
                row[f"{model.replace('_', ' ')}, {lead}"] = (
                    f"{100 * v.iloc[0]:.0f}%" if len(v) else "-"
                )
        rows.append(row)
    L = [
        "Traffic: WAPE (sum of absolute errors / sum of actual values) over every decision hour"
        " of the week and every lead in the window. The trace is the same at every site.",
        "",
        *_table(pd.DataFrame(rows)),
        "",
    ]
    window = int(fc_cfg["rolling"]["window_hours"])
    margin = int(fc_cfg["weather"]["availability_margin_hours"])
    used = site_fc.lead_days(np.arange(window), margin)
    leads = f"{used.min()}-{used.max()}" if used.min() != used.max() else f"{used.min()}"
    w = a[(a["kind"] == "weather") & (a["metric"] == "mae")]
    rows = []
    for s in ff.sites:
        for var, unit in (("temp_c", "°C"), ("rh_pct", "% RH")):
            row = {
                "Site": ff.site_names.get(s, s),
                "Variable": var.replace("_c", "").replace("_pct", ""),
            }
            for d in (1, 2, 3, 7):
                v = w[(w["site_id"] == s) & (w["series"] == var) & (w["lead"] == f"day {d}")][
                    "value"
                ]
                row[f"Lead {d} d"] = f"{v.iloc[0]:.1f} {unit}" if len(v) else "-"
            rows.append(row)
    L += [
        "Weather: mean absolute error of the archived ECMWF IFS forecasts against the ERA5"
        " reanalysis used as the actual weather, over the analysis week and lookahead, by how"
        " many days before the valid hour the forecast was issued. The planner uses lead"
        f" {leads} days ({window} h window, {margin} h publication margin).",
        "",
        *_table(pd.DataFrame(rows)),
        "",
    ]
    rows = []
    for s in ff.sites:
        g = a[(a["site_id"] == s) & (a["lead"] == "all") & (a["metric"] == "wape")]
        c = g[g["series"] == "carbon_high"]["value"]
        k = g[g["series"] == "kappa"]["value"]
        rows.append(
            {
                "Site": ff.site_names.get(s, s),
                "Grid carbon (high bound), seasonal naive": f"{100 * c.iloc[0]:.1f}%"
                if len(c)
                else "-",
                "Planning cost per IT kWh": f"{100 * k.iloc[0]:.1f}%" if len(k) else "-",
            }
        )
    L += [
        "Grid carbon and the planner's resulting cost per IT kWh (weather + carbon forecasts,"
        " known tariff): WAPE.",
        "",
        *_table(pd.DataFrame(rows)),
    ]
    return L


def used_margin(ff: ForecastFacts) -> float | None:
    """The peak margin the real-forecast runs of the main table used (D63)."""
    s = ff.summary
    if "peak_margin" not in s.columns:
        return None
    v = s.loc[s["mode"].isin(REAL_MODES), "peak_margin"].dropna().unique()
    return float(v.max()) if len(v) else None


def margin_worst(ff: ForecastFacts) -> pd.DataFrame:
    """Per mode and margin: HeatShift's facility-energy change (range over sites), the share of
    the perfect-forecast saving it keeps (range), and the largest latency-miss share of HeatShift
    and of any planned policy at any site."""
    m = ff.margin
    if m is None or not len(m):
        return pd.DataFrame()
    s = ff.summary
    perfect = s[
        (s["mode"] == "perfect") & (s["policy"] == "joint") & (s["carbon_price_usd_per_t"] == 0)
    ].set_index("site_id")["facility_kwh_vs_baseline_pct"]
    rows = []
    for (mode, pm), g in m.groupby(["mode", "peak_margin"]):
        j = g[g["policy"] == "joint"]
        change = j["facility_kwh_vs_baseline_pct"]
        kept = change.to_numpy() / j["site_id"].map(perfect).to_numpy()
        planned = g[g["policy"].isin(PLANNED)]
        rows.append(
            {
                "mode": mode,
                "peak_margin": float(pm),
                "change": float(change.max()),  # least favourable site: the smallest saving
                "change_min": float(change.min()),
                "kept_min": float(np.nanmin(kept)),
                "kept_max": float(np.nanmax(kept)),
                "joint_miss": float(j["interactive_miss_pct"].max()),
                "miss": float(planned["interactive_miss_pct"].max()),
            }
        )
    return pd.DataFrame(rows).sort_values(["mode", "peak_margin"], ignore_index=True)


def margin_choice(worst: pd.DataFrame, mode: str) -> float | None:
    """The smallest margin in the sweep at which no planned policy at any site misses the
    latency target for 0.005% or more of interactive tokens (0.00% to two decimals)."""
    w = worst[(worst["mode"] == mode) & (worst["miss"] < ZERO_PCT)]
    return float(w["peak_margin"].min()) if len(w) else None


def _margin_pct(pm: float) -> str:
    return "0%" if pm == 0 else f"+{100 * pm:g}%"


def margin_table(ff: ForecastFacts) -> list[str]:
    worst = margin_worst(ff)
    used = used_margin(ff)
    modes = [m for m in REAL_MODES if m in set(worst["mode"])]
    rows = []
    for pm in sorted(worst["peak_margin"].unique()):
        label = _margin_pct(pm)
        row = {"Extra headroom": f"**{label}** (default)" if used == pm else label}
        for mode in modes:
            r = worst[(worst["mode"] == mode) & (worst["peak_margin"] == pm)]
            name = MODE_NAMES[mode].removeprefix("Real forecasts, ").removesuffix(" traffic")
            name = name[0].upper() + name[1:]
            if not len(r):
                row |= {f"{name}: energy": "-", f"{name}: kept": "-", f"{name}: misses": "-"}
                continue
            r = r.iloc[0]
            row |= {
                f"{name}: energy": _span([r["change_min"], r["change"]], _pct),
                f"{name}: kept": _span([r["kept_min"], r["kept_max"]], _share),
                f"{name}: misses": f"{r['joint_miss']:.2f}% / {r['miss']:.2f}%",
            }
        rows.append(row)
    return _table(pd.DataFrame(rows))


def margin_lines(ff: ForecastFacts) -> list[str]:
    worst = margin_worst(ff)
    if not len(worst):
        return ["Not run yet (`make forecast`)."]
    used = used_margin(ff)
    a = ff.accuracy
    peak = a[
        (a["kind"] == "traffic")
        & (a["metric"] == "wape")
        & (a["series"] == "int_peak")
        & (a["lead"] == "0-23 h")
    ]
    peak = peak[peak["site_id"] == peak["site_id"].iloc[0]] if len(peak) else peak
    wape = {
        r["model"]: f"{100 * r['value']:.0f}%" for _, r in peak.iterrows()
    }  # same trace at every site
    L = [
        "With real forecasts the planner keeps latency headroom for (1 + margin) x the forecast"
        " busiest 5 minutes of each hour: a safety margin for traffic forecasts that miss peaks"
        " (D63). The perfect-forecast modes use no margin. Each margin below is a full week of"
        " hourly re-planning at every site (default point, carbon price $0)."
        + (
            f" The busiest 5 minutes is the hardest series to forecast: WAPE"
            f" {wape.get('lightgbm', 'n/a')} with LightGBM and"
            f" {wape.get('seasonal_naive', 'n/a')} with the seasonal naive, 0-23 h ahead"
            " (Forecast accuracy, below)."
            if wape
            else ""
        ),
        "",
    ]
    for mode in REAL_MODES:
        w = worst[worst["mode"] == mode]
        if not len(w):
            continue
        r0 = w.iloc[0]
        choice = margin_choice(worst, mode)
        model = MODE_NAMES[mode].removeprefix("Real forecasts, ")
        head = (
            f"- **{model[0].upper() + model[1:]}:** with no margin, up to {r0['miss']:.2f}% of"
            " interactive tokens miss the latency target (worst planned policy and site)."
        )
        if choice is None:
            best = w.loc[w["miss"].idxmin()]
            L.append(
                head + f" No margin in the sweep brings that to 0.00%; the lowest is"
                f" {best['miss']:.2f}% at {_margin_pct(best['peak_margin'])}."
            )
            continue
        rc = w[w["peak_margin"] == choice].iloc[0]
        L.append(
            head + f" It first reaches 0.00% (every planned policy at every site, to two"
            f" decimals) at {_margin_pct(choice)} extra headroom, where HeatShift's facility-energy"
            f" change is {_span([rc['change_min'], rc['change']], _pct)} instead of"
            f" {_span([r0['change_min'], r0['change']], _pct)}: it keeps"
            f" {_span([rc['kept_min'], rc['kept_max']], _share)} of the perfect-forecast saving"
            f" instead of {_span([r0['kept_min'], r0['kept_max']], _share)}."
        )
    choice = margin_choice(worst, "rolling_lightgbm")
    if used is not None and choice is not None and np.isclose(used, choice):
        L.append(
            f"- **Default:** {_margin_pct(used)} (`peak_margin` in config/forecast.toml), the"
            " smallest margin in the sweep that brings misses to 0.00% with the LightGBM traffic"
            " forecast. Every real-forecast result in this section uses it."
        )
    elif used is not None:
        L.append(
            f"- **Default:** the real-forecast results in this section use {_margin_pct(used)},"
            " which is not the smallest margin that brings LightGBM's misses to 0.00%"
            + (f" ({_margin_pct(choice)})." if choice is not None else " (none in the sweep).")
        )
    L += [
        "- The margin is chosen on the same week it is evaluated on (in-sample) and from the"
        " margins in the table, so zero misses on another week are not guaranteed.",
        "",
    ]
    return L


def write_margin_figure(ff: ForecastFacts, out: Path) -> Path | None:
    worst = margin_worst(ff)
    if not len(worst):
        return None
    rows = ff.margin[ff.margin["policy"] == "joint"]
    return figures.peak_margin_sweep(
        worst, MODE_NAMES, used_margin(ff), common.stamp_text(rows), out
    )


def write_figure(ff: ForecastFacts, out: Path) -> Path:
    k = ff.kept()
    rows = ff.summary[ff.summary["policy"] == "joint"]
    return figures.forecast_modes(
        k[k["policy"] == "joint"], ff.site_names, MODE_NAMES, common.stamp_text(rows), out
    )


def section(
    ff: ForecastFacts | None, fig_rel: str, fc_cfg: dict, margin_fig_rel: str | None = None
) -> list[str]:
    if ff is None:
        return ["Not run yet (`make forecast`)."]
    used = used_margin(ff)
    carbon = sorted(ff.summary["carbon_price_usd_per_t"].unique())
    window = int(fc_cfg["rolling"]["window_hours"])
    hist = fc_cfg["traffic"]["history_start"]
    L = [
        "So far the planner knew the week's traffic and weather exactly. Here it re-plans every"
        f" hour over the next {window} hours with what it could have known at that hour:"
        " archived day-ahead weather forecasts (Open-Meteo Previous Runs, ECMWF IFS), the same"
        " hour of the latest observed day for grid carbon, the tariff for prices, and a traffic"
        f" forecast (LightGBM trained on the trace from {hist} up to the analysis week, or the"
        " same hour one week earlier). The baseline needs no forecast. Default point, as above."
        + (
            f" With real forecasts the planner keeps {_margin_pct(used)} extra latency headroom"
            " for the forecast busiest 5 minutes (safety margin, D63; chosen below)."
            if used
            else ""
        ),
        "",
        *headline(ff),
        "",
        f"![Forecasts]({fig_rel})",
        "",
        "### HeatShift at each site (carbon price $0)",
        "",
        *kept_table(ff, 0.0),
        "",
        "Kept = the change with this kind of planning / the change with a perfect forecast and"
        " one plan for the week. Planner's cost = electricity + water x stress weight (+ carbon"
        " x carbon price).",
        "",
        "### Every policy (facility energy against the baseline, carbon price $0, range over"
        " sites)",
        "",
        *policy_table(ff),
        "",
    ]
    if ff.margin is not None:
        L += [
            "### Safety margin for traffic peaks (D63)",
            "",
            *margin_lines(ff),
            *([f"![Safety margin]({margin_fig_rel})", ""] if margin_fig_rel else []),
            *margin_table(ff),
            "",
            "Energy: HeatShift's facility energy against the baseline (range over sites). Kept:"
            " share of HeatShift's perfect-forecast saving (one plan for the week). Misses:"
            " interactive tokens above the latency headroom, HeatShift / worst planned policy,"
            " worst site.",
            "",
        ]
    for cp in carbon:
        if cp == 0:
            continue
        L += [f"### HeatShift at a carbon price of ${cp:g}/t", "", *kept_table(ff, cp), ""]
        late = ff.summary[
            np.isclose(ff.summary["carbon_price_usd_per_t"], cp)
            & (ff.summary["batch_late_pct"] > 0.005)
        ]
        if len(late):
            parts = "; ".join(
                f"{POLICY_NAMES[r['policy']]} at {ff.site_names.get(r['site_id'], r['site_id'])}"
                f" ({MODE_NAMES[r['mode']].lower()}): {r['batch_late_pct']:.2f}%"
                for _, r in late.iterrows()
            )
            L += [f"Late batch work at this price: {parts}.", ""]
    L += ["### Forecast accuracy", "", *accuracy_lines(ff, fc_cfg), ""]
    return L


def readme_line(ff: ForecastFacts | None) -> list[str]:
    if ff is None:
        return []
    k = ff.kept()
    m = k[(k["policy"] == "joint") & (k["mode"] == "rolling_lightgbm")]
    if not len(m):
        return []
    miss = m["interactive_miss_pct"].max()
    used = used_margin(ff)
    text = (
        "- **Real forecasts.** Re-planned every hour with real day-ahead weather forecasts and a"
        " machine-learned traffic forecast"
        + (
            f", and with {_margin_pct(used)} spare capacity kept for traffic peaks the forecast"
            " misses,"
            if used
            else ","
        )
        + f" HeatShift keeps {_span(m['kept'], _share)} of the energy saving"
    )
    if miss >= ZERO_PCT:
        text += f", but {miss:.2f}% of urgent work then misses its response-time target"
    else:
        text += " and no urgent work misses its response-time target (to two decimals)"
    return [text + "."]
