# Profiling runbook: measuring GPU power-cap curves

This runbook replaces the **placeholder** GPU profile (`config/gpu_placeholder.toml`, not
measured) with real measurements. It covers renting a GPU, running the sweep, copying results
home and shutting the machine down. The code is in `src/heatshift/profiler/`; settings are in
`config/profile.toml`.

The sweep has not been run yet: no measured numbers exist in this repository.

## What is measured

For each model, every combination of

- **power cap**: 400, 350, 300, 250, 200 and 150 W, highest first (`[sweep] caps_w`), and
- **batch size**: 1, 8, 16, 32, 64 and 128 concurrent requests (`[sweep] batch_sizes`),

is run twice:

| Kind | Requests | Measures |
| --- | --- | --- |
| `prefill` | 1024 prompt tokens, 1 output token | prompt tokens/s (prefill throughput) |
| `mixed` | 1024 prompt tokens, 256 output tokens | output tokens/s, TTFT, TPOT, power, J/token |

The load is **closed-loop**: the client keeps exactly `batch size` requests in flight and starts
a new one as soon as one ends. "Batch size" therefore means concurrent requests, not vLLM's
internal batch. The mixed kind is the one that resembles serving: new prompts are prefilled
while other requests decode.

Each point has a warm-up (discarded) and a measurement window (`[timing]`): prefill 5 s + 20 s,
mixed 15 s + 45 s. After each point the profiler waits until vLLM reports no running or waiting
requests (at most 60 s). Before the sweep it records 30 s of idle power with the model loaded,
and after each power-limit change it waits 10 s.

At the default grid that is 6 caps × 6 batch sizes × (25 s + 60 s) ≈ 51 minutes of measurement
per model, plus settling, model download and server start-up. Run a short smoke sweep first
(below).

## Requirements

- **GPU**: NVIDIA A100 80GB SXM4 (the grid assumes its 100–400 W power-limit range; the
  profiler reads the real range from NVML and refuses caps outside it).
- **Root, or passwordless `sudo`, for `nvidia-smi -pl`.** Changing the power limit needs
  root. Many container-based GPU rentals do not allow it. Rent a VM or bare-metal machine with
  root access, and run `--check-only` in the first minutes so you stop paying quickly if the
  limit cannot be changed.
- **NVIDIA driver ≥ 580.** The pinned image (`vllm/vllm-openai:v0.35.0`, pinned by digest in
  `config/profile.toml`) is built on CUDA 13.2.1, which needs driver branch R580 or newer.
  `--check-only` checks this.
- **Docker with the NVIDIA Container Toolkit** (`docker run --gpus` must work).
- **Disk**: room for the vLLM image and the model weights (Qwen3-8B is about 16.4 GB in BF16).
- **uv** and **git**.

vLLM is not a Python dependency of HeatShift: it runs only inside the pinned Docker image
(decisions D16–D18). The profiler talks to it over HTTP on `127.0.0.1:8000`.

## Steps

Use `tmux` (or `screen`) on the GPU machine so a dropped SSH connection does not stop the run.

### 1. Set up the machine

```bash
git clone https://github.com/ketki-mude/heatshift && cd heatshift
curl -LsSf https://astral.sh/uv/install.sh | sh      # if uv is missing
uv sync --extra profile                               # installs nvidia-ml-py (NVML bindings)
nvidia-smi                                            # A100-SXM4-80GB, driver >= 580?
sudo nvidia-smi -pm 1                                 # persistence mode (recommended)
```

### 2. Start the vLLM server (tmux window 1)

```bash
make profile ARGS="--model Qwen/Qwen3-8B --print-serve-command"
```

This prints the `docker run` command: the image pinned by digest, the model at its pinned
revision, BF16, `--max-num-seqs 128`, `--max-model-len 4096`, prefix caching off and access
logging off. Run the printed command and wait until the server logs that it is ready
(`curl -s 127.0.0.1:8000/version` answers).

