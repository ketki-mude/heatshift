"""GPU power-cap x batch-size sweep against a running vLLM server (Phase 2).

    python -m heatshift.profiler.run_profile --model Qwen/Qwen3-8B --check-only
    python -m heatshift.profiler.run_profile --model Qwen/Qwen3-8B
    python -m heatshift.profiler.run_profile --model Qwen/Qwen3-8B --print-serve-command
    python -m heatshift.profiler.run_profile --restore

Runs on the GPU host (not in the container). vLLM must already be serving the model (see
`--print-serve-command` and docs/profiling.md). For each power cap, highest first, and each batch
size, two points are measured: `prefill` (max_tokens = 1) and `mixed` (prompt + full output,
as in serving). The original power limit is always restored, also after errors and signals.

Settings: config/profile.toml; command-line options override them.
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import re
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import pandas as pd

from heatshift import __version__, config
from heatshift.paths import REPO_ROOT
from heatshift.profiler import gpu, loadgen, results, server

log = logging.getLogger("heatshift.profiler")


@dataclass
class Settings:
    model: str
    revision: str
    precision: str
    base_url: str
    gpu_index: int
    caps_w: list[float]
    batch_sizes: list[int]
    workload: loadgen.Workload
    timing: dict
    metric_names: dict[str, str]
    out_root: Path
    server_cfg: dict
    model_args: list[str] = field(default_factory=list)

    @property
    def state_file(self) -> Path:
        return self.out_root / f".power_limit_state_gpu{self.gpu_index}.json"


def find_model(cfg: dict, name: str) -> dict:
    for m in cfg["models"]:
        if m["name"] == name:
            return m
    names = ", ".join(m["name"] for m in cfg["models"])
    raise SystemExit(f"model {name!r} is not in config/profile.toml (known: {names})")


def build_settings(cfg: dict, args: argparse.Namespace) -> Settings:
    m = find_model(cfg, args.model)
    s, w = cfg["server"], cfg["workload"]
    out = Path(args.out or cfg["output"]["dir"])
    return Settings(
        model=m["name"],
        revision=m["revision"],
        precision=m["precision"],
        base_url=args.base_url or f"http://{s['host']}:{s['port']}",
        gpu_index=args.gpu_index,
        caps_w=[float(c) for c in (args.caps or cfg["sweep"]["caps_w"])],
        batch_sizes=[int(b) for b in (args.batches or cfg["sweep"]["batch_sizes"])],
        workload=loadgen.Workload(
            model=m["name"],
            prompt_tokens=int(w["prompt_tokens"]),
            output_tokens=int(w["output_tokens"]),
            token_id_low=int(w["token_id_low"]),
            token_id_high=int(w["token_id_high"]),
            seed=int(w["seed"]),
            timeout_s=float(w["request_timeout_s"]),
        ),
        timing=dict(cfg["timing"]),
        metric_names=dict(cfg["metrics"]),
        out_root=out if out.is_absolute() else REPO_ROOT / out,
        server_cfg=dict(s),
        model_args=list(m.get("extra_args", [])),
    )


def serve_command(settings: Settings) -> list[str]:
    """The `docker run` command that starts vLLM for this model (decision D16).

    The image's entrypoint is `vllm serve`; the model is passed positionally (`--model` is
    deprecated in v0.35.0). Prefix caching is turned off so results never depend on cache hits
    (the random prompts avoid them anyway).
    """
    s = settings.server_cfg
    image = f"{s['image'].split(':')[0]}@{s['image_digest']}"
    return [
        "docker", "run", "--rm", "--gpus", f"device={settings.gpu_index}", "--ipc=host",
        "-p", f"{s['host']}:{s['port']}:8000",
        "-v", "$HOME/.cache/huggingface:/root/.cache/huggingface",
        "--name", "heatshift-vllm",
        image,
        settings.model,
        "--revision", settings.revision,
        "--dtype", s["dtype"],
        "--max-num-seqs", str(s["max_num_seqs"]),
        "--max-model-len", str(s["max_model_len"]),
        "--gpu-memory-utilization", str(s["gpu_memory_utilization"]),
        "--disable-prefix-caching",
        "--disable-uvicorn-access-log",
        *settings.model_args,
    ]  # fmt: skip


def git_commit() -> str | None:
    try:
        out = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        )
        dirty = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "status", "--porcelain", "--untracked-files=no"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        return out.stdout.strip() + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return None


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-")


# ------------------------------------------------------------------------------ checks


@dataclass
class Check:
    name: str
    status: str  # "ok", "warn" or "fail"
    detail: str


def run_checks(
    settings: Settings,
    backend: gpu.GpuBackend,
    limiter: gpu.NvidiaSmiLimiter,
    transport: httpx.BaseTransport | None = None,
    async_transport: httpx.AsyncBaseTransport | None = None,
) -> list[Check]:
    """Everything a sweep needs, without changing the power limit."""
    checks: list[Check] = []
    add = lambda name, ok, detail, warn=False: checks.append(  # noqa: E731
        Check(name, "ok" if ok else ("warn" if warn else "fail"), detail)
    )
    info = backend.info()
    add("gpu", True, f"{info.name}, driver {info.driver_version}, CUDA {info.cuda_driver_version}")
    need = int(settings.server_cfg["min_driver_major"])
    major = int(info.driver_version.split(".")[0])
    add("driver for the vLLM image", major >= need, f"driver {major} (image needs >= {need})")
    add(
        "power limits",
        True,
        f"min {info.min_limit_w:g} W, max {info.max_limit_w:g} W, default "
        f"{info.default_limit_w:g} W, current {info.current_limit_w:g} W",
    )
    bad = [c for c in settings.caps_w if not info.min_limit_w <= c <= info.max_limit_w]
    add("caps in range", not bad, f"outside the GPU's limits: {bad}" if bad else "all caps allowed")
    add(
        "limit at default",
        abs(info.current_limit_w - info.default_limit_w) < 1,
        f"current {info.current_limit_w:g} W vs default {info.default_limit_w:g} W",
        warn=True,
    )
    add(
        "no leftover state",
        not settings.state_file.exists(),
        f"{settings.state_file} exists: run --restore" if settings.state_file.exists() else "none",
    )
    add(
        "persistence mode",
        info.persistence_mode,
        "on" if info.persistence_mode else "off (recommended: sudo nvidia-smi -pm 1)",
        warn=True,
    )
    ok, why = limiter.can_set()
    add("permission to set limits", ok, why)
    pids = backend.compute_pids()
    add(
        "gpu processes",
        len(pids) <= 1,
        f"{len(pids)} compute process(es): {pids} (expect only vLLM)",
        warn=True,
    )
    add(
        "max_num_seqs",
        max(settings.batch_sizes) <= int(settings.server_cfg["max_num_seqs"]),
        f"largest batch {max(settings.batch_sizes)}, server max_num_seqs "
        f"{settings.server_cfg['max_num_seqs']}",
    )

    try:
        with httpx.Client(base_url=settings.base_url, timeout=10.0, transport=transport) as c:
            add("vllm version", True, server.server_version(c))
            models = server.served_models(c)
            add("model served", settings.model in models, f"server has {models}")
            values = server.scrape(c)
            missing = [n for n in settings.metric_names.values() if n not in values]
            add(
                "vllm metrics",
                not missing,
                f"missing {missing}" if missing else "all found",
                warn=True,
            )
    except httpx.HTTPError as exc:
        add("vllm server", False, f"{settings.base_url} not reachable: {exc!r}")
        return checks

    if settings.model in models:
        tiny = loadgen.Workload(
            model=settings.model,
            prompt_tokens=8,
            output_tokens=4,
            token_id_low=settings.workload.token_id_low,
            token_id_high=settings.workload.token_id_high,
        )
        try:
            r = _one_request(settings.base_url, tiny, async_transport)
            add(
                "test request",
                r.prompt_tokens == 8 and r.completion_tokens == 4 and len(r.token_times) >= 1,
                f"prompt {r.prompt_tokens} / output {r.completion_tokens} tokens, "
                f"{len(r.token_times)} chunks",
            )
        except Exception as exc:
            add("test request", False, repr(exc))
    try:
        settings.out_root.mkdir(parents=True, exist_ok=True)
        probe = settings.out_root / ".write_test"
        probe.write_text("ok")
        probe.unlink()
        add("output folder", True, str(settings.out_root))
    except OSError as exc:
        add("output folder", False, repr(exc))
    return checks


def _one_request(
    base_url: str, workload: loadgen.Workload, transport: httpx.AsyncBaseTransport | None
) -> loadgen.RequestRecord:
    import asyncio
    import random

    async def main() -> loadgen.RequestRecord:
        async with httpx.AsyncClient(base_url=base_url, timeout=60.0, transport=transport) as c:
            body = workload.body(workload.prompt(random.Random(0)), workload.output_tokens)
            rec = loadgen.RequestRecord(worker=0, seq=0, t_start=time.monotonic())
            return await loadgen.stream_completion(c, body, rec)

    return asyncio.run(main())


# ------------------------------------------------------------------------------ sweep


def wait_until_drained(
    settings: Settings, transport: httpx.BaseTransport | None, max_s: float
) -> None:
    """Wait until the server has no running or waiting requests (cancelled ones included)."""
    deadline = time.monotonic() + max_s
    names = settings.metric_names
    with httpx.Client(base_url=settings.base_url, timeout=5.0, transport=transport) as c:
        while time.monotonic() < deadline:
            try:
                v = server.scrape(c)
            except httpx.HTTPError:
                return
            if v.get(names["running"], 0.0) + v.get(names["waiting"], 0.0) == 0:
                return
            time.sleep(0.5)
    log.warning("server still busy after %.0f s; continuing", max_s)


def measure_idle(backend: gpu.GpuBackend, seconds: float, interval_s: float) -> tuple[dict, list]:
    sampler = gpu.Sampler(backend, interval_s).start()
    t0 = time.monotonic()
    time.sleep(seconds)
    t1 = time.monotonic()
    rows = sampler.stop()
    m = results.gpu_window_metrics(pd.DataFrame(rows), t0, t1)
    idle = {"idle_power_w": m["avg_power_w"], "idle_temp_c": m["mean_temp_c"], "idle_s": t1 - t0}
    return idle, [dict(r, point="idle") for r in rows]


def run_point(
    settings: Settings,
    backend: gpu.GpuBackend,
    kind: str,
    cap: float,
    batch: int,
    transport: httpx.AsyncBaseTransport | None = None,
    metrics_transport: httpx.BaseTransport | None = None,
) -> tuple[dict, list[dict], list[dict], list[dict]]:
    t = settings.timing
    warmup, measure = (
        (t["mixed_warmup_s"], t["mixed_measure_s"])
        if kind == "mixed"
        else (t["prefill_warmup_s"], t["prefill_measure_s"])
    )
    max_tokens = settings.workload.output_tokens if kind == "mixed" else 1
    sampler = gpu.Sampler(backend, t["gpu_sample_interval_s"]).start()
    poller = server.MetricsPoller(
        settings.base_url,
        settings.metric_names,
        t["metrics_interval_s"],
        transport=metrics_transport,
    ).start()
    t_begin = time.monotonic()
    try:
        records = loadgen.run_closed_loop(
            settings.base_url, settings.workload, batch, max_tokens, warmup + measure, transport
        )
    finally:
        run_end = time.monotonic()
        metric_rows = poller.stop()
        sample_rows = sampler.stop()
    t0, t1 = t_begin + warmup, min(t_begin + warmup + measure, run_end)
    row = results.point_row(
        kind=kind,
        power_cap_w=cap,
        batch_size=batch,
        records=records,
        samples=pd.DataFrame(sample_rows),
        metrics=pd.DataFrame(metric_rows),
        t0=t0,
        t1=t1,
        run_end=run_end,
    )
    point = f"{kind}_cap{cap:g}_b{batch}"
    label = {"point": point, "kind": kind, "power_cap_w": cap, "batch_size": batch}
    return (
        row | {"point": point},
        [r | label for r in sample_rows],
        [r.summary() | label for r in records],
        [r | label for r in metric_rows],
    )


def sweep(
    settings: Settings,
    backend: gpu.GpuBackend,
    limiter: gpu.NvidiaSmiLimiter,
    transport: httpx.AsyncBaseTransport | None = None,
    metrics_transport: httpx.BaseTransport | None = None,
    vllm_version: str | None = None,
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> Path:
    """Measure every (cap, batch, kind) point; write the run directory after each point."""
    info = backend.info()
    bad = [c for c in settings.caps_w if not info.min_limit_w <= c <= info.max_limit_w]
    if bad:
        limits = f"{info.min_limit_w:g}-{info.max_limit_w:g} W"
        raise ValueError(f"caps {bad} outside the GPU's {limits}")
    started = now()
    run_id = f"{started:%Y%m%dT%H%M%SZ}_{slug(settings.model.split('/')[-1])}_{slug(info.name)}"
    run_dir = settings.out_root / run_id
    t = settings.timing
    metadata = {
        "schema": "heatshift.profile_run/1",
        "run_id": run_id,
        "status": "running",
        "started_utc": started.isoformat(timespec="seconds"),
        "model": settings.model,
        "model_revision": settings.revision,
        "precision": settings.precision,
        "gpu": info.as_dict(),
        "server": {
            "base_url": settings.base_url,
            "image": settings.server_cfg["image"],
            "image_digest": settings.server_cfg["image_digest"],
            "vllm_version": vllm_version,
            "serve_command": serve_command(settings),
        },
        "sweep": {
            "caps_w": settings.caps_w,
            "batch_sizes": settings.batch_sizes,
            "kinds": list(results.KINDS),
        },
        "workload": {
            "prompt_tokens": settings.workload.prompt_tokens,
            "output_tokens": settings.workload.output_tokens,
            "token_id_range": [settings.workload.token_id_low, settings.workload.token_id_high],
            "seed": settings.workload.seed,
            "closed_loop": "concurrency = batch size; next request starts when one ends",
        },
        "timing": t,
        "metric_names": settings.metric_names,
        "software": {
            "heatshift": __version__,
            "git_commit": git_commit(),
            "python": sys.version.split()[0],
        },
        "notes": [
            "avg_power_w = NVML energy-counter difference / window length",
            "client-side timings from the profiler's monotonic clock, on the same host as vLLM",
            "prompts are random token ids; outputs are forced to output_tokens (ignore_eos)",
        ],
    }
    summary: list[dict] = []
    samples: list[dict] = []
    requests: list[dict] = []
    metric_rows: list[dict] = []

    def save(status: str) -> None:
        metadata["status"] = status
        metadata["finished_utc"] = now().isoformat(timespec="seconds")
        frames = {
            "summary": pd.DataFrame(summary),
            "samples": pd.DataFrame(samples),
            "requests": pd.DataFrame(requests),
            "server_metrics": pd.DataFrame(metric_rows),
        }
        if status == "complete":
            frames["gpu_profile"] = results.to_gpu_profile(frames["summary"], metadata)
        results.write_run(run_dir, metadata, frames)

    status = "failed"
    with gpu.power_limit_guard(limiter, backend, settings.state_file) as original:
        metadata["original_limit_w"] = original
        try:
            log.info("measuring idle power for %g s", t["idle_s"])
            metadata["idle"], idle_rows = measure_idle(
                backend, t["idle_s"], t["gpu_sample_interval_s"]
            )
            samples.extend(idle_rows)
            for cap in settings.caps_w:
                limiter.set(cap)
                time.sleep(t["cap_settle_s"])
                for batch in settings.batch_sizes:
                    for kind in results.KINDS:
                        log.info("point %s cap %g W batch %d", kind, cap, batch)
                        row, s_rows, r_rows, m_rows = run_point(
                            settings, backend, kind, cap, batch, transport, metrics_transport
                        )
                        summary.append(row)
                        samples.extend(s_rows)
                        requests.extend(r_rows)
                        metric_rows.extend(m_rows)
                        save("partial")
                        wait_until_drained(settings, metrics_transport, t["point_settle_max_s"])
            status = "complete"
        finally:
            if "idle" in metadata:
                save(status)
    log.info("run %s: %s", run_id, status)
    return run_dir


# ------------------------------------------------------------------------------ CLI


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m heatshift.profiler.run_profile",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--model", help="model name as in config/profile.toml")
    p.add_argument("--config", default="profile", help="config file name in config/ (no .toml)")
    p.add_argument("--base-url", help="vLLM server URL (default from config)")
    p.add_argument("--gpu-index", type=int, default=0)
    p.add_argument("--caps", type=float, nargs="+", help="power caps in W (default from config)")
    p.add_argument("--batches", type=int, nargs="+", help="batch sizes (default from config)")
    p.add_argument("--out", help="output folder (default from config)")
    p.add_argument("--no-sudo", action="store_true", help="call nvidia-smi without sudo -n")
    mode = p.add_mutually_exclusive_group()
    flag = {"action": "store_true"}
    mode.add_argument("--check-only", **flag, help="check everything, change nothing")
    mode.add_argument("--restore", **flag, help="restore the limit saved by a killed run")
    mode.add_argument("--print-serve-command", **flag, help="print the vLLM docker command")
    args = p.parse_args(argv)
    if not args.model and not args.restore:
        p.error("--model is required (except with --restore)")
    return args


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    args = parse_args(argv)
    cfg = config.load(args.config)
    if args.restore:
        model = args.model or cfg["models"][0]["name"]
        settings = build_settings(cfg, argparse.Namespace(**{**vars(args), "model": model}))
    else:
        settings = build_settings(cfg, args)
    if args.print_serve_command:
        print(" ".join(serve_command(settings)))
        return 0

    try:
        backend = gpu.NvmlBackend(settings.gpu_index)
    except Exception as exc:  # no driver, no GPU, or nvidia-ml-py missing
        log.error(
            "cannot open NVIDIA GPU %d (%r). The profiler runs only on a machine with an NVIDIA "
            "GPU and driver; see docs/profiling.md.",
            settings.gpu_index,
            exc,
        )
        return 2
    try:
        limiter = gpu.NvidiaSmiLimiter(
            backend, settings.gpu_index, sudo=False if args.no_sudo else None
        )
        if args.restore:
            if not settings.state_file.exists():
                print(f"nothing to restore: {settings.state_file} not found")
                return 0
            watts = gpu.restore_from_state(limiter, settings.state_file)
            print(f"power limit restored to {watts:g} W")
            return 0
        checks = run_checks(settings, backend, limiter)
        for c in checks:
            print(f"[{c.status.upper():4}] {c.name}: {c.detail}")
        failed = [c for c in checks if c.status == "fail"]
        if args.check_only or failed:
            print("check failed" if failed else "all checks passed (nothing was changed)")
            return 1 if failed else 0
        with httpx.Client(base_url=settings.base_url, timeout=10.0) as c:
            version = server.server_version(c)
        run_dir = sweep(settings, backend, limiter, vllm_version=version)
        print(f"wrote {run_dir}")
        return 0
    finally:
        backend.close()


if __name__ == "__main__":
    raise SystemExit(main())
