"""End-to-end scenarios on the real inputs: the same accounting rules, all five policies.

Skipped until `make data` has been run. Checks rules only, never which policy wins.
"""

import numpy as np
import pytest

from heatshift import config
from heatshift.engine import cooling, scenario
from heatshift.engine.policies import POLICIES
from heatshift.ingestion.database import TABLES
from heatshift.paths import db_path, processed_dir

pytestmark = [
    pytest.mark.data,
    pytest.mark.skipif(
        not all((processed_dir() / f"{t}.parquet").exists() for t in TABLES)
        or not db_path().exists(),
        reason="processed data not found: run `make data`",
    ),
]


@pytest.fixture(scope="module", params=["phoenix", "the_dalles", "singapore"])
def result(request):
    return scenario.run(scenario.Scenario(site_id=request.param, load=0.8, batch_share=0.30))


def test_every_policy_conserves_tokens_and_respects_capacity(result):
    w = result.workload
    for name in POLICIES:
        sim = result.sims[name]
        assert sim.interactive_arrived.sum() == pytest.approx(
            w.interactive_prompt.sum() + w.interactive_output.sum()
        )
        assert sim.interactive_served.sum() + sim.unserved_interactive == pytest.approx(
            sim.interactive_arrived.sum(), rel=1e-9
        )
        assert sim.batch_served.sum() + sim.unserved_batch == pytest.approx(
            sim.batch_arrived.sum(), rel=1e-9
        )
        assert (sim.busy_gpu_s <= sim.capacity_gpu_s * (1 + 1e-12)).all()


def test_every_policy_sees_the_same_week_of_tokens(result):
    s = result.summary
    assert s["total_tokens"].nunique() == 1 and s["output_tokens"].nunique() == 1
    assert len(s) == len(POLICIES)


def test_baseline_runs_at_the_highest_cap(result):
    sim = result.sims["baseline"]
    assert (sim.interactive_gpu_s[:, :-1] == 0).all() and (sim.batch_gpu_s[:, :-1] == 0).all()


def test_facility_energy_adds_up(result):
    hr = result.hourly
    parts = hr["it_kwh"] + hr["cooling_kwh"] + hr["distribution_kwh"]
    assert np.allclose(hr["facility_kwh"], parts)
    for name, rows in result.summary.set_index("policy").iterrows():
        assert rows["facility_kwh"] == pytest.approx(
            hr.loc[hr.policy == name, "facility_kwh"].sum()
        )


def test_hours_above_the_dew_point_limit_run_the_chiller(result):
    c = result.cooling
    limit = cooling.CoolingParams.from_config(config.load("cooling")).max_dew_point_c
    humid = c["dew_point_c"] > limit
    assert (c.loc[humid, "mode"] == "chiller").all()


def test_results_are_labelled_simulated_and_carry_their_provenance(result):
    s = result.summary
    assert s["simulated"].all() and s["batch_labels_are_synthetic"].all()
    assert (s["gpu_profile_is_synthetic"] == result.gpu.is_synthetic).all()
    if result.gpu.is_synthetic:
        assert s["gpu_profile_source"].str.startswith("PLACEHOLDER").all()


def test_a_dry_cooler_uses_no_water():
    r = scenario.run(
        scenario.Scenario(
            site_id="phoenix",
            load=0.8,
            batch_share=0.30,
            facility="dry_cooler",
            policies=("baseline", "joint"),
        )
    )
    assert (r.cooling["wue_l_per_kwh"] == 0).all()
    assert (r.summary["water_l"] == 0).all()
