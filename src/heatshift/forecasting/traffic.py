"""Traffic forecasts for the rolling planner (D55): LightGBM against a seasonal-naive baseline.

Five hourly series are forecast: interactive prompt and output tokens, batch prompt and output
tokens (the cohort arriving in the hour) and the busiest 5-minute step of interactive tokens
(times steps per hour, so it is on the hourly scale).

History: the trace's hours before the analysis week, cut into Monday-to-Sunday weeks, each
labelled with the same batch rule and share as the analysis week (engine.workload), scaled with
the analysis week's factor. The analysis week's own series come from the scenario's workload.

Forecast at decision hour tau for hour t = tau + L (L < window), using only hours before tau:

- seasonal naive: the same hour one week earlier, y[t - 168];
- LightGBM (one model per series, trained only on history, settings fixed in advance in
  config/forecast.toml): target log1p y[t]; features: hour of day and weekday of t, lead L,
  y[t - 168], y[t - 336], y[t - 24k] (the same hour on the latest day already seen), y[tau - 1],
  the mean of the last 24 h and the mean of the same 24 h a week earlier (all log1p).
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import pairwise

import lightgbm as lgb
import numpy as np
import pandas as pd

from heatshift.engine.workload import Workload, build_workload

SERIES = ("int_prompt", "int_output", "batch_prompt", "batch_output", "int_peak")
WEEK = 168


def hourly_series(w: Workload) -> pd.DataFrame:
    """The five series of a workload, one row per hour."""
    sph = w.steps_per_hour
    tokens = (w.interactive_prompt + w.interactive_output).reshape(w.n_hours, sph)
    return pd.DataFrame(
        {
            "int_prompt": w.per_hour(w.interactive_prompt),
            "int_output": w.per_hour(w.interactive_output),
            "batch_prompt": w.per_hour(w.batch_prompt),
            "batch_output": w.per_hour(w.batch_output),
            "int_peak": tokens.max(axis=1) * sph,
        },
        index=w.hours,
    )


def history_series(
    requests: pd.DataFrame,
    history_start: pd.Timestamp,
    analysis_start: pd.Timestamp,
    *,
    step_s: int,
    batch_share: float,
    labelling: str,
    seed: int,
    scale: float,
) -> pd.DataFrame:
    """Hourly series before the analysis week, labelled week by week (Monday to Sunday)."""
    history_start, analysis_start = pd.Timestamp(history_start), pd.Timestamp(analysis_start)
    if analysis_start.day_of_week != 0:
        raise ValueError("the analysis week must start on a Monday")
    bounds = [analysis_start]
    while bounds[0] > history_start:
        bounds.insert(0, max(history_start, bounds[0] - pd.Timedelta(days=7)))
    frames = []
    for k, (b0, b1) in enumerate(pairwise(bounds)):
        hours = int((b1 - b0) / pd.Timedelta(hours=1))
        w = build_workload(
            requests,
            start=b0,
            week_hours=hours,
            lookahead_hours=0,
            step_s=step_s,
            batch_share=batch_share,
            deadline_h=0,
            seed=seed + 1000 + k,
            labelling=labelling,
        )
        frames.append(hourly_series(w))
    return pd.concat(frames) * scale


@dataclass
class TrafficData:
    """History + analysis horizon as one hourly array per series; i0 = first analysis hour."""

    y: dict[str, np.ndarray]
    hours: pd.DatetimeIndex
    i0: int
    n_hours: int  # analysis horizon length (week + lookahead)

    @classmethod
    def build(cls, history: pd.DataFrame, analysis: pd.DataFrame) -> TrafficData:
        if history.index[-1] + pd.Timedelta(hours=1) != analysis.index[0]:
            raise ValueError("history must end where the analysis horizon starts")
        both = pd.concat([history, analysis])
        return cls(
            y={s: both[s].to_numpy(float) for s in SERIES},
            hours=pd.DatetimeIndex(both.index),
            i0=len(history),
            n_hours=len(analysis),
        )


def _at(v: np.ndarray, i: np.ndarray) -> np.ndarray:
    out = np.full(i.shape, np.nan)
    ok = (i >= 0) & (i < len(v))
    out[ok] = v[i[ok]]
    return out


def _window_mean(v: np.ndarray, end: np.ndarray, n: int) -> np.ndarray:
    """Mean of v[end - n : end] for each end (NaN if it starts before the data)."""
    c = np.concatenate([[0.0], np.cumsum(v)])
    ok = (end - n >= 0) & (end <= len(v))
    out = np.full(end.shape, np.nan)
    out[ok] = (c[end[ok]] - c[end[ok] - n]) / n
    return out


def features(
    v: np.ndarray, hours: pd.DatetimeIndex, tau: np.ndarray, lead: np.ndarray
) -> np.ndarray:
    """Feature rows for decision hours tau (absolute indices) and leads; only hours < tau used."""
    t = tau + lead
    lv = np.log1p(v)
    same_day = t - 24 * (lead // 24 + 1)
    ts = hours[np.clip(t, 0, len(hours) - 1)]
    cols = [
        ts.hour.to_numpy(),
        ts.day_of_week.to_numpy(),
        lead,
        _at(lv, t - WEEK),
        _at(lv, t - 2 * WEEK),
        _at(lv, same_day),
        _at(lv, tau - 1),
        np.log1p(_window_mean(v, tau, 24)),
        np.log1p(_window_mean(v, tau - WEEK, 24)),
    ]
    return np.column_stack(cols).astype(float)


FEATURE_NAMES = (
    "hour",
    "weekday",
    "lead",
    "lag_week",
    "lag_2weeks",
    "same_hour_latest_day",
    "last_hour",
    "mean_last_24h",
    "mean_last_24h_week_before",
)


def _pairs(taus: np.ndarray, window: int) -> tuple[np.ndarray, np.ndarray]:
    tau = np.repeat(taus, window)
    lead = np.tile(np.arange(window), len(taus))
    return tau, lead


def train_lightgbm(data: TrafficData, window: int, params: dict) -> dict[str, lgb.Booster]:
    """One model per series, trained only on targets before the analysis horizon."""
    taus = np.arange(WEEK + 24, data.i0)
    tau, lead = _pairs(taus, window)
    keep = tau + lead < data.i0
    tau, lead = tau[keep], lead[keep]
    p = dict(params)
    rounds = int(p.pop("n_estimators"))
    seed = int(p.pop("seed"))
    p |= {
        "objective": "regression",
        "seed": seed,
        "deterministic": True,
        "force_row_wise": True,
        "num_threads": 1,
        "verbosity": -1,
    }
    p["bagging_fraction"] = p.pop("subsample")
    p["bagging_freq"] = p.pop("subsample_freq")
    p["feature_fraction"] = p.pop("colsample_bytree")
    models = {}
    for s in SERIES:
        v = data.y[s]
        X = features(v, data.hours, tau, lead)
        target = np.log1p(v[tau + lead])
        ds = lgb.Dataset(X, label=target, feature_name=list(FEATURE_NAMES), free_raw_data=True)
        models[s] = lgb.train(p, ds, num_boost_round=rounds)
    return models


def forecast_matrices(
    data: TrafficData, window: int, model: str, models: dict | None = None
) -> dict[str, np.ndarray]:
    """(H, W) forecasts per series for every decision hour of the analysis horizon."""
    H = data.n_hours
    tau, lead = _pairs(data.i0 + np.arange(H), window)
    out = {}
    for s in SERIES:
        v = data.y[s]
        if model == "seasonal_naive":
            f = v[tau + lead - WEEK]
        elif model == "lightgbm":
            if models is None:
                raise ValueError("lightgbm forecasts need trained models")
            f = np.expm1(models[s].predict(features(v, data.hours, tau, lead)))
        else:
            raise ValueError(f"unknown traffic model {model!r}")
        f = np.where(tau + lead < data.i0 + H, np.clip(f, 0, None), 0.0)
        out[s] = f.reshape(H, window)
    return out


def actual_matrices(data: TrafficData, window: int) -> dict[str, np.ndarray]:
    """The truth arranged like forecast_matrices (zero past the horizon)."""
    H = data.n_hours
    tau, lead = _pairs(data.i0 + np.arange(H), window)
    t = tau + lead
    ok = t < data.i0 + H
    return {
        s: np.where(ok, data.y[s][np.clip(t, 0, len(data.y[s]) - 1)], 0.0).reshape(H, window)
        for s in SERIES
    }


def wape(forecast: np.ndarray, actual: np.ndarray) -> float:
    """Weighted absolute percentage error: sum |f - y| / sum |y|."""
    denom = np.abs(actual).sum()
    return float(np.abs(forecast - actual).sum() / denom) if denom > 0 else float("nan")