### 3. Check everything without changing anything (tmux window 2)

```bash
make profile ARGS="--model Qwen/Qwen3-8B --check-only"
```

`--check-only` reports `ok`, `warn` or `fail` for: the GPU and driver, power-limit range,
caps in range, current limit at the default, no leftover state file, persistence mode,
permission to set limits (`sudo -n`), other GPU processes, `max_num_seqs`, the vLLM version,
the model being served, the Prometheus metrics, one tiny test request, and the output folder.
It changes nothing. Fix every `fail` before going on.

If `nvidia-smi` works without `sudo` (for example as root), add `--no-sudo`.

### 4. Smoke sweep, then the full sweep

```bash
make profile ARGS="--model Qwen/Qwen3-8B --caps 400 200 --batches 1 8"   # a few minutes
make profile ARGS="--model Qwen/Qwen3-8B"                                 # the full grid
```

Each run writes `profiler_runs/<run_id>/` after every point, so an interrupted run keeps
what it measured (with `status: partial` or `failed` in `metadata.json`).

### 5. The second model

Stop the Qwen container (Ctrl-C in window 1), then:

```bash
make profile ARGS="--model nvidia/NVIDIA-Nemotron-Nano-9B-v2 --print-serve-command"
# run it, wait until ready, then:
make profile ARGS="--model nvidia/NVIDIA-Nemotron-Nano-9B-v2 --check-only"
make profile ARGS="--model nvidia/NVIDIA-Nemotron-Nano-9B-v2 --caps 400 200 --batches 1 8"
make profile ARGS="--model nvidia/NVIDIA-Nemotron-Nano-9B-v2"
```

Nemotron Nano 9B v2 is a hybrid Mamba-Transformer model. Its serve command adds
`--trust-remote-code` and `--mamba-ssm-cache-dtype float32` (model card). vLLM's recipe for it
lists H100, H200 and B200 as verified, not A100, and the card suggests `--max-num-seqs 64`; we
use 128 for the batch-128 points. Watch the smoke sweep closely.

### 6. Copy the results home, then stop the machine

```bash
# on your own computer, from the repository root
rsync -av <gpu-host>:heatshift/profiler_runs/ profiler_runs/
```

Check the copy (below), then **stop or delete the rented machine**. `profiler_runs/` is
git-ignored: runs are copied in deliberately, never committed by accident.

### 7. Look at the results

```bash
uv run python -m heatshift.profiler.plots profiler_runs/<run_id>     # PNGs in <run_id>/plots/
uv run --extra notebook jupyter lab notebooks/profile_plots.ipynb     # set RUN_DIR in the notebook
```

Check the run timeline: power should sit at or below the dashed limit line, and the limit
should step down once per cap.

## Power limit safety

The profiler always tries to put the power limit back to the value it found:

- **Normal end, error, Ctrl-C, `kill` (SIGTERM) or a closed terminal (SIGHUP):** the limit is
  restored before the program exits. Signals are ignored while restoring.
- **Hard kill (`kill -9`), crash or power loss:** before changing anything the profiler writes
  `profiler_runs/.power_limit_state_gpu<N>.json` with the original limit. Run

  ```bash
  make profile ARGS="--restore"
  ```

  A new sweep refuses to start while that file exists.
- **If restoring fails**, the profiler logs a CRITICAL message with the exact command to run
  by hand, for example `sudo nvidia-smi -i 0 -pl 400`.

Every limit change is checked by reading the enforced limit back through NVML.

## Output files

`profiler_runs/<run_id>/`, where `run_id` is `<UTC start>_<model>_<gpu>`:

| File | Contents |
| --- | --- |
| `metadata.json` | status, model and revision, GPU (name, driver, CUDA, power-limit range), image and digest, vLLM version, serve command, sweep grid, workload, timing, idle power, original power limit, git commit |
| `summary.parquet` | one row per (power cap, batch size, kind) |
| `samples.parquet` | NVML samples every ~100 ms, labelled with their point (`idle` before the sweep) |
| `requests.parquet` | one row per request: start, first token, end, token counts |
| `server_metrics.parquet` | vLLM `/metrics` samples every 0.5 s |
| `gpu_profile.parquet` | the run in the columns of the `gpu_profile` table (complete runs only) |

