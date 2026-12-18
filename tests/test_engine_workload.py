"""Workload: batch labels, per-step tokens, scaling, and the GPU model."""

import dataclasses

import numpy as np
import pandas as pd
import pytest

from heatshift import config
from heatshift.engine import gpu as gpu_mod
from heatshift.engine import workload as wl
from heatshift.ingestion.gpu_profile import placeholder_profile


def gpu_model(**kw):
    profile = placeholder_profile(config.load("gpu_placeholder"))
    args = {"ttft_target_s": 2.0, "tpot_target_s": 0.1, "host_busy_w": 267, "host_idle_w": 267}
    return gpu_mod.build_gpu_model(profile, **(args | kw))


def requests_frame(rows):
    return pd.DataFrame(
        rows, columns=["aligned_local_time", "log_type", "request_tokens", "response_tokens"]
    )


# ------------------------------------------------------------------------------ labels


@pytest.mark.parametrize("rule", ["burst_aware", "random"])
@pytest.mark.parametrize("share", [0.0, 0.3, 0.55])
def test_labels_never_exceed_the_share_and_stop_within_one_request(rule, share):
    rng = np.random.default_rng(1)
    n = 2000
    log_type = np.where(rng.random(n) < 0.7, wl.API, wl.CONVERSATION)
    tokens = rng.integers(1, 3000, n).astype(float)
    step = rng.integers(0, 50, n)
    labels = wl.label_batch(log_type, tokens, share, 7, step, rule)
    got = tokens[labels].sum()
    assert got <= share * tokens.sum() + 1e-9
    assert share * tokens.sum() - got < tokens.max()


def test_labels_take_api_requests_before_conversation_ones():
    log_type = np.array([wl.API] * 5 + [wl.CONVERSATION] * 5)
    tokens = np.full(10, 100.0)
    labels = wl.label_batch(log_type, tokens, 0.3, 0, np.zeros(10, int))
    assert labels[:5].sum() == 3 and not labels[5:].any()
    labels = wl.label_batch(log_type, tokens, 0.7, 0, np.zeros(10, int))
    assert labels[:5].all() and labels[5:].sum() == 2


def test_burst_aware_labels_take_the_burst_first():
    # step 0: one API request per step for 9 steps; step 9: a burst of 9 API requests
    step = np.r_[np.arange(9), np.full(9, 9)]
    log_type = np.full(18, wl.API)
    tokens = np.full(18, 100.0)
    labels = wl.label_batch(log_type, tokens, 8 / 18, 3, step, "burst_aware")
    assert labels.sum() == 8
    assert labels[9:].sum() == 8  # all from the burst; one request of the burst stays interactive


def test_burst_aware_needs_steps():
    with pytest.raises(ValueError, match="step"):
        wl.label_batch(np.array([wl.API]), np.array([1.0]), 0.5, 0, None, "burst_aware")


# ------------------------------------------------------------------------- the workload


def small_requests():
    start = pd.Timestamp("2024-07-15")
    rng = np.random.default_rng(4)
    n = 600
    t = start + pd.to_timedelta(rng.uniform(0, 48 * 3600, n), unit="s")
    log_type = np.where(rng.random(n) < 0.7, wl.API, wl.CONVERSATION)
    return requests_frame(
        list(zip(t, log_type, rng.integers(10, 2000, n), rng.integers(1, 500, n), strict=True))
    )


def build_small(**kw):
    args = dict(
        start=pd.Timestamp("2024-07-15"),
        week_hours=24,
        lookahead_hours=24,
        step_s=300,
        batch_share=0.3,
        deadline_h=24,
        seed=1,
    )
    return wl.build_workload(small_requests(), **(args | kw))


def test_workload_conserves_tokens_and_keeps_batch_inside_the_week():
    req = small_requests()
    w = build_small()
    t = pd.to_datetime(req["aligned_local_time"])
    week = t < pd.Timestamp("2024-07-16")
    week_tokens = (req.request_tokens + req.response_tokens)[week].sum()
    got = w.totals()
    assert sum(got.values()) == pytest.approx(week_tokens)
    assert not w.batch_prompt[w.n_week_steps :].any()
    assert w.batch_share <= 0.3 and w.batch_share == pytest.approx(
        (got["batch_prompt"] + got["batch_output"]) / week_tokens
    )
    # lookahead keeps only its interactive share: less than all its tokens
    look_tokens = (req.request_tokens + req.response_tokens)[~week].sum()
    look_kept = (
        w.interactive_prompt[w.n_week_steps :].sum() + w.interactive_output[w.n_week_steps :].sum()
    )
    assert look_kept < look_tokens


