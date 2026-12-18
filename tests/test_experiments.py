"""Benchmark and report: run construction, derived columns, labels and generated text.

The report tests read the committed results/ files and check that the generated text agrees
with the data and that labels follow the flags. They never check which policy wins.
"""

from __future__ import annotations

import dataclasses
import json
import shutil

import numpy as np
import pandas as pd
import pytest

from heatshift import config
from heatshift.engine.policies import POLICIES
from heatshift.experiments import benchmark, figures, report
from heatshift.paths import REPO_ROOT

RESULTS = REPO_ROOT / "results"
HAVE_RESULTS = (RESULTS / "summary.parquet").exists() and (RESULTS / "meta.json").exists()
needs_results = pytest.mark.skipif(not HAVE_RESULTS, reason="results/ not built")


# ------------------------------------------------------------------ benchmark


def test_build_runs_covers_the_config():
    cfg = config.load("benchmark")
    runs = benchmark.build_runs(cfg)
    g = cfg["grid"]
    n_grid = len(g["sites"]) * len(g["profiles"]) * len(g["peak_loads"]) * len(g["batch_shares"])
    n_sens = sum(len(s.get("sites", g["sites"])) for s in cfg["sensitivity"].values())
    n_sweep = len(cfg["carbon_sweep"]["prices"]) * len(g["sites"])
    assert len(runs) == n_grid + n_sens + n_sweep
    assert len({r.run_id for r in runs}) == len(runs)
    assert {r.group for r in runs} == set(benchmark.GROUPS)
    assert all(r.scenario.policies == POLICIES for r in runs)


def test_sensitivity_overrides_and_site_limits():
    cfg = config.load("benchmark")
    runs = benchmark.build_runs(cfg)
    d = cfg["default"]
    for name, s in cfg["sensitivity"].items():
        mine = [r for r in runs if r.group == "sensitivity" and r.name == name]
        assert {r.scenario.site_id for r in mine} == set(s.get("sites", cfg["grid"]["sites"]))
        for r in mine:
            for k, v in s.items():
                if k in benchmark.SCENARIO_KEYS:
                    assert getattr(r.scenario, k) == v
            if "load" not in s:
                assert r.scenario.load == d["peak_load"]
            assert r.scenario.batch_share == d["batch_share"]
            assert r.scenario.profile_id == d["profile"]


def test_unknown_sensitivity_key_is_rejected():
    cfg = config.load("benchmark")
    cfg["sensitivity"]["typo"] = {"label": "x", "decision": "D0", "max_dew_pint_c": 21}
    with pytest.raises(ValueError, match="unknown keys"):
        benchmark.build_runs(cfg)


@pytest.mark.parametrize(
    ("status", "ok"),
    [
        ("optimal", True),
        ("optimal_inaccurate", True),
        ("composed(optimal, optimal)", True),
        ("composed(optimal, infeasible)", False),
        ("infeasible", False),
        ("", False),
    ],
)
def test_planner_ok(status, ok):
    assert benchmark.planner_ok(status) is ok


def test_power_exponent_from_profile_id():
    assert benchmark.power_exponent("placeholder_p0.4") == 0.4
    assert benchmark.power_exponent("placeholder_p0.25") == 0.25
    assert np.isnan(benchmark.power_exponent("measured_abc"))


def test_add_changes_against_the_same_runs_baseline():
    rows = []
    for run, base in (("a", 100.0), ("b", 50.0)):
        for policy, factor in (("baseline", 1.0), ("joint", 0.9)):
            rows.append(
                {"run_id": run, "policy": policy}
                | {m: base * factor for m in benchmark.CHANGE_METRICS}
            )
    out = benchmark.add_changes(pd.DataFrame(rows))
    for m in benchmark.CHANGE_METRICS:
        col = f"{m}_vs_baseline_pct"
        assert np.allclose(out.loc[out["policy"] == "baseline", col], 0.0)
        assert np.allclose(out.loc[out["policy"] == "joint", col], -10.0)


# ------------------------------------------------------------------ report text


