"""GPU profiler: load generator, metrics, power-limit control and the full sweep, with fakes.

No GPU or vLLM server is needed: a fake GPU (NVML-like readings), a fake nvidia-smi and a fake
streaming vLLM server stand in. Tests check correctness (token counts, energy balance, limits
restored), not desired results.
"""

import asyncio
import json
import os
import signal
import subprocess
import threading
import time
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest

from heatshift import config
from heatshift.ingestion.validate import check_gpu_profile
from heatshift.profiler import gpu, loadgen, results, run_profile, server

MODEL = "Qwen/Qwen3-8B"


# ------------------------------------------------------------------------------ fakes


class FakeGpu:
    """Draws 90% of its power limit; the energy counter integrates that power over time."""

    def __init__(self, limit=400.0, lo=100.0, hi=400.0, default=400.0):
        self.limit, self.lo, self.hi, self.default = limit, lo, hi, default
        self._energy = 1000.0
        self._last = time.monotonic()
        self._lock = threading.Lock()
        self.ignore_set = False

    def _power(self):
        return 0.9 * self.limit

    def info(self):
        return gpu.GpuInfo(
            index=0, name="Fake A100-SXM4-80GB", driver_version="999.0",
            cuda_driver_version="13.0", nvml_version="13.999", memory_total_gb=85.0,
            min_limit_w=self.lo, max_limit_w=self.hi, default_limit_w=self.default,
            current_limit_w=self.limit, enforced_limit_w=self.limit, persistence_mode=True,
        )  # fmt: skip

    def current_limit_w(self):
        return self.limit

    def enforced_limit_w(self):
        return self.limit

    def sample(self):
        with self._lock:
            now = time.monotonic()
            self._energy += self._power() * (now - self._last)
            self._last = now
            energy = self._energy
        return {
            "power_w": self._power(), "energy_j": energy, "temp_c": 50.0,
            "sm_clock_mhz": 1400.0, "mem_clock_mhz": 1593.0, "gpu_util_pct": 90.0,
            "mem_util_pct": 50.0, "enforced_limit_w": self.limit, "sw_power_cap": True,
            "thermal_slowdown": False, "hw_slowdown": False,
        }  # fmt: skip

    def set_limit(self, watts):
        with self._lock:  # settle the energy counter at the old power first
            now = time.monotonic()
            self._energy += self._power() * (now - self._last)
            self._last = now
            if not self.ignore_set:
                self.limit = watts

    def compute_pids(self):
        return [4242]

    def close(self):
        pass


class FakeSmi:
    """Stands in for `[sudo -n] nvidia-smi -i 0 -pl W` and `sudo -n true`."""

    def __init__(self, fake_gpu, fail=False):
        self.gpu, self.fail, self.calls = fake_gpu, fail, []

    def __call__(self, cmd):
        self.calls.append(cmd)
        if cmd[-1] == "true":
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if self.fail:
            return subprocess.CompletedProcess(cmd, 4, "", "Insufficient Permissions")
        self.gpu.set_limit(float(cmd[cmd.index("-pl") + 1]))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    def set_watts(self):
        return [float(c[c.index("-pl") + 1]) for c in self.calls if "-pl" in c]