def test_workload_rejects_a_lookahead_shorter_than_the_deadline():
    with pytest.raises(ValueError, match="lookahead"):
        build_small(lookahead_hours=12)


def test_peak_scaling_puts_the_busiest_step_at_the_requested_headroom():
    g = gpu_model()
    w = wl.scale_load(build_small(), g, 4, 0.8, "peak", 0.85)
    assert wl.peak_interactive_utilisation(w, g, 4) == pytest.approx(0.8 * 0.85)
    assert w.load_basis == "peak" and w.load == 0.8


@pytest.mark.parametrize("load", [0.6, 1.0])
def test_headroom_load_at_peak_basis_never_exceeds_the_headroom(load):
    g = gpu_model()
    w = wl.scale_load(build_small(), g, 4, load, "peak", 0.85)
    h = wl.interactive_headroom_load(w, g, 4, 0.85)
    assert len(h) == w.n_week_steps
    assert h.max() == pytest.approx(load)
    assert not (h > 1 + 1e-9).any()


def test_headroom_load_scales_with_the_traffic():
    g = gpu_model()
    w = wl.scale_load(build_small(), g, 4, 1.0, "peak", 0.85)
    h = wl.interactive_headroom_load(w, g, 4, 0.85)
    w2 = dataclasses.replace(
        w, interactive_prompt=2 * w.interactive_prompt, interactive_output=2 * w.interactive_output
    )
    double = wl.interactive_headroom_load(w2, g, 4, 0.85)
    assert np.allclose(double, 2 * h)
    assert (double > 1 + 1e-9).any()


def test_average_scaling_hits_the_full_power_utilisation():
    g = gpu_model()
    w = wl.scale_load(build_small(), g, 4, 0.45, "average", 0.85)
    assert wl.full_power_utilisation(w, g, 4) == pytest.approx(0.45)


def test_scaling_multiplies_every_stream_by_one_factor():
    g = gpu_model()
    raw = build_small()
    w = wl.scale_load(raw, g, 4, 0.5, "peak", 0.85)
    for name in ("interactive_prompt", "interactive_output", "batch_prompt", "batch_output"):
        a, b = getattr(raw, name), getattr(w, name)
        assert np.allclose(b, a * w.scale)


# ---------------------------------------------------------------------------- GPU model


def test_interactive_mode_is_the_largest_batch_meeting_both_targets():
    g = gpu_model(tpot_target_s=0.03)
    for mode in g.interactive:
        if mode is not None:
            assert mode.tpot_s <= 0.03 and mode.ttft_s <= 2.0
    # placeholder at 400 W: batch 32 has TPOT 19.4 ms, batch 64 has 27.1 ms, 128 has 42.5 ms
    assert g.interactive[-1].batch_size == 64


def test_caps_that_cannot_meet_the_targets_are_not_allowed_for_interactive():
    g = gpu_model(tpot_target_s=0.0125)  # only batch 1 at high caps qualifies
    allowed = g.interactive_allowed
    assert allowed[-1] and not allowed[0]
    assert np.isnan(g.gpu_seconds(1000, 100, "interactive")[~allowed]).all()


def test_no_interactive_mode_at_the_highest_cap_is_an_error():
    with pytest.raises(ValueError, match="highest cap"):
        gpu_model(tpot_target_s=0.001)


def test_batch_mode_maximises_decode_throughput_and_time_adds_up():
    g = gpu_model()
    rates = g.rates("batch")
    assert (rates["batch_size"] == 128).all()
    gs = g.gpu_seconds(7500.0, 3000.0, "batch")
    assert gs == pytest.approx(7500 / rates["prefill_tps"] + 3000 / rates["decode_tps"])
    assert g.is_synthetic and g.source.startswith("PLACEHOLDER")
    assert g.idle_server_w == 75 + 267