Every Parquet file also carries the metadata JSON in its schema metadata (key `heatshift`).
Measured `gpu_profile` rows have `is_synthetic = False`, `profile_id = measured_<run_id>`
and `source = heatshift_profiler:<run_id>`.

## Metric definitions

Window = the measurement window of one point, after its warm-up.

| Column (`summary.parquet`) | Definition |
| --- | --- |
| `avg_power_w` | NVML total energy counter at window end minus at window start (interpolated between samples), divided by the window length |
| `mean_sampled_power_w` | mean of `nvmlDeviceGetPowerUsage` samples; a cross-check only (on A100 this reading is instantaneous, not averaged) |
| `energy_j` | the energy counter difference over the window |
| `output_tokens_per_s` | output tokens received in the window / window length (token counts from vLLM's streamed `usage`, not from counting chunks) |
| `prompt_tokens_per_s` | prompt tokens of requests whose first token arrived in the window / window length |
| `ttft_p50_s`, `ttft_p90_s` | first token time minus request start, for requests started in the window |
| `tpot_p50_s`, `tpot_p90_s` | per request: time between its first and last chunk inside the window / tokens between them |
| `joules_per_token` | `energy_j` / output tokens (mixed) or / prompt tokens (prefill) |
| `mean_in_flight` | time-averaged requests in flight; should equal the batch size (closed-loop check) |
| `share_sw_power_cap`, `share_thermal_slowdown`, `share_hw_slowdown` | share of samples with that NVML clock-throttle reason set |
| `max_temp_c`, `mean_temp_c`, `mean_sm_clock_mhz`, `mean_gpu_util_pct`, `enforced_limit_w` | from the NVML samples in the window |
| `server_output_tokens_per_s`, `server_prompt_tokens_per_s`, `server_running_mean`, `server_waiting_mean` | from vLLM's `/metrics`, as a cross-check of the client's numbers |

Conversion to `gpu_profile` (one row per cap and batch size): `decode_tokens_per_s`,
`ttft_s`, `tpot_s` (p50), `avg_power_w` and `max_temp_c` come from the mixed point;
`prefill_tokens_per_s` from the prefill point; `idle_power_w` from the idle measurement.

## Workload details

- Prompts are 1024 random token ids drawn from [1256, 30000), fresh for every request (fixed
  seed). That range holds ordinary multi-character tokens in both tokenizers. With prefix
  caching off and random prompts, no request reuses another's cache.
- Output length is forced to 256 tokens (`min_tokens` = `max_tokens`, `ignore_eos`), so every
  request does the same work.
- Requests stream, with `stream_options.include_usage` and `continuous_usage_stats`, so each
  chunk reports the cumulative number of output tokens.

## Caveats

- **GPU board power only.** NVML reports the GPU's power, not the CPU, memory, fans or power
  supply losses. Facility overhead comes from HeatShift's cooling model, not from here.
- **The rented machine's cooling is not our data center's.** Temperatures and thermal
  throttling are recorded but depend on the host's cooling; the simulation does not use them as
  inputs.
- **Synthetic prompts.** Random token ids cost the same attention work as real text of the same
  length, but real traffic has varied lengths. The engine scales by token counts (Phase 3).
- **One GPU, one model instance, no tensor parallelism.**
- **Client-side timings** include local HTTP and streaming overhead (the client runs on the
  same machine as vLLM).
- **Power capping, not clock locking.** The cap sets a limit; the GPU picks its own clocks
  under it. Other ways to save power (frequency locking, as in Patel et al., ASPLOS 2024) are
  not measured.
- **One run per point.** There are no repeated runs, so no run-to-run spread yet.
