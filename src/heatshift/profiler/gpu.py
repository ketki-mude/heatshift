"""GPU access for the profiler: NVML readings, power-limit control and the restore guard.

- `NvmlBackend` reads the GPU through NVML (package `nvidia-ml-py`, the `profile` extra). It never
  changes anything on the GPU.
- `NvidiaSmiLimiter` sets the power limit with `nvidia-smi -pl` on the host (decision D18), which
  needs root: it prefixes `sudo -n` when not run as root, so it fails instead of prompting.
- `power_limit_guard` records the original limit (also in a state file, for `--restore` after a
  hard kill), and restores it however the block ends: normal exit, exception, Ctrl-C, SIGTERM or
  SIGHUP.

Units: watts, joules, degrees Celsius, MHz. NVML reports milliwatts and millijoules.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import os
import signal
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

log = logging.getLogger("heatshift.profiler")

# Clock event ("throttle") reason bits, as in NVML's nvmlClocksEventReason* constants.
SW_POWER_CAP = 0x4
HW_SLOWDOWN = 0x8
SW_THERMAL = 0x20
HW_THERMAL = 0x40
HW_POWER_BRAKE = 0x80

SAMPLE_COLUMNS = [
    "t",
    "power_w",
    "energy_j",
    "temp_c",
    "sm_clock_mhz",
    "mem_clock_mhz",
    "gpu_util_pct",
    "mem_util_pct",
    "enforced_limit_w",
    "sw_power_cap",
    "thermal_slowdown",
    "hw_slowdown",
]


@dataclass(frozen=True)
class GpuInfo:
    index: int
    name: str
    driver_version: str
    cuda_driver_version: str
    nvml_version: str
    memory_total_gb: float
    min_limit_w: float
    max_limit_w: float
    default_limit_w: float
    current_limit_w: float  # the management limit currently set (what we restore)
    enforced_limit_w: float  # the limit in force (can be lower than the management limit)
    persistence_mode: bool

    def as_dict(self) -> dict:
        return asdict(self)


class GpuBackend(Protocol):
    def info(self) -> GpuInfo: ...
    def current_limit_w(self) -> float: ...
    def enforced_limit_w(self) -> float: ...
    def sample(self) -> dict: ...
    def compute_pids(self) -> list[int]: ...
    def close(self) -> None: ...


def _text(value) -> str:
    return value.decode() if isinstance(value, bytes) else str(value)


class NvmlBackend:
    """Read-only NVML access to one GPU."""

    def __init__(self, index: int = 0):
        try:
            import pynvml
        except ImportError as exc:  # pragma: no cover - depends on the environment
            raise RuntimeError(
                "nvidia-ml-py is not installed: run `uv sync --extra profile`"
            ) from exc
        self.nv = pynvml
        self.index = index
        pynvml.nvmlInit()
        self.handle = pynvml.nvmlDeviceGetHandleByIndex(index)
        reasons = getattr(pynvml, "nvmlDeviceGetCurrentClocksEventReasons", None)
        self._reasons = reasons or pynvml.nvmlDeviceGetCurrentClocksThrottleReasons

    def info(self) -> GpuInfo:
        nv, h = self.nv, self.handle
        lo, hi = nv.nvmlDeviceGetPowerManagementLimitConstraints(h)
        cuda = nv.nvmlSystemGetCudaDriverVersion_v2()
        return GpuInfo(
            index=self.index,
            name=_text(nv.nvmlDeviceGetName(h)),
            driver_version=_text(nv.nvmlSystemGetDriverVersion()),
            cuda_driver_version=f"{cuda // 1000}.{(cuda % 1000) // 10}",
            nvml_version=_text(nv.nvmlSystemGetNVMLVersion()),
            memory_total_gb=nv.nvmlDeviceGetMemoryInfo(h).total / 1e9,
            min_limit_w=lo / 1000.0,
            max_limit_w=hi / 1000.0,
            default_limit_w=nv.nvmlDeviceGetPowerManagementDefaultLimit(h) / 1000.0,
            current_limit_w=self.current_limit_w(),
            enforced_limit_w=self.enforced_limit_w(),
            persistence_mode=bool(nv.nvmlDeviceGetPersistenceMode(h)),
        )

    def current_limit_w(self) -> float:
        return self.nv.nvmlDeviceGetPowerManagementLimit(self.handle) / 1000.0

    def enforced_limit_w(self) -> float:
        return self.nv.nvmlDeviceGetEnforcedPowerLimit(self.handle) / 1000.0

    def sample(self) -> dict:
        nv, h = self.nv, self.handle
        util = nv.nvmlDeviceGetUtilizationRates(h)
        reasons = self._reasons(h)
        return {
            "power_w": nv.nvmlDeviceGetPowerUsage(h) / 1000.0,
            "energy_j": nv.nvmlDeviceGetTotalEnergyConsumption(h) / 1000.0,
            "temp_c": float(nv.nvmlDeviceGetTemperature(h, nv.NVML_TEMPERATURE_GPU)),
            "sm_clock_mhz": float(nv.nvmlDeviceGetClockInfo(h, nv.NVML_CLOCK_SM)),
            "mem_clock_mhz": float(nv.nvmlDeviceGetClockInfo(h, nv.NVML_CLOCK_MEM)),
            "gpu_util_pct": float(util.gpu),
            "mem_util_pct": float(util.memory),
            "enforced_limit_w": self.enforced_limit_w(),
            "sw_power_cap": bool(reasons & SW_POWER_CAP),
            "thermal_slowdown": bool(reasons & (SW_THERMAL | HW_THERMAL)),
            "hw_slowdown": bool(reasons & (HW_SLOWDOWN | HW_POWER_BRAKE)),
        }

    def compute_pids(self) -> list[int]:
        return [p.pid for p in self.nv.nvmlDeviceGetComputeRunningProcesses(self.handle)]

    def close(self) -> None:
        self.nv.nvmlShutdown()


class Sampler:
    """Samples the GPU every `interval_s` seconds in a background thread (drift-free schedule)."""

    def __init__(
        self,
        backend: GpuBackend,
        interval_s: float = 0.1,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.backend, self.interval_s, self.clock = backend, interval_s, clock
        self.rows: list[dict] = []
        self.errors: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _run(self) -> None:
        start = self.clock()
        k = 0
        while not self._stop.is_set():
            try:
                self.rows.append({"t": self.clock(), **self.backend.sample()})
            except Exception as exc:
                self.errors.append(repr(exc))
            k += 1
            self._stop.wait(max(0.0, start + k * self.interval_s - self.clock()))

    def start(self) -> Sampler:
        self._thread = threading.Thread(target=self._run, name="nvml-sampler", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> list[dict]:
        """Stop sampling and take one final sample, so the samples cover the whole window."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        try:
            self.rows.append({"t": self.clock(), **self.backend.sample()})
        except Exception as exc:
            self.errors.append(repr(exc))
        if self.errors:
            raise RuntimeError(f"{len(self.errors)} GPU sample(s) failed: {self.errors[0]}")
        return self.rows