@pytest.mark.parametrize(
    ("v", "s"), [(-8.64, "-8.6%"), (2.7, "+2.7%"), (-0.04, "0.0%"), (0.0, "0.0%")]
)
def test_pct_never_shows_negative_zero(v, s):
    assert report.pct(v) == s


def test_replace_between_markers_keeps_the_rest():
    text = f"top\n{report.README_START}\nold\n{report.README_END}\nbottom\n"
    out = report.replace_between_markers(text, f"{report.README_START}\nnew\n{report.README_END}")
    assert out == f"top\n{report.README_START}\nnew\n{report.README_END}\nbottom\n"
    with pytest.raises(ValueError):
        report.replace_between_markers("no markers", "x")
    with pytest.raises(ValueError):
        report.replace_between_markers(text + text, "x")


def test_stamp_follows_flags():
    rows = pd.DataFrame(
        {
            "simulated": [True],
            "cap_results_provisional": [True],
            "gpu_profile_is_synthetic": [True],
            "profile_id": ["placeholder_p0.4"],
            "batch_labels_are_synthetic": [False],
        }
    )
    assert "PROVISIONAL" in figures.stamp_text(rows)
    assert "SIMULATED" in figures.stamp_text(rows)
    measured = rows.assign(cap_results_provisional=False, gpu_profile_is_synthetic=False)
    assert "PROVISIONAL" not in figures.stamp_text(measured)


@pytest.fixture(scope="module")
def facts():
    if not HAVE_RESULTS:
        pytest.skip("results/ not built")
    return report.load(RESULTS)


def _with_savings(f, joint: float, timing: float, caps: float):
    rows = [
        {"site_id": s, "policy": p, "facility_kwh_vs_baseline_pct": v}
        for s in f.sites
        for p, v in (("joint", joint), ("shift_only", timing), ("cap_only", caps))
    ]
    return dataclasses.replace(f, default=pd.DataFrame(rows))


@pytest.mark.parametrize(
    ("timing", "expect"),
    [
        (-1.0, "Most of the energy saving comes from power caps"),
        (-8.0, "Most of the energy saving comes from timing"),
        (-5.0, "partly from power caps"),
    ],
)
def test_caps_statement_is_chosen_by_the_numbers(facts, timing, expect):
    f = _with_savings(facts, joint=-10.0, timing=timing, caps=-6.0)
    assert expect in report.caps_statement(f)


def test_labels_follow_the_flags(facts):
    text = "\n".join(report.label_block(facts))
    assert ("PROVISIONAL" in text) == facts.provisional
    assert ("SIMULATED" in text) == facts.simulated
    measured = dataclasses.replace(facts, provisional=False)
    assert "PROVISIONAL" not in "\n".join(report.label_block(measured))


@needs_results
def test_readme_table_matches_the_data(facts):
    block = report.readme_block(facts)
    assert block.startswith(report.README_START) and block.endswith(report.README_END)
    for s in facts.sites:
        row = next(
            line for line in block.splitlines() if line.startswith(f"| {facts.site_names[s]} |")
        )
        cells = [c.strip() for c in row.strip("|").split("|")]
        assert cells[1] == report.pct(facts.at(s, "joint", "facility_kwh_vs_baseline_pct"))
        assert cells[2] == report.pct(facts.at(s, "joint", "water_l_vs_baseline_pct"))
        assert cells[3] == report.pct(facts.at(s, "joint", "bill_usd_vs_baseline_pct"))


@needs_results
def test_readme_on_disk_is_the_generated_block(facts):
    readme = (REPO_ROOT / "README.md").read_text()
    i = readme.index(report.README_START)
    j = readme.index(report.README_END) + len(report.README_END)
    from heatshift.experiments import forecast_report as fr

    extra = fr.readme_line(fr.load(RESULTS, facts.site_names))
    assert readme[i:j] == report.readme_block(facts, extra)


