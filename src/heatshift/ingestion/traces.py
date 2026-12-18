"""AI request traces: BurstGPT (main trace) and Azure LLM Inference Trace 2023 (token sizes).

BurstGPT timestamps are seconds from 00:00 on the trace's first day, in local time, with no
calendar date. HeatShift maps the trace onto a calendar so that weekdays and hours of day line
up (decision D8):

1. Infer the weekday of trace day 0 from the weekly pattern of *conversation* requests (human
   chat traffic dips at weekends; API traffic is dominated by bursts): the two consecutive
   weekday slots with the lowest median daily count are taken as Saturday and Sunday.
2. Choose the trace week that lands on the analysis week with a neutral rule that does not look
   at volume: the latest full Monday-Sunday week that still has `lookahead_hours` of complete
   trace after it. Earlier weeks remain available as history (Phase 5 forecasting).
3. aligned_local_time = (analysis_start - chosen_monday days) + timestamp. It is site-local
   wall-clock time; the engine converts it to UTC per site.

The alignment is an assumption, documented in data/README.md; token counts and offsets are real.
"""

from __future__ import annotations

import datetime as dt
import logging
import math

import duckdb
import pandas as pd

from heatshift.config import Window
from heatshift.ingestion.common import Context, SourceRecord, download, sha256_file
from heatshift.paths import raw_dir

log = logging.getLogger("heatshift.ingestion")

SECONDS_PER_DAY = 86_400
SATURDAY = 5  # datetime.weekday(): Monday = 0

REQUEST_COLUMNS = [
    "trace",
    "request_id",
    "t_offset_s",
    "aligned_local_time",
    "model",
    "log_type",
    "request_tokens",
    "response_tokens",
    "total_tokens",
    "failed",
    "source",
    "is_synthetic",
]


# ---------------------------------------------------------------- pure functions (unit-tested)


def infer_day0_weekday(daily_counts: pd.Series) -> int:
    """Weekday (Monday=0) of trace day 0, from daily request counts indexed by trace day.

    Takes the median count for each day-of-week slot (day % 7) and treats the two consecutive
    slots with the lowest combined median as Saturday and Sunday.
    """
    if daily_counts.index.min() < 0 or len(daily_counts) < 14:
        raise ValueError("need at least two weeks of daily counts indexed from day 0")
    slot = pd.Series(daily_counts.index % 7, index=daily_counts.index)
    medians = daily_counts.groupby(slot).median().reindex(range(7))
    if medians.isna().any():
        raise ValueError("every weekday slot needs data")
    pair_sums = [medians[k] + medians[(k + 1) % 7] for k in range(7)]
    saturday_slot = min(range(7), key=lambda k: pair_sums[k])
    return (SATURDAY - saturday_slot) % 7


