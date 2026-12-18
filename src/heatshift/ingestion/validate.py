"""Data validation for the processed tables. Each check returns a list of problems (empty = ok).

Used at the end of `make data` and by the data tests (tests/test_data_validation.py).
"""

from __future__ import annotations

import pandas as pd

from heatshift import config
from heatshift.config import Window

TRACES = {"burstgpt", "azure_code", "azure_conv"}
HOURLY_TABLES = ("weather", "prices", "carbon")


def _provenance(df: pd.DataFrame, name: str) -> list[str]:
    problems = []
    for col in ("source", "is_synthetic"):
        if col not in df.columns:
            problems.append(f"{name}: missing provenance column {col!r}")
        elif df[col].isna().any():
            problems.append(f"{name}: null values in {col!r}")
    return problems


def _hourly_grid(df: pd.DataFrame, name: str) -> list[str]:
    problems = []
    if df.duplicated(["site_id", "ts_utc"]).any():
        problems.append(f"{name}: duplicate (site_id, ts_utc) rows")
    for site_id, g in df.groupby("site_id"):
        steps = g["ts_utc"].sort_values().diff().dropna()
        if not (steps == pd.Timedelta(hours=1)).all():
            problems.append(f"{name}: {site_id} is not a continuous hourly series")
    return problems


def _range(df: pd.DataFrame, name: str, col: str, lo: float, hi: float) -> list[str]:
    s = df[col]
    if s.isna().any():
        return [f"{name}: {int(s.isna().sum())} missing values in {col!r}"]
    bad = (s < lo) | (s > hi)
    return [f"{name}: {int(bad.sum())} values of {col!r} outside [{lo}, {hi}]"] if bad.any() else []


def check_requests(df: pd.DataFrame, window: Window) -> list[str]:
    p = _provenance(df, "requests")
    if not set(df["trace"]) <= TRACES:
        p.append(f"requests: unexpected traces {set(df['trace']) - TRACES}")
    if df.duplicated(["trace", "request_id"]).any():
        p.append("requests: duplicate (trace, request_id)")
    if (df["t_offset_s"] < 0).any():
        p.append("requests: negative t_offset_s")
    for col in ("request_tokens", "response_tokens", "total_tokens"):
        if (df[col] < 0).any():
            p.append(f"requests: negative {col}")
    if (df["request_tokens"] + df["response_tokens"] != df["total_tokens"]).any():
        p.append("requests: total_tokens != request_tokens + response_tokens")
    burst = df[df["trace"] == "burstgpt"]
    if burst["aligned_local_time"].isna().any():
        p.append("requests: BurstGPT rows without aligned_local_time")
    if df.loc[df["trace"] != "burstgpt", "aligned_local_time"].notna().any():
        p.append("requests: Azure rows must not be calendar-aligned")
    if not (burst["failed"] == (burst["response_tokens"] == 0)).all():
        p.append("requests: BurstGPT failed flag must equal response_tokens == 0")
    need_start = pd.Timestamp(window.analysis_start)
    need_end = pd.Timestamp(window.analysis_end) + pd.Timedelta(
        days=1, hours=window.lookahead_hours
    )
    if not burst.empty and (
        burst["aligned_local_time"].min() > need_start
        or burst["aligned_local_time"].max() < need_end - pd.Timedelta(hours=1)
    ):
        p.append("requests: aligned BurstGPT trace does not cover analysis week + lookahead")
    return p


def check_weather(df: pd.DataFrame) -> list[str]:
    p = _provenance(df, "weather") + _hourly_grid(df, "weather")
    p += _range(df, "weather", "temp_c", -50, 60)
    p += _range(df, "weather", "rh_pct", 0, 100)
    return p


def check_prices(df: pd.DataFrame) -> list[str]:
    p = _provenance(df, "prices") + _hourly_grid(df, "prices")
    p += _range(df, "prices", "price_usd_per_kwh", 0.001, 2.0)
    return p


def check_carbon(df: pd.DataFrame, max_imputed_share: float = 0.05) -> list[str]:
    p = _provenance(df, "carbon") + _hourly_grid(df, "carbon")
    p += _range(df, "carbon", "kg_co2_per_kwh_low", 0.0, 1.5)
    p += _range(df, "carbon", "kg_co2_per_kwh_high", 0.0, 1.5)
    if (df["kg_co2_per_kwh_high"] < df["kg_co2_per_kwh_low"] - 1e-12).any():
        p.append("carbon: kg_co2_per_kwh_high below kg_co2_per_kwh_low")
    share = df.groupby("site_id")["is_imputed"].mean()
    for site_id, s in share[share > max_imputed_share].items():
        p.append(f"carbon: {site_id} has {s:.1%} interpolated hours")
    return p


def check_sites(df: pd.DataFrame) -> list[str]:
    p = _provenance(df, "sites")
    if df["site_id"].duplicated().any():
        p.append("sites: duplicate site_id")
    p += _range(df, "sites", "latitude", -90, 90)
    p += _range(df, "sites", "longitude", -180, 180)
    p += _range(df, "sites", "water_price_usd_per_m3", 0.01, 50)
    p += _range(df, "sites", "aqueduct_bws_score", 0, 5)
    p += _range(df, "sites", "water_stress_score", 0, 5)
    return p


