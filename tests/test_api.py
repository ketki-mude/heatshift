"""API (Phase 6) over the committed results: it serves the numbers unchanged, labels them from
their flags, refuses what was not simulated and leaks nothing. No result is checked for which
policy wins."""

from __future__ import annotations

import shutil

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from heatshift.api.app import create_app
from heatshift.paths import REPO_ROOT

RESULTS = REPO_ROOT / "results"
HAVE_RESULTS = (RESULTS / "summary.parquet").exists()
pytestmark = pytest.mark.skipif(not HAVE_RESULTS, reason="results/ not built")


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    no_ui = tmp_path_factory.mktemp("no_ui")
    return TestClient(create_app(RESULTS, ui_dir=no_ui))


@pytest.fixture(scope="module")
def summary():
    return pd.read_parquet(RESULTS / "summary.parquet")


def kinds(payload: dict) -> set[str]:
    return {lab["kind"] for lab in payload["labels"]}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_meta_lists_sites_policies_and_prices(client, summary):
    m = client.get("/api/meta").json()
    assert {s["site_id"] for s in m["sites"]} == set(summary["site_id"])
    assert set(m["policy_names"]) == set(summary["policy"])
    sweep = summary[summary["run_group"] == "carbon_sweep"]
    assert sorted(m["carbon_sweep_prices"]) == sorted(sweep["carbon_price_usd_per_t"].unique())


def test_labels_follow_the_flags(client, summary):
    m = client.get("/api/meta").json()
    assert ("simulated" in kinds(m)) == bool(summary["simulated"].all())
    assert ("provisional" in kinds(m)) == bool(summary["cap_results_provisional"].any())
    assert ("synthetic_labels" in kinds(m)) == bool(summary["batch_labels_are_synthetic"].any())


def test_a_measured_profile_drops_the_provisional_label(tmp_path):
    shutil.copytree(RESULTS, tmp_path / "results")
    p = tmp_path / "results" / "summary.parquet"
    s = pd.read_parquet(p)
    s["gpu_profile_is_synthetic"] = False
    s["cap_results_provisional"] = False
    s.to_parquet(p)
    c = TestClient(create_app(tmp_path / "results", ui_dir=tmp_path))
    r = c.get("/api/whatif", params={"site_id": "phoenix", "carbon_price": 0}).json()
    assert "provisional" not in kinds(r)
    assert "simulated" in kinds(r)


def test_whatif_serves_the_simulated_rows_unchanged(client, summary):
    sweep = summary[summary["run_group"] == "carbon_sweep"]
    for (site, price), rows in sweep.groupby(["site_id", "carbon_price_usd_per_t"]):
        r = client.get("/api/whatif", params={"site_id": site, "carbon_price": price})
        assert r.status_code == 200
        got = pd.DataFrame(r.json()["rows"]).set_index("policy")
        want = rows.set_index("policy")
        for col in ("facility_kwh", "water_l", "carbon_high_kg", "weighted_cost_usd"):
            assert np.allclose(got.loc[want.index, col], want[col], rtol=1e-9)


def test_whatif_refuses_prices_that_were_not_simulated(client):
    r = client.get("/api/whatif", params={"site_id": "phoenix", "carbon_price": 61.5})
    assert r.status_code == 404
    assert "not simulated" in r.json()["detail"]


def test_unknown_site_is_refused(client):
    assert (
        client.get("/api/whatif", params={"site_id": "mars", "carbon_price": 0}).status_code == 404
    )
    assert client.get("/api/summary", params={"site_id": "mars"}).status_code == 404


def test_summary_filters(client, summary):
    r = client.get("/api/summary", params={"run_group": "grid", "load": 0.8, "site_id": "phoenix"})
    rows = r.json()["rows"]
    assert rows and all(x["site_id"] == "phoenix" and np.isclose(x["load"], 0.8) for x in rows)
    want = summary[
        (summary["run_group"] == "grid")
        & np.isclose(summary["load"], 0.8)
        & (summary["site_id"] == "phoenix")
    ]
    assert len(rows) == len(want)


def test_default_is_one_run_per_site(client, summary):
    d = client.get("/api/default").json()
    df = pd.DataFrame(d["rows"])
    assert df.groupby("site_id")["run_id"].nunique().eq(1).all()
    assert set(df["site_id"]) == set(summary["site_id"])


