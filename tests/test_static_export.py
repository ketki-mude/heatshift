"""Static export for the dashboard (D66): each file is the API's response to the request it stands
for, every label travels with it, and the committed copy in ui/public/data matches results/."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from heatshift.api import export
from heatshift.api.app import create_app
from heatshift.paths import REPO_ROOT

RESULTS = REPO_ROOT / "results"
pytestmark = pytest.mark.skipif(
    not (RESULTS / "summary.parquet").exists(), reason="results/ not built"
)


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    out = tmp_path_factory.mktemp("static") / "data"
    export.export(RESULTS, out)
    return out


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    return TestClient(create_app(RESULTS, ui_dir=tmp_path_factory.mktemp("no_ui")))


def test_numbers_and_run_ids_become_the_file_names_the_dashboard_asks_for():
    # The dashboard writes numbers with JavaScript's String() and run ids with safeName()
    # (ui/src/lib/api.ts); ui/src/lib/api.test.ts checks the same names on its side.
    assert [export.num(x) for x in (1.0, 0.8, 0.55, 0.3, 190)] == ["1", "0.8", "0.55", "0.3", "190"]
    assert export.safe("carbon_sweep:carbon_0:the_dalles:peak0.8:b0.3:placeholder_p0.4") == (
        "carbon_sweep_carbon_0_the_dalles_peak0.8_b0.3_placeholder_p0.4"
    )


def test_each_file_is_the_api_response_it_stands_for(exported, client):
    meta = client.get("/api/meta").json()
    run_ids = {r["run_id"] for r in client.get("/api/carbon-sweep").json()["rows"]}
    wanted = export.requests(meta, sorted(run_ids))
    on_disk = {p.relative_to(exported).as_posix() for p in exported.rglob("*") if p.is_file()}
    assert on_disk == set(wanted)
    for rel, (path, params) in wanted.items():
        served = client.get(path, params=params)
        assert served.status_code == 200, rel
        assert json.loads((exported / rel).read_bytes()) == served.json(), rel


def test_every_grid_point_and_sweep_run_is_exported(exported):
    meta = json.loads((exported / "meta.json").read_text())
    g = meta["grid"]
    grid = {p.name for p in (exported / "grid").iterdir()}
    assert len(grid) == len(g["sites"]) * len(g["peak_loads"]) * len(g["batch_shares"])
    sweep = json.loads((exported / "carbon-sweep.json").read_text())["rows"]
    hourly = {p.stem for p in (exported / "hourly").iterdir()}
    assert hourly == {export.safe(r["run_id"]) for r in sweep}
    assert (exported / "forecast.json").exists() == meta["forecast_available"]


def test_labels_travel_with_every_file(exported):
    for f in exported.rglob("*.json"):
        payload = json.loads(f.read_text())
        assert "labels" in payload, f.name
        if payload.get("rows") and all(r.get("simulated") for r in payload["rows"]):
            assert "simulated" in {lab["kind"] for lab in payload["labels"]}, f.name


def test_hourly_files_hold_only_the_policies_the_dashboard_draws(exported):
    for f in (exported / "hourly").iterdir():
        policies = {r["policy"] for r in json.loads(f.read_text())["rows"]}
        assert policies == set(export.HOURLY_POLICIES), f.name


def test_committed_static_data_matches_the_results(exported):
    diff = export.differences(exported, REPO_ROOT / export.DATA_REL)
    assert not diff, f"ui/public/data is out of date ({diff[:3]}): run `make ui-data` and commit it"


def test_export_refuses_to_delete_files_it_did_not_write(tmp_path):
    out = tmp_path / "data"
    out.mkdir()
    (out / "notes.txt").write_text("mine")
    with pytest.raises(RuntimeError, match="did not write"):
        export.export(RESULTS, out)
    assert (out / "notes.txt").exists()
