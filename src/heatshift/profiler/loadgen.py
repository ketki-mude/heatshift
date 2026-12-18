"""Closed-loop load generator for a vLLM OpenAI-compatible server (decision D36).

`concurrency` workers each send one streaming `/v1/completions` request at a time and start the
next as soon as one ends, so the server always holds `concurrency` requests: the batch size.

Requests are built so their length is exact without a tokenizer in this environment:
- the prompt is a list of random token ids (fresh per request, so no prefix-cache hits);
- `max_tokens` = `min_tokens` = the output length and `ignore_eos` = true (vLLM extensions);
- `stream_options.continuous_usage_stats` makes every chunk carry the cumulative
  `completion_tokens`, so tokens can be counted inside a time window exactly.

All timestamps come from one monotonic clock (seconds). Metric functions are pure and work on
the recorded requests, so they are unit-tested without a server.
"""

from __future__ import annotations

import asyncio
import bisect
import json
import random
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass, field

import httpx


@dataclass(frozen=True)
class Workload:
    model: str
    prompt_tokens: int
    output_tokens: int
    token_id_low: int
    token_id_high: int  # exclusive
    seed: int = 0
    timeout_s: float = 600.0

    def body(self, prompt: list[int], max_tokens: int) -> dict:
        return {
            "model": self.model,
            "prompt": prompt,
            "max_tokens": max_tokens,
            "min_tokens": max_tokens,
            "ignore_eos": True,
            "temperature": 0.0,
            "stream": True,
            "stream_options": {"include_usage": True, "continuous_usage_stats": True},
        }

    def prompt(self, rng: random.Random) -> list[int]:
        lo, hi = self.token_id_low, self.token_id_high
        return [rng.randrange(lo, hi) for _ in range(self.prompt_tokens)]


@dataclass
class RequestRecord:
    worker: int
    seq: int
    t_start: float
    t_first: float | None = None  # first generated token arrived (prefill done)
    t_end: float | None = None  # response complete (None: cancelled at the end of the run)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    error: str | None = None
    token_times: list[float] = field(default_factory=list)  # arrival time of each token chunk
    token_counts: list[int] = field(default_factory=list)  # cumulative tokens at that chunk

    def summary(self) -> dict:
        return {
            "worker": self.worker,
            "seq": self.seq,
            "t_start": self.t_start,
            "t_first": self.t_first,
            "t_end": self.t_end,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "n_chunks": len(self.token_times),
            "error": self.error,
        }


class ServerError(RuntimeError):
    pass


async def stream_completion(
    client: httpx.AsyncClient,
    body: dict,
    record: RequestRecord,
    clock: Callable[[], float] = time.monotonic,
) -> RequestRecord:
    """Send one streaming completion and fill `record` as chunks arrive."""
    async with client.stream("POST", "/v1/completions", json=body) as response:
        if response.status_code != 200:
            text = (await response.aread()).decode(errors="replace")[:500]
            raise ServerError(f"HTTP {response.status_code}: {text}")
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                break
            chunk = json.loads(data)
            if "error" in chunk:
                raise ServerError(str(chunk["error"])[:500])
            now = clock()
            usage = chunk.get("usage") or {}
            if usage:
                record.prompt_tokens = int(usage.get("prompt_tokens", record.prompt_tokens))
                record.completion_tokens = int(
                    usage.get("completion_tokens", record.completion_tokens)
                )
            if chunk.get("choices"):
                if record.t_first is None:
                    record.t_first = now
                count = (
                    record.completion_tokens
                    if usage
                    else (record.token_counts[-1] + 1 if record.token_counts else 1)
                )
                record.token_times.append(now)
                record.token_counts.append(count)
    record.t_end = clock()
    return record