def test_hourly_adds_up_to_the_summary(client, summary):
    run = summary[summary["run_group"] == "carbon_sweep"]["run_id"].iloc[0]
    rows = pd.DataFrame(client.get("/api/hourly", params={"run_id": run}).json()["rows"])
    want = summary[summary["run_id"] == run].set_index("policy")
    got = rows.groupby("policy")[["facility_kwh", "water_l"]].sum()
    assert np.allclose(got.loc[want.index, "facility_kwh"], want["facility_kwh"], rtol=1e-9)
    assert np.allclose(got.loc[want.index, "water_l"], want["water_l"], rtol=1e-9)


def test_hourly_hours_are_consecutive_from_the_week_start(client, summary):
    run = summary[summary["run_group"] == "grid"]["run_id"].iloc[0]
    rows = pd.DataFrame(client.get("/api/hourly", params={"run_id": run}).json()["rows"])
    for _, g in rows.groupby("policy"):
        assert list(g["hour"]) == list(range(len(g)))
        ts = pd.to_datetime(g["ts_local"])
        assert (ts.diff().dropna() == pd.Timedelta(hours=1)).all()
        assert g["in_week"].iloc[0] and not g["in_week"].iloc[-1]


def test_hourly_policy_filter_and_unknown_run(client, summary):
    run = summary["run_id"].iloc[0]
    r = client.get("/api/hourly", params={"run_id": run, "policy": ["baseline", "joint"]}).json()
    assert {x["policy"] for x in r["rows"]} == {"baseline", "joint"}
    assert client.get("/api/hourly", params={"run_id": "nope"}).status_code == 404


def test_forecast_kept_is_one_for_the_perfect_mode(client):
    f = client.get("/api/forecast")
    if f.status_code == 404:
        pytest.skip("no forecast results")
    kept = pd.DataFrame(f.json()["kept"])
    perfect = kept[(kept["mode"] == "perfect") & kept["kept"].notna()]
    assert np.allclose(perfect["kept"], 1.0)


def test_forecast_serves_the_peak_margin_of_the_real_forecast_runs(client):
    f = client.get("/api/forecast")
    if f.status_code == 404:
        pytest.skip("no forecast results")
    rows = pd.DataFrame(f.json()["rows"])
    real = rows[rows["mode"].isin(["rolling_lightgbm", "rolling_seasonal_naive"])]
    assert f.json()["peak_margin"] == pytest.approx(real["peak_margin"].max())
    perfect = rows[rows["mode"].isin(["perfect", "rolling_perfect"])]
    assert np.allclose(perfect["peak_margin"], 0.0)


def test_no_secrets_or_query_strings(client):
    text = client.get("/api/meta").text.lower()
    assert "api_key" not in text and "apikey" not in text
    for src in client.get("/api/meta").json()["sources"]:
        assert "?" not in (src["url"] or "")


def test_cors_only_for_configured_origins(monkeypatch, tmp_path):
    origin = "https://dashboard.example"
    plain = TestClient(create_app(RESULTS, ui_dir=tmp_path))
    r = plain.get("/api/health", headers={"Origin": origin})
    assert "access-control-allow-origin" not in r.headers
    monkeypatch.setenv("HEATSHIFT_CORS_ORIGINS", origin + "/")
    allowed = TestClient(create_app(RESULTS, ui_dir=tmp_path))
    r = allowed.get("/api/health", headers={"Origin": origin})
    assert r.headers["access-control-allow-origin"] == origin
    r = allowed.get("/api/health", headers={"Origin": "https://other.example"})
    assert "access-control-allow-origin" not in r.headers


def test_serves_a_built_dashboard(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>HeatShift</title>")
    c = TestClient(create_app(RESULTS, ui_dir=tmp_path))
    assert "HeatShift" in c.get("/").text
    assert c.get("/api/health").json()["status"] == "ok"


def test_without_a_dashboard_the_root_points_at_the_docs(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/api/docs"


def test_missing_results_say_how_to_build_them(tmp_path):
    with pytest.raises(FileNotFoundError, match="make benchmark"):
        create_app(tmp_path)