class FakeVllm:
    """Streams one token per chunk with cumulative usage, like vLLM with continuous_usage_stats.

    A stream counts as running while the client keeps reading it: a stream the client stopped
    reading (finished or cancelled) drops out after `stale_s`, as vLLM aborts it.
    """

    def __init__(self, token_delay=0.002, continuous_usage=True, fail=False, models=(MODEL,)):
        self.token_delay, self.continuous_usage, self.fail = token_delay, continuous_usage, fail
        self.models = list(models)
        self.stale_s = max(0.05, 10 * token_delay)
        self.streams: dict[int, float] = {}  # stream id -> last time a chunk was produced
        self.max_active = 0
        self.generated = 0
        self.prompted = 0
        self._next_id = 0
        self._lock = threading.Lock()

    @property
    def active(self):
        now = time.monotonic()
        with self._lock:
            return sum(now - t < self.stale_s for t in self.streams.values())

    def _touch(self, sid):
        with self._lock:
            self.streams[sid] = time.monotonic()
        self.max_active = max(self.max_active, self.active)

    async def handle(self, request):
        if request.url.path != "/v1/completions":
            return self.handle_sync(request)
        body = json.loads(await request.aread())
        if self.fail:
            return httpx.Response(500, json={"error": "boom"})
        n, prompt = body["max_tokens"], len(body["prompt"])
        assert body["ignore_eos"] and body["min_tokens"] == n
        assert body["stream_options"]["continuous_usage_stats"]

        with self._lock:
            sid, self._next_id = self._next_id, self._next_id + 1
            self.prompted += prompt
        self._touch(sid)

        async def stream():
            for i in range(1, n + 1):
                await asyncio.sleep(self.token_delay)
                with self._lock:
                    self.generated += 1
                self._touch(sid)
                usage = {"prompt_tokens": prompt, "completion_tokens": i}
                chunk = {"choices": [{"index": 0, "text": "x"}]}
                if self.continuous_usage:
                    chunk["usage"] = usage
                yield f"data: {json.dumps(chunk)}\n\n".encode()
            with self._lock:
                self.streams.pop(sid, None)
            final = {"choices": [], "usage": {"prompt_tokens": prompt, "completion_tokens": n}}
            yield f"data: {json.dumps(final)}\n\ndata: [DONE]\n\n".encode()

        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=stream())

    def handle_sync(self, request):
        path = request.url.path
        if path == "/version":
            return httpx.Response(200, json={"version": "0.35.0-fake"})
        if path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": m} for m in self.models]})
        if path == "/metrics":
            active = self.active
            with self._lock:
                text = (
                    "# HELP vllm:num_requests_running Number of requests running.\n"
                    f'vllm:num_requests_running{{model_name="{MODEL}"}} {active}\n'
                    f'vllm:num_requests_waiting{{model_name="{MODEL}"}} 0\n'
                    f'vllm:generation_tokens_total{{model_name="{MODEL}"}} {self.generated}\n'
                    f'vllm:prompt_tokens_total{{model_name="{MODEL}"}} {self.prompted}\n'
                )
            return httpx.Response(200, text=text)
        return httpx.Response(404)

    @property
    def async_transport(self):
        return httpx.MockTransport(self.handle)

    @property
    def sync_transport(self):
        return httpx.MockTransport(self.handle_sync)


WORKLOAD = loadgen.Workload(
    model=MODEL, prompt_tokens=16, output_tokens=8, token_id_low=1000, token_id_high=30000, seed=1
)


def run(fake, concurrency=2, max_tokens=8, duration=0.3):
    return loadgen.run_closed_loop(
        "http://vllm.test", WORKLOAD, concurrency, max_tokens, duration, fake.async_transport
    )


# -------------------------------------------------------------------------- load generator


def test_workload_body_forces_exact_lengths():
    body = WORKLOAD.body([1, 2, 3], 8)
    assert body["max_tokens"] == body["min_tokens"] == 8
    assert body["ignore_eos"] is True and body["stream"] is True
    assert body["stream_options"] == {"include_usage": True, "continuous_usage_stats": True}
    import random

    rng = random.Random(0)
    a, b = WORKLOAD.prompt(rng), WORKLOAD.prompt(rng)
    assert len(a) == 16 and a != b  # fresh prompt per request: no prefix-cache hits
    assert all(1000 <= t < 30000 for t in a + b)


@pytest.mark.parametrize("continuous_usage", [True, False])
def test_stream_completion_counts_every_token(continuous_usage):
    fake = FakeVllm(continuous_usage=continuous_usage)

    async def go():
        async with httpx.AsyncClient(base_url="http://t", transport=fake.async_transport) as c:
            rec = loadgen.RequestRecord(worker=0, seq=0, t_start=time.monotonic())
            return await loadgen.stream_completion(c, WORKLOAD.body([5] * 16, 8), rec)

    rec = asyncio.run(go())
    assert rec.prompt_tokens == 16 and rec.completion_tokens == 8
    assert rec.token_counts == list(range(1, 9))
    assert rec.t_start <= rec.t_first <= rec.token_times[-1] <= rec.t_end
    assert rec.token_times == sorted(rec.token_times)


def test_closed_loop_holds_the_batch_size():
    fake = FakeVllm(token_delay=0.003)
    records = run(fake, concurrency=4, duration=0.4)
    assert fake.max_active == 4
    assert len(records) > 4  # workers started new requests as old ones ended
    run_end = max(r.t_end or r.t_start for r in records)
    t0 = min(r.t_start for r in records) + 0.1
    assert loadgen.mean_in_flight(records, t0, t0 + 0.2, run_end) == pytest.approx(4, abs=0.3)
    # every token the server generated was received (cancelled requests included)
    assert sum(r.token_counts[-1] for r in records if r.token_counts) <= fake.generated


def test_closed_loop_stops_on_server_error():
    with pytest.raises(loadgen.ServerError):
        run(FakeVllm(fail=True))