@needs_results
def test_build_writes_every_output(tmp_path):
    res = tmp_path / "results"
    res.mkdir()
    for name in ("summary.parquet", "hourly.parquet", "meta.json"):
        shutil.copy(RESULTS / name, res / name)
    (tmp_path / "README.md").write_text(f"x\n{report.README_START}\n{report.README_END}\ny\n")
    report.build(res, repo_root=tmp_path)
    assert (tmp_path / "RESULTS.md").read_text().startswith("# HeatShift results")
    readme = (tmp_path / "README.md").read_text()
    assert readme.startswith("x\n") and readme.endswith("\ny\n")
    pngs = {p.name for p in (res / "figures").glob("*.png")}
    assert {"savings_default.png", "exponent_sweep.png", "carbon_price.png"} <= pngs


# ------------------------------------------------------------------ committed results


@pytest.fixture(scope="module")
def summary():
    if not HAVE_RESULTS:
        pytest.skip("results/ not built")
    return pd.read_parquet(RESULTS / "summary.parquet")


def test_every_run_has_every_policy_once(summary):
    counts = summary.groupby("run_id")["policy"].apply(sorted)
    assert all(c == sorted(POLICIES) for c in counts)


def test_energy_balance_in_results(summary):
    parts = summary["it_kwh"] + summary["cooling_kwh"] + summary["distribution_kwh"]
    assert np.allclose(summary["facility_kwh"], parts, rtol=1e-9)


def test_baseline_changes_are_zero_and_flags_present(summary):
    base = summary[summary["policy"] == "baseline"]
    assert np.allclose(base["facility_kwh_vs_baseline_pct"], 0.0)
    assert summary["simulated"].all()
    assert (summary["cap_results_provisional"] == summary["gpu_profile_is_synthetic"]).all()


def test_results_carry_no_request_urls():
    if not HAVE_RESULTS:
        pytest.skip("results/ not built")
    text = (RESULTS / "meta.json").read_text()
    assert "api_key" not in text.lower()
    for src in json.loads(text)["sources"]:
        assert "?" not in (src["url"] or "")


# ------------------------------------------------------------------ forecasts (Phase 5)

from heatshift.experiments import forecast_report  # noqa: E402

HAVE_FORECASTS = (RESULTS / "forecast_summary.parquet").exists()


@pytest.fixture(scope="module")
def ffacts(facts):
    if not HAVE_FORECASTS:
        pytest.skip("forecast results not built")
    return forecast_report.load(RESULTS, facts.site_names)


def test_perfect_mode_keeps_all_of_its_own_saving(ffacts):
    k = ffacts.kept()
    assert np.allclose(k.loc[k["mode"] == "perfect", "kept"].dropna(), 1.0)


def test_kept_is_change_over_perfect_change(ffacts):
    k = ffacts.kept()
    ok = k["perfect"] < 0
    assert np.allclose(k.loc[ok, "kept"], k.loc[ok, "change"] / k.loc[ok, "perfect"])


def test_forecast_headline_mentions_misses_only_when_there_are_some(ffacts):
    text = "\n".join(forecast_report.headline(ffacts))
    k = ffacts.kept()
    real = k[(k["policy"] == "joint") & k["mode"].isin(forecast_report.REAL_MODES)]
    assert ("miss the latency target" in text) == bool((real["interactive_miss_pct"] > 0.005).any())
    clean = dataclasses.replace(
        ffacts, summary=ffacts.summary.assign(interactive_miss_pct=0.0, batch_late_pct=0.0)
    )
    assert "miss the latency target" not in "\n".join(forecast_report.headline(clean))


def test_every_forecast_run_compares_with_the_same_baseline(ffacts):
    s = ffacts.summary
    base = s[s["policy"] == "baseline"]
    cols = ["facility_kwh", "water_l", "bill_usd"]
    for (_site, _cp), g in base.groupby(["site_id", "carbon_price_usd_per_t"]):
        assert np.allclose(g[cols].to_numpy(), g[cols].iloc[0].to_numpy())


def test_forecast_results_balance_energy(ffacts):
    s = ffacts.summary
    assert np.allclose(s["facility_kwh"], s["it_kwh"] + s["cooling_kwh"] + s["distribution_kwh"])
