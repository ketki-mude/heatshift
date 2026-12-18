"""Trace cleaning and calendar alignment."""

import datetime as dt

import pandas as pd
import pytest

from heatshift.ingestion import traces


def weekly_counts(day0_weekday: int, weeks: int = 3) -> pd.Series:
    """Daily counts with low weekends, for a trace whose day 0 is day0_weekday (Monday=0)."""
    counts = {}
    for day in range(7 * weeks):
        weekday = (day0_weekday + day) % 7
        counts[day] = 400 if weekday >= 5 else 1000 + 10 * weekday
    return pd.Series(counts)


@pytest.mark.parametrize("day0_weekday", range(7))
def test_infer_day0_weekday_recovers_every_start_day(day0_weekday):
    assert traces.infer_day0_weekday(weekly_counts(day0_weekday)) == day0_weekday


def test_infer_day0_weekday_ignores_a_single_burst():
    counts = weekly_counts(2)
    counts[10] = 1_000_000  # day 10 is a Saturday when day 0 is a Wednesday
    assert traces.infer_day0_weekday(counts) == 2


def test_infer_day0_weekday_needs_two_weeks():
    with pytest.raises(ValueError):
        traces.infer_day0_weekday(weekly_counts(2, weeks=1))


def test_full_days_counts_only_complete_days():
    assert traces.full_days(86_399) == 1  # last request at 23:59:59 of day 0
    assert traces.full_days(86_398) == 0
    assert traces.full_days(5_269_973) == 60


def test_select_analysis_monday_latest_week_with_lookahead():
    # day 0 = Wednesday -> Mondays are days 5, 12, ..., 54; 60 complete days.
    # Monday 54 + 7 days = day 61 > 60, so the latest fitting week starts on day 47.
    assert traces.select_analysis_monday(2, 60, lookahead_hours=24) == 47
    # With 62 complete days the week starting day 54 (+1 lookahead day = 62) fits.
    assert traces.select_analysis_monday(2, 62, lookahead_hours=24) == 54


def test_select_analysis_monday_too_short():
    with pytest.raises(ValueError):
        traces.select_analysis_monday(0, 7, lookahead_hours=24)


def test_calendar_day0_keeps_weekdays():
    day0 = traces.calendar_day0(dt.date(2024, 7, 15), 47, day0_weekday=2)
    assert day0 == dt.date(2024, 5, 29)
    assert day0.weekday() == 2


def test_calendar_day0_rejects_inconsistent_weekday():
    with pytest.raises(AssertionError):
        traces.calendar_day0(dt.date(2024, 7, 15), 47, day0_weekday=3)
    with pytest.raises(ValueError):
        traces.calendar_day0(dt.date(2024, 7, 16), 47, day0_weekday=2)  # not a Monday


def raw_burst(**overrides) -> pd.DataFrame:
    df = pd.DataFrame(
        {
            "t_offset_s": [5.0, 90_000.0, 90_001.0],
            "model": ["ChatGPT", "GPT-4", "ChatGPT"],
            "request_tokens": [100, 200, 50],
            "response_tokens": [20, 0, 5],
            "total_tokens": [120, 200, 55],
            "log_type": ["Conversation log", "API log", "API log"],
        }
    )
    return df.assign(**overrides)


def test_clean_burstgpt_flags_failures_and_aligns_times():
    df = traces.clean_burstgpt(raw_burst(), dt.date(2024, 5, 29), source="s")
    assert list(df.columns) == traces.REQUEST_COLUMNS
    assert df["failed"].tolist() == [False, True, False]  # response_tokens == 0
    assert df["request_id"].tolist() == [0, 1, 2]
    assert df["aligned_local_time"].iloc[0] == pd.Timestamp("2024-05-29 00:00:05")
    assert df["aligned_local_time"].iloc[1] == pd.Timestamp("2024-05-30 01:00:00")
    assert len(df) == 3  # rows are never dropped
    assert not df["is_synthetic"].any()


def test_clean_burstgpt_rejects_inconsistent_totals():
    with pytest.raises(ValueError):
        traces.clean_burstgpt(raw_burst(total_tokens=[1, 2, 3]), dt.date(2024, 5, 29), "s")


def test_clean_azure_offsets_and_tokens():
    raw = pd.DataFrame(
        {
            "TIMESTAMP": ["2023-11-16 18:15:46.6805900", "2023-11-16 18:15:50.1805900"],
            "ContextTokens": [374, 396],
            "GeneratedTokens": [44, 109],
        }
    )
    df = traces.clean_azure(raw, trace="azure_conv", source="s")
    assert df["t_offset_s"].tolist() == pytest.approx([0.0, 3.5])
    assert df["total_tokens"].tolist() == [418, 505]
    assert df["aligned_local_time"].isna().all()
    assert df["failed"].isna().all()
