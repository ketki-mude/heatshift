"""Checks on the real downloaded data. Skipped until `make data` has been run."""

import duckdb
import pandas as pd
import pytest

from heatshift import config
from heatshift.ingestion import validate
from heatshift.ingestion.database import TABLES, load_processed
from heatshift.paths import db_path, processed_dir

pytestmark = [
    pytest.mark.data,
    pytest.mark.skipif(
        not all((processed_dir() / f"{t}.parquet").exists() for t in TABLES)
        or not db_path().exists(),
        reason="processed data not found: run `make data`",
    ),
]


@pytest.fixture(scope="module")
def frames():
    return load_processed()


def test_all_validation_checks_pass(frames):
    assert validate.validate_all(frames, config.load_window()) == []


def test_burstgpt_row_counts_match_the_published_trace(frames):
    burst = frames["requests"].query("trace == 'burstgpt'")
    # BurstGPT README: BurstGPT_1.csv has 1429.7k lines; without failures 1404.3k.
    assert round(len(burst) / 100) == 14297
    assert round((~burst["failed"]).sum() / 100) == 14043


def test_alignment_is_consistent(frames):
    a = frames["trace_alignment"].iloc[0]
    window = config.load_window()
    day0 = pd.Timestamp(a["trace_day0_calendar_date"])
    assert day0.day_name() == a["day0_weekday"]
    monday = day0 + pd.Timedelta(days=int(a["analysis_monday_trace_day"]))
    assert monday == pd.Timestamp(window.analysis_start)


def test_every_table_has_provenance_and_sources_cover_it(frames):
    listed = set(frames["sources"]["source"])
    for name in ("requests", "weather", "prices", "carbon", "sites", "gpu_profile"):
        used = set(frames[name]["source"])
        assert used <= listed, f"{name}: sources {used - listed} not in the sources table"


def test_site_water_stress_basis_is_a_listed_source(frames):
    listed = set(frames["sources"]["source"])
    assert set(frames["sites"]["water_stress_basis"]) <= listed


def test_placeholder_profile_is_labelled(frames):
    profile = frames["gpu_profile"]
    assert profile["is_synthetic"].all()
    assert profile["source"].str.startswith("PLACEHOLDER").all()


def test_duckdb_tables_match_parquet(frames):
    with duckdb.connect(str(db_path()), read_only=True) as con:
        for name, df in frames.items():
            assert con.execute(f"SELECT count(*) FROM {name}").fetchone()[0] == len(df)