async def closed_loop(
    client: httpx.AsyncClient,
    workload: Workload,
    concurrency: int,
    max_tokens: int,
    duration_s: float,
    clock: Callable[[], float] = time.monotonic,
) -> list[RequestRecord]:
    """Keep `concurrency` requests in flight for `duration_s`, then cancel what is still running.

    A failed request stops the run (ServerError): profile points must not mix in errors.
    """
    records: list[RequestRecord] = []

    async def worker(w: int) -> None:
        rng = random.Random(workload.seed * 1_000_003 + w)
        seq = 0
        while True:
            record = RequestRecord(worker=w, seq=seq, t_start=clock())
            records.append(record)
            try:
                await stream_completion(
                    client, workload.body(workload.prompt(rng), max_tokens), record, clock
                )
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                record.error = repr(exc)
                raise
            seq += 1

    tasks = [asyncio.create_task(worker(w)) for w in range(concurrency)]
    await asyncio.wait(tasks, timeout=duration_s, return_when=asyncio.FIRST_EXCEPTION)
    for t in tasks:
        t.cancel()
    results = await asyncio.gather(*tasks, return_exceptions=True)
    errors = [r for r in results if isinstance(r, Exception)]  # CancelledError is not an Exception
    if errors:
        raise ServerError(f"{len(errors)} worker(s) failed; first: {errors[0]!r}") from errors[0]
    return records


def run_closed_loop(
    base_url: str,
    workload: Workload,
    concurrency: int,
    max_tokens: int,
    duration_s: float,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> list[RequestRecord]:
    """Synchronous wrapper: one event loop and one HTTP client per run."""

    async def main() -> list[RequestRecord]:
        limits = httpx.Limits(
            max_connections=concurrency + 4, max_keepalive_connections=concurrency
        )
        timeout = httpx.Timeout(workload.timeout_s, connect=10.0)
        async with httpx.AsyncClient(
            base_url=base_url, limits=limits, timeout=timeout, transport=transport
        ) as client:
            return await closed_loop(client, workload, concurrency, max_tokens, duration_s, clock)

    return asyncio.run(main())


# ------------------------------------------------------------------ window metrics (pure)


def _count_at(record: RequestRecord, t: float) -> int:
    """Cumulative tokens the request had received by time t."""
    i = bisect.bisect_right(record.token_times, t)
    return record.token_counts[i - 1] if i else 0


def output_tokens_in_window(records: list[RequestRecord], t0: float, t1: float) -> int:
    return sum(_count_at(r, t1) - _count_at(r, t0) for r in records)


def prompt_tokens_in_window(records: list[RequestRecord], t0: float, t1: float) -> int:
    """Prompt tokens of requests whose prefill finished (first token arrived) in [t0, t1)."""
    return sum(r.prompt_tokens for r in records if r.t_first is not None and t0 <= r.t_first < t1)


def ttfts(records: list[RequestRecord], t0: float, t1: float) -> list[float]:
    """Time to first token of requests that started in [t0, t1) and got a first token."""
    return [
        r.t_first - r.t_start for r in records if r.t_first is not None and t0 <= r.t_start < t1
    ]


def tpots(records: list[RequestRecord], t0: float, t1: float) -> list[float]:
    """Per-request mean time per output token, from the token chunks inside [t0, t1].

    Uses each request's first and last chunk in the window, so requests cut by the window edges
    still count; requests with fewer than two chunks (or one token) in the window are skipped.
    """
    out = []
    for r in records:
        lo = bisect.bisect_left(r.token_times, t0)
        hi = bisect.bisect_right(r.token_times, t1) - 1
        if hi <= lo:
            continue
        tokens = r.token_counts[hi] - r.token_counts[lo]
        if tokens > 0:
            out.append((r.token_times[hi] - r.token_times[lo]) / tokens)
    return out


def mean_in_flight(records: list[RequestRecord], t0: float, t1: float, run_end: float) -> float:
    """Time-averaged number of requests in flight in [t0, t1] (checks the closed loop held)."""
    busy = 0.0
    for r in records:
        end = r.t_end if r.t_end is not None else run_end
        busy += max(0.0, min(end, t1) - max(r.t_start, t0))
    return busy / (t1 - t0)


def quantile(values: list[float], q: float) -> float:
    if not values:
        return float("nan")
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[round(q * 100) - 1]


def median(values: list[float]) -> float:
    return statistics.median(values) if values else float("nan")