def run_command(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def needs_sudo() -> bool:
    return os.geteuid() != 0


class NvidiaSmiLimiter:
    """Sets the power limit of one GPU with `nvidia-smi -i <index> -pl <watts>` and verifies it."""

    def __init__(
        self,
        backend: GpuBackend,
        gpu_index: int = 0,
        sudo: bool | None = None,
        runner: Callable[[list[str]], subprocess.CompletedProcess] = run_command,
        verify_timeout_s: float = 10.0,
        tolerance_w: float = 1.0,
    ):
        self.backend, self.gpu_index, self.runner = backend, gpu_index, runner
        self.sudo = needs_sudo() if sudo is None else sudo
        self.verify_timeout_s, self.tolerance_w = verify_timeout_s, tolerance_w

    def command(self, watts: float) -> list[str]:
        value = f"{watts:g}"
        cmd = ["nvidia-smi", "-i", str(self.gpu_index), "-pl", value]
        return ["sudo", "-n", *cmd] if self.sudo else cmd

    def can_set(self) -> tuple[bool, str]:
        """Whether setting a limit would be allowed (without changing anything)."""
        if not self.sudo:
            return True, "running as root"
        result = self.runner(["sudo", "-n", "true"])
        if result.returncode == 0:
            return True, "passwordless sudo available"
        return False, "needs root: run as root or allow passwordless `sudo nvidia-smi`"

    def set(self, watts: float) -> None:
        result = self.runner(self.command(watts))
        if result.returncode != 0:
            raise RuntimeError(
                f"nvidia-smi could not set {watts:g} W (exit {result.returncode}): "
                f"{(result.stderr or result.stdout).strip()}"
            )
        deadline = time.monotonic() + self.verify_timeout_s
        while True:
            now = self.backend.current_limit_w()
            if abs(now - watts) <= self.tolerance_w:
                log.info("power limit is now %g W", now)
                return
            if time.monotonic() > deadline:
                raise RuntimeError(f"power limit reads {now:g} W after setting {watts:g} W")
            time.sleep(0.2)


class ProfilerInterrupted(RuntimeError):
    """Raised inside the guarded block when the process receives SIGTERM or SIGHUP."""


@contextmanager
def _signals_raise() -> Iterator[None]:
    """Turn SIGTERM / SIGHUP into an exception so `finally` blocks run (main thread only)."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return

    def handler(signum, _frame):
        raise ProfilerInterrupted(f"received signal {signal.Signals(signum).name}")

    previous = {s: signal.signal(s, handler) for s in (signal.SIGTERM, signal.SIGHUP)}
    try:
        yield
    finally:
        for s, h in previous.items():
            signal.signal(s, h)


@contextmanager
def _signals_ignored() -> Iterator[None]:
    """Ignore Ctrl-C, SIGTERM and SIGHUP while the power limit is being restored."""
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    sigs = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    previous = {s: signal.signal(s, signal.SIG_IGN) for s in sigs}
    try:
        yield
    finally:
        for s, h in previous.items():
            signal.signal(s, h)


def write_state(path: Path, gpu_index: int, original_limit_w: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    state = {
        "gpu_index": gpu_index,
        "original_limit_w": original_limit_w,
        "written_at_utc": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"),
        "restore_command": f"sudo nvidia-smi -i {gpu_index} -pl {original_limit_w:g}",
    }
    path.write_text(json.dumps(state, indent=1))


@contextmanager
def power_limit_guard(
    limiter: NvidiaSmiLimiter, backend: GpuBackend, state_file: Path
) -> Iterator[float]:
    """Yield the original power limit; always set it back when the block ends."""
    original = backend.current_limit_w()
    if state_file.exists():
        raise RuntimeError(
            f"{state_file} exists: a previous run may not have restored the power limit. "
            "Run with --restore first."
        )
    write_state(state_file, limiter.gpu_index, original)
    log.info("original power limit %g W (saved to %s)", original, state_file)
    try:
        with _signals_raise():
            yield original
    finally:
        try:
            with _signals_ignored():
                limiter.set(original)
        except Exception:
            log.critical(
                "COULD NOT RESTORE the power limit to %g W. Run: sudo nvidia-smi -i %d -pl %g",
                original,
                limiter.gpu_index,
                original,
            )
            raise
        state_file.unlink(missing_ok=True)
        log.info("power limit restored to %g W", original)


def restore_from_state(limiter: NvidiaSmiLimiter, state_file: Path) -> float:
    """Set the limit saved by an interrupted run (for `--restore`). Returns the restored watts."""
    state = json.loads(state_file.read_text())
    if int(state["gpu_index"]) != limiter.gpu_index:
        raise ValueError(f"{state_file} is for GPU {state['gpu_index']}, not {limiter.gpu_index}")
    watts = float(state["original_limit_w"])
    limiter.set(watts)
    state_file.unlink()
    return watts