def full_days(max_timestamp_s: float) -> int:
    """Number of complete days in a trace whose last request is at max_timestamp_s."""
    return int((max_timestamp_s + 1) // SECONDS_PER_DAY)


def select_analysis_monday(day0_weekday: int, n_full_days: int, lookahead_hours: int) -> int:
    """Trace day of the latest Monday whose full week plus lookahead fits in the complete days."""
    first_monday = (7 - day0_weekday) % 7
    lookahead_days = math.ceil(lookahead_hours / 24)
    candidates = range(first_monday, n_full_days, 7)
    fitting = [m for m in candidates if m + 7 + lookahead_days <= n_full_days]
    if not fitting:
        raise ValueError("trace too short for one full week plus lookahead")
    return fitting[-1]


def calendar_day0(analysis_start: dt.date, monday_trace_day: int, day0_weekday: int) -> dt.date:
    """Calendar date that trace day 0 maps to; checks the weekday is consistent."""
    if analysis_start.weekday() != 0:
        raise ValueError("analysis week must start on a Monday")
    day0 = analysis_start - dt.timedelta(days=monday_trace_day)
    if day0.weekday() != day0_weekday:
        raise AssertionError("alignment would break the weekday pattern")
    return day0


# ---------------------------------------------------------------------------- BurstGPT


def load_burstgpt_csv(path) -> pd.DataFrame:
    """Read the raw CSV with explicit types and snake_case names."""
    rel = duckdb.sql(
        """
        SELECT "Timestamp"::DOUBLE AS t_offset_s, "Model" AS model,
               "Request tokens"::BIGINT AS request_tokens,
               "Response tokens"::BIGINT AS response_tokens,
               "Total tokens"::BIGINT AS total_tokens, "Log Type" AS log_type
        FROM read_csv($path, header = true)
        ORDER BY t_offset_s
        """,
        params={"path": str(path)},
    )
    return rel.df()


def clean_burstgpt(raw: pd.DataFrame, day0: dt.date, source: str) -> pd.DataFrame:
    """Add ids, failure flags and calendar-aligned local times. Rows are never dropped."""
    df = raw.reset_index(drop=True).copy()
    bad_total = (df["request_tokens"] + df["response_tokens"] != df["total_tokens"]).sum()
    if bad_total:
        raise ValueError(f"{bad_total} BurstGPT rows where request + response != total tokens")
    df["trace"] = "burstgpt"
    df["request_id"] = range(len(df))
    df["aligned_local_time"] = pd.Timestamp(day0) + pd.to_timedelta(df["t_offset_s"], unit="s")
    # BurstGPT README: failed requests have Response tokens = 0.
    df["failed"] = (df["response_tokens"] == 0).astype("boolean")
    df["source"] = source
    df["is_synthetic"] = False
    return df[REQUEST_COLUMNS]


def build_burstgpt(ctx: Context, cfg: dict, window: Window) -> tuple[pd.DataFrame, dict]:
    c = cfg["burstgpt"]
    path = download(
        ctx.client, c["url"], raw_dir("burstgpt") / c["file"], sha256=c["sha256"], force=ctx.force
    )
    raw = load_burstgpt_csv(path)

    conversation = raw[raw["log_type"] == "Conversation log"]
    daily = conversation.groupby((conversation["t_offset_s"] // SECONDS_PER_DAY).astype(int)).size()
    n_full = full_days(raw["t_offset_s"].max())
    daily = daily[daily.index < n_full]
    day0_weekday = infer_day0_weekday(daily)
    monday = select_analysis_monday(day0_weekday, n_full, window.lookahead_hours)
    day0 = calendar_day0(window.analysis_start, monday, day0_weekday)

    df = clean_burstgpt(raw, day0, source=c["source"])
    alignment = {
        "day0_weekday": dt.date(2024, 1, 1 + day0_weekday).strftime("%A"),
        "trace_full_days": n_full,
        "analysis_monday_trace_day": monday,
        "trace_day0_calendar_date": day0.isoformat(),
        "trace_calendar_end": (
            day0 + dt.timedelta(days=int(raw["t_offset_s"].max() // 86_400))
        ).isoformat(),
    }
    log.info("BurstGPT alignment: %s", alignment)
    ctx.add_source(
        SourceRecord(
            dataset="requests",
            source=c["source"],
            title=c["title"],
            url=c["url"],
            licence=c["licence"],
            citation=c["citation"],
            sha256=sha256_file(path),
            note=(
                "Calendar alignment is an assumption: trace day 0 inferred to be a "
                f"{alignment['day0_weekday']}; trace day {monday} mapped to "
                f"{window.analysis_start.isoformat()} (latest full Mon-Sun week with "
                f"{window.lookahead_hours} h of trace after it). Times are site-local."
            ),
        )
    )
    return df, alignment


# ------------------------------------------------------------------------------- Azure


def clean_azure(raw: pd.DataFrame, trace: str, source: str) -> pd.DataFrame:
    """Azure LLM Inference Trace 2023 rows. Used for token sizes only, so not calendar-aligned."""
    ts = pd.to_datetime(raw["TIMESTAMP"], format="ISO8601")
    df = pd.DataFrame(
        {
            "trace": trace,
            "t_offset_s": (ts - ts.min()).dt.total_seconds(),
            "aligned_local_time": pd.Series(pd.NaT, index=raw.index, dtype="datetime64[us]"),
            "model": pd.Series(pd.NA, index=raw.index, dtype="string"),
            "log_type": pd.Series(pd.NA, index=raw.index, dtype="string"),
            "request_tokens": raw["ContextTokens"].astype("int64"),
            "response_tokens": raw["GeneratedTokens"].astype("int64"),
        }
    )
    df["total_tokens"] = df["request_tokens"] + df["response_tokens"]
    df = df.sort_values("t_offset_s", kind="stable").reset_index(drop=True)
    df["request_id"] = range(len(df))
    df["failed"] = pd.Series(pd.NA, index=df.index, dtype="boolean")  # not recorded in this trace
    df["source"] = source
    df["is_synthetic"] = False
    return df[REQUEST_COLUMNS]


def build_azure(ctx: Context, cfg: dict) -> pd.DataFrame:
    c = cfg["azure_llm_2023"]
    frames = []
    for trace, filename in c["files"].items():
        url = f"{c['raw_base']}/{c['commit']}/data/{filename}"
        path = download(ctx.client, url, raw_dir("azure_llm_2023") / filename, force=ctx.force)
        raw = pd.read_csv(path)
        expected = {"TIMESTAMP", "ContextTokens", "GeneratedTokens"}
        if not expected <= set(raw.columns):
            raise ValueError(f"{filename}: expected columns {expected}, got {list(raw.columns)}")
        source = f"{c['source']}:{trace}"
        frames.append(clean_azure(raw, trace=trace, source=source))
        ctx.add_source(
            SourceRecord(
                dataset="requests",
                source=source,
                title=c["title"],
                url=url,
                licence=c["licence"],
                citation=c["citation"],
                sha256=sha256_file(path),
                note="Used for request/response token sizes only; not aligned to the calendar.",
            )
        )
    return pd.concat(frames, ignore_index=True)


def build_requests(ctx: Context, cfg: dict, window: Window) -> tuple[pd.DataFrame, dict]:
    burst, alignment = build_burstgpt(ctx, cfg, window)
    azure = build_azure(ctx, cfg)
    df = pd.concat([burst, azure], ignore_index=True)
    df["aligned_local_time"] = df["aligned_local_time"].astype("datetime64[us]")
    return df, alignment