def check_gpu_profile(df: pd.DataFrame) -> list[str]:
    p = _provenance(df, "gpu_profile")
    placeholder = df["source"].str.startswith("PLACEHOLDER")
    if not df.loc[placeholder, "is_synthetic"].all():
        p.append("gpu_profile: placeholder rows must have is_synthetic = True")
    if df.duplicated(["profile_id", "model", "gpu", "power_cap_w", "batch_size"]).any():
        p.append("gpu_profile: duplicate (profile_id, model, gpu, power_cap_w, batch_size)")
    if df.loc[df["is_default"], "profile_id"].nunique() != 1:
        p.append("gpu_profile: exactly one profile_id must be the default")
    for col in ("prefill_tokens_per_s", "decode_tokens_per_s", "ttft_s", "tpot_s", "avg_power_w"):
        if not (df[col] > 0).all():
            p.append(f"gpu_profile: {col} must be positive")
    # Holds by construction for the placeholder only: measured serving interleaves prefill work.
    synth = df[df["is_synthetic"]]
    rel = (synth["tpot_s"] * synth["decode_tokens_per_s"] - synth["batch_size"]).abs()
    if (rel / synth["batch_size"] > 1e-6).any():
        p.append("gpu_profile: placeholder tpot_s * decode_tokens_per_s must equal batch_size")
    if (df["avg_power_w"] > df["power_cap_w"] * 1.05).any():
        p.append("gpu_profile: average power above the cap (+5%)")
    return p


def check_consistency(frames: dict[str, pd.DataFrame], window: Window) -> list[str]:
    """Hourly tables share sites and timestamps, and cover the configured window."""
    p = []
    sites = set(frames["sites"]["site_id"])
    for name in HOURLY_TABLES:
        df = frames[name]
        if set(df["site_id"]) != sites:
            p.append(f"{name}: sites {sorted(set(df['site_id']))} != sites table {sorted(sites)}")
        local = df.groupby("site_id")["ts_local"].agg(["min", "max"])
        if (local["min"] > pd.Timestamp(window.start)).any() or (
            local["max"] < pd.Timestamp(window.end) + pd.Timedelta(hours=23)
        ).any():
            p.append(f"{name}: does not cover {window.start}..{window.end} for every site")
    keys = [
        frames[n][["site_id", "ts_utc"]].sort_values(["site_id", "ts_utc"]) for n in HOURLY_TABLES
    ]
    for name, k in zip(HOURLY_TABLES[1:], keys[1:], strict=True):
        if not k.reset_index(drop=True).equals(keys[0].reset_index(drop=True)):
            p.append(f"{name}: hourly timestamps differ from weather")
    return p


def check_weather_forecast(
    df: pd.DataFrame, weather: pd.DataFrame, window: Window, required_leads: list[int]
) -> list[str]:
    """Forecast rows: unique, on the weather table's hours, complete where the planner needs them.

    Hours the planner uses (analysis week + lookahead) must have every required lead; other
    hours may be missing (reported in the sources note), but present values must be plausible.
    """
    name = "weather_forecast"
    p = _provenance(df, name)
    if df.duplicated(["site_id", "ts_utc", "lead_days"]).any():
        p.append(f"{name}: duplicate (site_id, ts_utc, lead_days) rows")
    if not set(required_leads) <= set(df["lead_days"]):
        p.append(f"{name}: missing lead days {sorted(set(required_leads) - set(df['lead_days']))}")
    keys = weather[["site_id", "ts_utc"]].drop_duplicates()
    for lead, g in df.groupby("lead_days"):
        got = g[["site_id", "ts_utc"]].merge(keys, how="outer", indicator=True)
        if (got["_merge"] != "both").any():
            p.append(f"{name}: lead {lead} hours differ from the weather table")
    start = pd.Timestamp(window.analysis_start)
    end = start + pd.Timedelta(days=window.analysis_days, hours=window.lookahead_hours)
    need = df[df["lead_days"].isin(required_leads)]
    need = need[(need["ts_local"] >= start) & (need["ts_local"] < end)]
    for col in ("temp_c", "rh_pct"):
        if need[col].isna().any():
            p.append(f"{name}: {int(need[col].isna().sum())} missing {col} in the analysis week")
    present = df.dropna(subset=["temp_c", "rh_pct"])
    p += _range(present, name, "temp_c", -50, 60)
    p += _range(present, name, "rh_pct", 0, 100)
    return p


def planner_lead_days() -> list[int]:
    """Lead days the rolling planner reads (config/forecast.toml: window and publication margin;
    the same rule as forecasting.site.lead_days, at most 7)."""
    fc = config.load("forecast")
    window, margin = fc["rolling"]["window_hours"], fc["weather"]["availability_margin_hours"]
    return sorted({min(7, (lead + margin) // 24 + 1) for lead in range(window)})


def validate_all(frames: dict[str, pd.DataFrame], window: Window) -> list[str]:
    return (
        check_requests(frames["requests"], window)
        + check_weather(frames["weather"])
        + check_weather_forecast(
            frames["weather_forecast"],
            frames["weather"],
            window,
            planner_lead_days(),
        )
        + check_prices(frames["prices"])
        + check_carbon(frames["carbon"])
        + check_sites(frames["sites"])
        + check_gpu_profile(frames["gpu_profile"])
        + check_consistency(frames, window)
    )