def record(t_start, times, counts, prompt=100, t_end=None):
    r = loadgen.RequestRecord(worker=0, seq=0, t_start=t_start, prompt_tokens=prompt, t_end=t_end)
    r.token_times, r.token_counts = list(times), list(counts)
    r.t_first = times[0] if times else None
    r.completion_tokens = counts[-1] if counts else 0
    return r


def test_window_metrics_match_hand_counts():
    a = record(0.0, [1.0, 2.0, 3.0, 4.0], [1, 2, 3, 4], t_end=4.5)
    b = record(2.5, [3.5, 4.5, 5.5], [1, 3, 5], prompt=50)  # 2 tokens per chunk, cancelled
    records = [a, b]
    # tokens received in [2, 5]: a: 4 - 1 (count at t=2 is 2 -> 4-2=2); b: 3 - 0 = 3
    assert loadgen.output_tokens_in_window(records, 2.0, 5.0) == (4 - 2) + 3
    assert loadgen.prompt_tokens_in_window(records, 2.0, 5.0) == 50  # b's prefill ended at 3.5
    assert loadgen.ttfts(records, 2.0, 5.0) == pytest.approx([1.0])
    # a: chunks at 2,3,4 -> 2 s for 2 tokens; b: chunks 3.5,4.5 -> 1 s for 2 tokens
    assert sorted(loadgen.tpots(records, 2.0, 5.0)) == pytest.approx([0.5, 1.0])
    # in flight over [2, 5]: a from 2 to 4.5 (2.5 s), b from 2.5 to run end 6 (2.5 s)
    assert loadgen.mean_in_flight(records, 2.0, 5.0, run_end=6.0) == pytest.approx(5.0 / 3.0)


def test_quantile_and_median_handle_small_samples():
    assert np.isnan(loadgen.median([]))
    assert loadgen.quantile([2.0], 0.9) == 2.0
    assert loadgen.quantile([float(i) for i in range(1, 101)], 0.9) == pytest.approx(90.1)


# ------------------------------------------------------------------------- server metrics


def test_parse_prometheus_sums_label_sets_and_skips_comments():
    text = (
        "# HELP x help\n# TYPE x counter\n"
        'x{engine="0"} 3\nx{engine="1"} 4.5\ny 1e3\nz NaN\nbad line\n'
    )
    assert server.parse_prometheus(text) == {"x": 7.5, "y": 1000.0}


def test_server_window_metrics_interpolate_counters():
    m = pd.DataFrame(
        {"t": [0.0, 1.0, 2.0], "running": [4, 4, 4], "waiting": [0, 0, 0],
         "generation_tokens": [0.0, 100.0, 200.0], "prompt_tokens": [0.0, 0.0, 0.0]}
    )  # fmt: skip
    out = results.server_window_metrics(m, 0.5, 1.5)
    assert out["server_output_tokens_per_s"] == pytest.approx(100.0)
    assert out["server_running_mean"] == 4


# ------------------------------------------------------------------ power limit control


def make_limiter(fake_gpu, fail=False, sudo=True):
    smi = FakeSmi(fake_gpu, fail=fail)
    limiter = gpu.NvidiaSmiLimiter(fake_gpu, 0, sudo=sudo, runner=smi, verify_timeout_s=0.5)
    return limiter, smi


def test_limiter_command_uses_non_interactive_sudo():
    limiter, _ = make_limiter(FakeGpu())
    assert limiter.command(250) == ["sudo", "-n", "nvidia-smi", "-i", "0", "-pl", "250"]
    limiter.sudo = False
    assert limiter.command(250.5) == ["nvidia-smi", "-i", "0", "-pl", "250.5"]


def test_limiter_sets_and_verifies():
    g = FakeGpu()
    limiter, _ = make_limiter(g)
    limiter.set(200)
    assert g.limit == 200


def test_limiter_fails_loudly():
    limiter, _ = make_limiter(FakeGpu(), fail=True)
    with pytest.raises(RuntimeError, match="Insufficient Permissions"):
        limiter.set(200)
    g = FakeGpu()
    g.ignore_set = True
    limiter, _ = make_limiter(g)
    with pytest.raises(RuntimeError, match="reads 400"):
        limiter.set(200)


def test_guard_restores_after_normal_exit_and_errors(tmp_path):
    g = FakeGpu(limit=380)
    limiter, smi = make_limiter(g)
    state = tmp_path / "state.json"
    with gpu.power_limit_guard(limiter, g, state) as original:
        assert original == 380
        assert json.loads(state.read_text())["original_limit_w"] == 380
        limiter.set(150)
    assert g.limit == 380 and not state.exists()

    with pytest.raises(ZeroDivisionError), gpu.power_limit_guard(limiter, g, state):
        limiter.set(200)
        1 / 0  # noqa: B018
    assert g.limit == 380 and not state.exists()
    assert smi.set_watts() == [150, 380, 200, 380]


