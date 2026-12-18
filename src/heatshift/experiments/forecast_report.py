"""The Forecasts section of RESULTS.md and its README line (Phase 5), from results/forecast_*.

Every number and data-dependent sentence is computed here from forecast_summary.parquet and
forecast_accuracy.parquet.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from heatshift.experiments import figures
from heatshift.experiments.figures import POLICY_NAMES
from heatshift.forecasting import site as site_fc

MODE_NAMES = {
    "perfect": "Perfect forecast, one plan for the week",
    "rolling_perfect": "Perfect forecast, re-planned hourly",
    "rolling_lightgbm": "Real forecasts, LightGBM traffic",
    "rolling_seasonal_naive": "Real forecasts, seasonal-naive traffic",
}
SERIES_NAMES = {
    "int_prompt": "Interactive prompt tokens",
    "int_output": "Interactive output tokens",
    "int_peak": "Busiest 5 minutes of interactive tokens",
    "batch_prompt": "Batch prompt tokens (cohort)",
    "batch_output": "Batch output tokens (cohort)",
}
REAL_MODES = ("rolling_lightgbm", "rolling_seasonal_naive")
VARIABLE_NAMES = {"temp_c": "Temperature", "rh_pct": "Relative humidity"}


@dataclass
class ForecastFacts:
    summary: pd.DataFrame
    accuracy: pd.DataFrame
    site_names: dict[str, str]

    @property
    def sites(self) -> list[str]:
        return list(dict.fromkeys(self.summary["site_id"]))

    def kept(self, metric: str = "facility_kwh", carbon: float = 0.0) -> pd.DataFrame:
        """Per site, policy and mode: change vs baseline and share of the perfect saving kept."""
        s = self.summary[np.isclose(self.summary["carbon_price_usd_per_t"], carbon)]
        s = s[s["policy"] != "baseline"]
        col = f"{metric}_vs_baseline_pct"
        perfect = s[s["mode"] == "perfect"].set_index(["site_id", "policy"])[col]
        out = s[["site_id", "policy", "mode", col, "interactive_miss_pct", "batch_late_pct"]].copy()
        ref = out.set_index(["site_id", "policy"]).index.map(perfect)
        out["perfect"] = np.asarray(ref, dtype=float)
        out["kept"] = np.where(out["perfect"] < 0, out[col] / out["perfect"], np.nan)
        return out.rename(columns={col: "change"})


def load(results_dir: Path, site_names: dict[str, str]) -> ForecastFacts | None:
    s, a = results_dir / "forecast_summary.parquet", results_dir / "forecast_accuracy.parquet"
    if not (s.exists() and a.exists()):
        return None
    return ForecastFacts(pd.read_parquet(s), pd.read_parquet(a), site_names)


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


def write_figure(ff: ForecastFacts, out: Path) -> Path:
    k = ff.kept()
    rows = ff.summary[ff.summary["policy"] == "joint"]
    return figures.forecast_modes(
        k[k["policy"] == "joint"], ff.site_names, MODE_NAMES, figures.stamp_text(rows), out
    )


def section(ff: ForecastFacts | None, fig_rel: str, fc_cfg: dict) -> list[str]:
    if ff is None:
        return ["Not run yet (`make forecast`)."]
    carbon = sorted(ff.summary["carbon_price_usd_per_t"].unique())
    window = int(fc_cfg["rolling"]["window_hours"])
    hist = fc_cfg["traffic"]["history_start"]
    L = [
        "So far the planner knew the week's traffic and weather exactly. Here it re-plans every"
        f" hour over the next {window} hours with what it could have known at that hour:"
        " archived day-ahead weather forecasts (Open-Meteo Previous Runs, ECMWF IFS), the same"
        " hour of the latest observed day for grid carbon, the tariff for prices, and a traffic"
        f" forecast (LightGBM trained on the trace from {hist} up to the analysis week, or the"
        " same hour one week earlier). The baseline needs no forecast. Default point, as above.",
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
    text = (
        "- **Real forecasts.** Re-planned every hour with real day-ahead weather forecasts and a"
        f" machine-learned traffic forecast, HeatShift keeps {_span(m['kept'], _share)} of the"
        " energy saving"
    )
    if miss > 0.005:
        text += f", but {miss:.2f}% of urgent work then misses its response-time target"
    return [text + "."]