def test_guard_restores_after_sigterm(tmp_path):
    g = FakeGpu(limit=400)
    limiter, _ = make_limiter(g)
    with pytest.raises(gpu.ProfilerInterrupted), gpu.power_limit_guard(limiter, g, tmp_path / "s"):
        limiter.set(150)
        os.kill(os.getpid(), signal.SIGTERM)
        time.sleep(1)  # the signal handler raises before this ends
    assert g.limit == 400
    assert signal.getsignal(signal.SIGTERM) == signal.SIG_DFL


def test_guard_refuses_leftover_state_and_restore_uses_it(tmp_path):
    g = FakeGpu(limit=150)  # as if a killed run left the GPU capped
    limiter, _ = make_limiter(g)
    state = tmp_path / "state.json"
    gpu.write_state(state, 0, 400.0)
    with pytest.raises(RuntimeError, match="--restore"), gpu.power_limit_guard(limiter, g, state):
        pass
    assert gpu.restore_from_state(limiter, state) == 400.0
    assert g.limit == 400 and not state.exists()


# --------------------------------------------------------------------------- the sweep


def tiny_settings(tmp_path, caps=(300.0, 200.0), batches=(1, 2)):
    cfg = config.load("profile")
    args = run_profile.parse_args(["--model", MODEL, "--out", str(tmp_path / "runs")])
    s = run_profile.build_settings(cfg, args)
    s.caps_w, s.batch_sizes = list(caps), list(batches)
    s.workload = WORKLOAD
    s.base_url = "http://vllm.test"
    s.timing = {
        "idle_s": 0.15, "cap_settle_s": 0.0, "point_settle_max_s": 1.0,
        "mixed_warmup_s": 0.1, "mixed_measure_s": 0.3, "prefill_warmup_s": 0.05,
        "prefill_measure_s": 0.2, "gpu_sample_interval_s": 0.01, "metrics_interval_s": 0.02,
    }  # fmt: skip
    return s


def test_sweep_end_to_end_with_fakes(tmp_path):
    g = FakeGpu(limit=400)
    limiter, smi = make_limiter(g)
    fake = FakeVllm(token_delay=0.002)
    s = tiny_settings(tmp_path)
    run_dir = run_profile.sweep(
        s, g, limiter, fake.async_transport, fake.sync_transport, vllm_version="0.35.0-fake"
    )
    meta, frames = results.load_run(run_dir)
    assert meta["status"] == "complete"
    assert meta["model_revision"] == s.revision and meta["server"]["vllm_version"] == "0.35.0-fake"
    assert results.read_metadata(run_dir / "summary.parquet")["run_id"] == meta["run_id"]

    # the limit was set to each cap in order and restored at the end
    assert smi.set_watts() == [300, 200, 400]
    assert g.limit == 400 and not s.state_file.exists()

    summary = frames["summary"]
    assert len(summary) == 2 * 2 * 2  # caps x batches x kinds
    mixed = summary[summary["kind"] == "mixed"]
    # energy balance: the fake draws 0.9 x cap, so energy-based average power must match
    assert np.allclose(summary["avg_power_w"], 0.9 * summary["power_cap_w"], rtol=0.05)
    assert (summary["enforced_limit_w"] == summary["power_cap_w"]).all()
    # the closed loop held the batch size, and token counts are consistent with the server's
    assert np.allclose(mixed["mean_in_flight"], mixed["batch_size"], atol=0.35)
    assert (mixed["output_tokens"] > 0).all()
    assert np.allclose(mixed["output_tokens_per_s"], mixed["server_output_tokens_per_s"], rtol=0.25)
    assert meta["idle"]["idle_power_w"] == pytest.approx(0.9 * 400, rel=0.05)

    profile = frames["gpu_profile"]
    assert len(profile) == 4 and not profile["is_synthetic"].any()
    assert (profile["source"] == f"heatshift_profiler:{meta['run_id']}").all()
    assert check_gpu_profile(profile.assign(is_default=True)) == []
    for name in ("samples", "requests", "server_metrics"):
        assert not frames[name].empty


def test_sweep_restores_limit_and_saves_partial_run_on_failure(tmp_path):
    g = FakeGpu(limit=400)
    limiter, _ = make_limiter(g)
    s = tiny_settings(tmp_path, caps=(250.0,), batches=(1,))
    with pytest.raises(loadgen.ServerError):
        run_profile.sweep(
            s, g, limiter, FakeVllm(fail=True).async_transport, FakeVllm().sync_transport
        )
    assert g.limit == 400 and not s.state_file.exists()
    (run_dir,) = Path(s.out_root).iterdir()
    assert json.loads((run_dir / "metadata.json").read_text())["status"] == "failed"


def test_sweep_rejects_caps_outside_the_gpu_limits(tmp_path):
    g = FakeGpu(lo=100, hi=400)
    limiter, smi = make_limiter(g)
    with pytest.raises(ValueError, match="outside"):
        run_profile.sweep(tiny_settings(tmp_path, caps=(450.0,)), g, limiter)
    assert smi.calls == []


# ---------------------------------------------------------------------------- checks / CLI


def statuses(checks):
    return {c.name: c.status for c in checks}


def test_check_only_passes_with_a_healthy_setup(tmp_path):
    g = FakeGpu()
    limiter, smi = make_limiter(g)
    fake = FakeVllm()
    checks = run_profile.run_checks(
        tiny_settings(tmp_path), g, limiter, fake.sync_transport, fake.async_transport
    )
    assert "fail" not in statuses(checks).values(), checks
    assert smi.set_watts() == []  # nothing was changed


def test_check_only_catches_problems(tmp_path):
    g = FakeGpu(hi=250)
    limiter, _ = make_limiter(g, fail=False)
    fake = FakeVllm(models=["other/model"])
    st = statuses(run_profile.run_checks(tiny_settings(tmp_path), g, limiter, fake.sync_transport))
    assert st["caps in range"] == "fail"
    assert st["model served"] == "fail"


def test_check_only_fails_on_old_driver(tmp_path):
    g = FakeGpu()
    g.info = lambda: gpu.GpuInfo(**{**FakeGpu().info().as_dict(), "driver_version": "535.104.05"})
    limiter, _ = make_limiter(g)
    fake = FakeVllm()
    st = statuses(run_profile.run_checks(tiny_settings(tmp_path), g, limiter, fake.sync_transport))
    assert st["driver for the vLLM image"] == "fail"


def test_serve_command_pins_image_revision_and_model_flags(tmp_path):
    cfg = config.load("profile")
    args = run_profile.parse_args(["--model", "nvidia/NVIDIA-Nemotron-Nano-9B-v2"])
    s = run_profile.build_settings(cfg, args)
    cmd = run_profile.serve_command(s)
    image = f"vllm/vllm-openai@{cfg['server']['image_digest']}"
    assert cmd[cmd.index(image) + 1] == s.model  # positional model (image entrypoint: vllm serve)
    assert "--model" not in cmd
    assert cmd[cmd.index("--revision") + 1] == s.revision
    assert "--trust-remote-code" in cmd
    assert int(cmd[cmd.index("--max-num-seqs") + 1]) >= max(cfg["sweep"]["batch_sizes"])


def test_main_without_a_gpu_exits_with_a_message(monkeypatch, caplog):
    def no_gpu(index):
        raise RuntimeError("NVML Shared Library Not Found")

    monkeypatch.setattr(gpu, "NvmlBackend", no_gpu)
    assert run_profile.main(["--model", MODEL, "--check-only"]) == 2
    assert "runs only on a machine with an NVIDIA GPU" in caplog.text


def test_cli_requires_model_except_for_restore():
    with pytest.raises(SystemExit):
        run_profile.parse_args([])
    assert run_profile.parse_args(["--restore"]).restore


def test_profile_config_matches_gpu_placeholder_grid():
    prof, placeholder = config.load("profile"), config.load("gpu_placeholder")
    assert sorted(prof["sweep"]["caps_w"]) == sorted(placeholder["placeholder"]["caps_w"])
    assert prof["sweep"]["batch_sizes"] == placeholder["placeholder"]["batch_sizes"]
    w = prof["workload"]
    assert w["prompt_tokens"] == placeholder["placeholder"]["ref_prompt_tokens"]
    assert prof["server"]["max_model_len"] >= w["prompt_tokens"] + w["output_tokens"]


@pytest.mark.gpu
def test_nvml_backend_reads_a_real_gpu():
    pytest.importorskip("pynvml")
    try:
        backend = gpu.NvmlBackend(0)
    except Exception as exc:
        pytest.skip(f"no NVIDIA GPU: {exc!r}")
    try:
        info = backend.info()
        assert info.min_limit_w <= info.current_limit_w <= info.max_limit_w
        s = backend.sample()
        assert s["power_w"] > 0 and s["energy_j"] > 0
    finally:
        backend.close()
