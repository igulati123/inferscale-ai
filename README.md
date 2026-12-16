# InferScale AI

InferScale serves a quantized language model and selects a serving configuration against latency, memory and quality budgets. The gateway streams output from llama.cpp. A closed-loop load generator measures the service over HTTP, and a Python optimizer ranks only configurations measured on the requested workload and hardware.

[![CI](https://github.com/igulati123/inferscale-ai/actions/workflows/test.yml/badge.svg)](https://github.com/igulati123/inferscale-ai/actions/workflows/test.yml) · [Measurements](benchmarks/v2/summary.csv) · [Request traces](benchmarks/v2/requests.csv) · [Dashboard](monitoring/dashboard.json)

## Highlights

- **3.44× request throughput** with prefix caching in a controlled CPU comparison.
- **55% lower p95 time to first token (458 ms)** by tuning serving slots at four concurrent clients, with 96.25% exact-match accuracy on short-answer tasks.
- Streaming FastAPI gateway, bounded queues, overload protection, Docker Compose, Prometheus and Grafana.
- Reproducible benchmark traces and automated CI, including real-model container smoke tests.

## Architecture

```mermaid
flowchart LR
  Client[Client or load generator] --> Gateway[FastAPI rate limit and bounded queue]
  Gateway -->|HTTP completion request| Engine[llama.cpp CPU slots]
  Gateway -.->|metrics| Prometheus
  Engine -.->|metrics| Prometheus
  Prometheus --> Grafana
  Gateway --> Logs[JSON events by request ID]
  Engine --> Model[SmolLM2 GGUF]
  Client --> Traces[Per-request JSON traces]
  Traces --> Compare[Latency, throughput and quality report]
  Compare --> Optimizer[Constraint filter and throughput ranking]
```

llama.cpp implements inference, parallel serving slots and prefix reuse. InferScale implements admission control, stream handling, the workload runner, scoring, measurements and constrained selection.

## CPU serving results

**Four parallel slots cut p95 time to first token by 55% at four clients, from 1,026 to 458 ms.** The selected configuration served 6.91 requests/s at 96.25% exact match (154/160), with zero failures and 495 MiB peak sampled RSS. It met all four serving budgets on a hosted Intel Xeon CPU. These measurements use SmolLM2-360M-Instruct Q4_K_M with llama.cpp and structured decoding.

| Slot comparison, four clients, caching on | Completed/s | p95 first token | Exact match | Peak RSS |
|---|---:|---:|---:|---:|
| Compact, two slots | 7.17 | 1,026 ms | 96.25% | 446 MiB |
| **Compact, four slots** | **6.91** | **458 ms** | **96.25%** | **495 MiB** |
| Original, four slots | 6.22 | 536 ms | 98.75% | 503 MiB |

Matching slots to clients reduced queueing pressure at a 3.6% throughput cost. Use the original demonstrations for higher accuracy if 6.22 requests/s is sufficient.

The validation set contains [80 short-answer prompts](inferscale/validation.json), split evenly between single-word extraction and binary sentiment. The prompts were committed with the benchmark before the first run. Each configuration processed all 80 twice. Repetition measures variability and does not increase the number of unique examples.

| Four clients, four threads, two slots | Completed/s | p95 first token | Exact match | Peak RSS |
|---|---:|---:|---:|---:|
| Original demonstrations, cache on | 6.81 | 1,300 ms | 99.38% | 447 MiB |
| Compact demonstrations, cache off | 2.09 | 3,251 ms | 96.25% | 450 MiB |
| Compact demonstrations, cache on | 7.19 | 1,030 ms | 96.25% | 445 MiB |

**Prefix caching increased throughput 3.44×** with the compact prompt held fixed. All three configurations completed 160/160 requests. Shortening the cached prompt alone gained 5.6% throughput and cost 3.13 percentage points of accuracy. The original cached setup scored higher on sentiment. The compact two-slot configuration still exceeded the 1,000 ms budget at four clients.

![Request rate and time to first token by configured concurrency](benchmarks/v2/performance.png)

With two slots and compact demonstrations, going from two to 16 short-answer clients raised throughput from 6.80 to 7.08 requests/s while p95 first-token latency rose from 272 to 2,682 ms. Keep concurrency near two for interactive traffic on this configuration. Increasing the queue absorbs bursts but cannot increase inference capacity.

Free-form generation used four topics with 8, 24 and 48 token limits, each combination sent twice per trial. Going from one to two clients raised output from 42.84 to 68.54 tokens/s. At 16 clients it stayed near 68.57 tokens/s while p95 first-token latency reached 5.79 s. All 240 requests completed. These prompts have no exact-match labels. The separate generation-pilot.json had only 12 requests per trial and is excluded from the chart and CSVs.

### How the experiments work

- [Initial CPU run](https://github.com/igulati123/inferscale-ai/actions/runs/49755267969) on Ubuntu 24.04, Intel Xeon 6975P-C. All trials and artifact upload completed. A subsequent branch publication step failed. The original traces were recovered from the checksum-verified Actions artifact. Subsequent workflows use read-only access and upload artifacts directly.
- The tuning stage used the earlier 64-prompt confirmation set. Four slots reduced compact p95 from 1,097 to 533 ms, while three threads with two slots raised it to 1,377 ms. The [follow-up](https://github.com/igulati123/inferscale-ai/actions/runs/49757222679) repeats the slot comparison on the 80-prompt validation set. This reuses validation data and is exploratory. Compare configurations within a run because hosted runner performance varies.
- Each stage uses two randomized blocks, with configuration order seeded by 841 plus the block index and prompt order by 71 plus that index. Processes restart per trial. An excluded warm-up precedes each timed block. Rates are medians across trials, latency percentiles pool successful requests, and memory is the largest combined sampled RSS of the native gateway and backend. The Docker stack has a different memory footprint.
- The selector maximizes completed requests/s for structured tasks and output tokens/s for scored free-form tasks. It rejects missing quality data, including unscored generation, and requires zero errors by default. Select offline within one workload and CPU report. llama.cpp handles batching and KV reuse. Automatic switching between live backends needs evidence that its benefits exceed cold-start and cache costs.

## Run the full stack

Use a clean checkout on x86-64 Linux with Docker Compose v2, Bash, curl, unzip, Python 3.12 and a compatible CPU. On Windows use a Linux environment such as WSL2 with Docker integration for this path. Native Windows instructions follow below. The setup downloads llama.cpp b5046 and checks the GGUF SHA-256. The runtime directory persists across restarts and is mounted read-only.

```bash
bash scripts/runtime.sh
docker compose up --build -d --wait
curl -N http://127.0.0.1:8000/generate -H 'Content-Type: application/json' \
  -d '{"task":"polarity","prompt":"The concert was wonderful.","cache_prompt":true,"max_tokens":16}'
```

Open [Grafana](http://127.0.0.1:3000) or [Prometheus](http://127.0.0.1:9090). Send traffic for at least two scrapes to populate rate panels. The dashboard tracks gateway latency, TTFT, TPOT, outcomes, token rates, active and queued requests, gateway CPU and RSS, and backend KV occupancy when exported. Occupancy does not measure cache hits. Input counts use the server's tokens_evaluated field. Each admitted or capacity-rejected request has an X-Request-ID and a JSON outcome event in the gateway logs. Stream consumers must check the final done event because HTTP status is fixed once streaming starts.

| Compose setting | Default | Purpose |
|---|---|---|
| THREADS / SLOTS | 4 / 4 | CPU workers and parallel sequences sharing a 2,048-token context |
| INFER_CAPACITY / INFER_QUEUE | 8 / 8 | Maximum active and waiting requests per gateway process |
| INFER_TIMEOUT | 20 | Total deadline in seconds including queue time |
| INFER_RPM | 0 | Process-wide rolling 60-second limit, disabled at zero |
| INFER_PREFIX | compact | Set to original to restore the longer demonstrations |
| MODEL_FILE | SmolLM2-360M-Instruct-Q4_K_M.gguf | Filename under runtime. Other models need compatible prompting and separate evaluation |

Set overrides in a local .env before starting Compose. The standalone gateway also accepts INFER_BACKEND and INFER_STRUCTURED_BACKEND for separate generation and short-answer servers. Keep the stack on loopback. Grafana has anonymous viewer access and the gateway has no user authentication. Stop with `docker compose down`. Prometheus data stays in a named volume.

### Overload and recovery

[Real Compose test](https://github.com/igulati123/inferscale-ai/actions/runs/49756421719) · [HTTP traces](benchmarks/v2/traffic.json)

| Traffic | Completed | HTTP 429 | Median completion | Median rejection |
|---|---:|---:|---:|---:|
| Two rounds of 2 | 4 | 0 | 758 ms | — |
| Burst of 32 | 16 | 16 | 3,517 ms | 43 ms |
| Five consecutive rounds of 32 | 80 | 80 | 3,534 ms | 41 ms |

This test used the earlier two-slot setting (SLOTS=2). The gateway bounded pending work and shed half the traffic during overload. Active and queued gauges returned to zero, and a subsequent request succeeded. This is a short closed-loop stress test with a repeated 24-token request. Rejections are visible to clients and must be included when estimating reliability at overload. Use bounded retries with backoff. The native benchmark error budget applies to supported traffic only.

### Reproduce and verify

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
python -m pytest -q --cov=inferscale.api --cov=inferscale.optimize --cov-fail-under=85
python scripts/smoke.py  # requires the running Compose stack
docker compose down
python -m inferscale.optimize benchmarks/v2/slots.json --clients 4 --ttft-ms 1000 --memory-mib 600 --min-quality 0.90
export LD_LIBRARY_PATH="$PWD/runtime/bin"
cpu=$(awk -F ': ' '/model name/{print $2; exit}' /proc/cpuinfo)
for stage in tune validate load generation slots; do
  python -m inferscale.sweep "$stage" --hardware "$cpu" --server runtime/bin/llama-server \
    --model runtime/SmolLM2-360M-Instruct-Q4_K_M.gguf --output "measurements/$stage.json"
done
python -m inferscale.results measurements
```

The [CPU workflow](.github/workflows/measure.yml) can also run all five stages manually. CI runs Ruff, mypy, mocked tests and coverage on Windows and Linux, then builds and exercises the four containers with the real model. The integration test checks streaming, overload, recovery, Prometheus scrapes and Grafana dashboard provisioning.

## Earlier Windows results on the Core Ultra 5 226V

### Short-answer accuracy on unseen prompts

**Structured decoding raised exact-match accuracy from 29.7% to 93.8%** on the same 64 fresh prompts, crossing the 80% quality target. The model, quantization, hardware, two serving slots, four clients, token limit, and exact-match scorer stayed fixed. Each mode processed all 64 prompts twice. Both trials of the new mode scored 60/64.

| Confirmation metric | Plain | Structured |
|---|---:|---:|
| Exact match | 29.7% | 93.8% |
| Completed requests/s | 5.18 | 8.11 |
| p95 time to first token | 793 ms | 1,062 ms |
| Peak sampled RSS | 436 MiB | 442 MiB |
| Request failures | 0/128 | 0/128 |

The caller declares the task. For polarity classification, the model chooses between two legal labels. For single-word extraction, the grammar allows words copied from the input, including distractors. A shared prefix shows four worked examples and can be reused across tasks. The model selects the answer; the serving code has no access to the reference labels. Omit the task field for ordinary generation.

The shorter answers increased completed requests per second. Tail latency still matters: the structured mode exceeded the original 1,000 ms first-token budget by 62 ms, so it passes the quality, reliability and memory requirements but does not qualify under all four constraints together. These results cover two short-answer tasks on one CPU.

The first held-out suite became development data once its errors informed the fix. The new prompts and implementation were committed together before either mode ran on the confirmation set (commit `1b460ea`). Modes ran sequentially, so laptop conditions can affect timing comparisons.

[Confirmation prompts](inferscale/confirmation.json) · [Plain outputs](benchmarks/confirmation-plain.json) · [Structured outputs](benchmarks/confirmation-structured.json)

Example API request:

```json
{"task":"polarity","prompt":"Classify the review: The seats were very comfortable.","max_tokens":16,"cache_prompt":true}
```

After the Windows setup below, run the paired comparison from the repository root:

```powershell
$common = @('--holdout','--suite','confirmation','--clients','4','--repeats','2','--server','runtime/b5046/llama-server.exe','--models','runtime/SmolLM2-360M-Instruct-Q4_K_M.gguf','--hardware','Intel Core Ultra 5 226V')
.\.venv\Scripts\python.exe -m inferscale.bench @common --output benchmarks/repeat-plain.json
.\.venv\Scripts\python.exe -m inferscale.bench @common --structured --output benchmarks/repeat-structured.json
```

### Original validation before structured decoding

**Result: the configuration passed the serving budgets and missed the quality floor.** The original eight-prompt benchmark selected the 4-bit model with two serving slots and caching. Before validation, the model hash, configuration and 64 new labeled prompts were frozen in commit `312a4dd`. Each of two independently warmed trials sent every new prompt once in shuffled order using four concurrent clients. The excluded warm-up used an original development prompt.

| Held-out metric | Budget | Observed |
|---|---:|---:|
| p95 time to first token | ≤1,000 ms | 788 ms |
| Peak sampled process memory | ≤600 MiB | 436 MiB |
| Failed requests | 0 | 0 of 128 |
| Normalized exact match | ≥80% | **21/64 (32.8%) in each trial** |

The two trials measured 37.3 aggregate output tokens/s (median). Across both trials, extraction scored 34.4% and sentiment classification scored 31.3%. Some extraction responses included the requested value inside a longer sentence, which breaks the exact-output contract. Some sentiment predictions gave the wrong label. The suite changes phrasing as well as examples, so the observed accuracy drop cannot be attributed solely to caching, quantization or any one prompt change.

For this workload the optimizer returns **no qualifying configuration among the candidates validated**. Only the original winner was evaluated on the held-out set. All 18 development measurements remain available below.

[Held-out prompts and labels](inferscale/holdout.json) · [Per-request outputs and timings](benchmarks/heldout.json)

Replay the decision directly from the saved traces:

```shell
python -m inferscale.optimize benchmarks/heldout.json --clients 4 --ttft-ms 1000 --memory-mib 600 --min-quality 0.8
```

After completing the Windows setup below, reproduce the experiment from the repository root:

```powershell
.\.venv\Scripts\python.exe -m inferscale.bench --holdout --clients 4 --repeats 2 --server runtime/b5046/llama-server.exe --models runtime/SmolLM2-360M-Instruct-Q4_K_M.gguf --hardware "Intel Core Ultra 5 226V" --output benchmarks/heldout-repeat.json
```

### Configuration selection on the development benchmark

For **four concurrent clients**, a **1,000 ms p95 time-to-first-token budget**, **600 MiB sampled process memory**, **80% exact-match accuracy** and zero failed requests, the optimizer selected **Q4_K_M, two serving slots, prompt caching enabled**.

| Four-client configuration | Output tokens/s | p95 first token | Peak sampled RSS | Exact match |
|---|---:|---:|---:|---:|
| Q4_K_M · two slots · cache off | 21.2 | 985 ms | 434 MiB | 7/8 |
| Q4_K_M · two slots · cache on | **27.8** | **572 ms** | **434 MiB** | **7/8** |
| Q8_0 · two slots · cache on | 33.8 | 475 ms | 524 MiB | 6/8 |

The faster Q8_0 run missed the quality floor by one answer on this small suite. With a 100 ms first-token budget, none of the tested four-client configurations qualified. Both decisions can be reproduced from the checked-in traces with Python 3.12 and the standard library.

```shell
python -m inferscale.optimize benchmarks/local.json --clients 4 --ttft-ms 1000 --memory-mib 600 --min-quality 0.8
python -m inferscale.optimize benchmarks/local.json --clients 4 --ttft-ms 100 --memory-mib 600 --min-quality 0.8
```

![Measured throughput and p95 first-token latency by client count](benchmarks/local.png)

[Raw request traces](benchmarks/local.json) · [Full comparison table](benchmarks/local.csv)

## Run on Windows

From a clone of this repository, set up Python 3.12 and the pinned CPU runtime. The setup script downloads about 680 MB, verifies the files with SHA-256, and places them under the ignored `runtime` directory.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\scripts\setup-windows.ps1
.\runtime\b5046\llama-server.exe -m .\runtime\SmolLM2-360M-Instruct-Q4_K_M.gguf -ngl 0 -t 4 -tb 4 -np 2 -c 1024 --port 8081
```

In a second terminal, start the gateway from the same directory.

```powershell
.\.venv\Scripts\python.exe -m uvicorn inferscale.api:app --host 127.0.0.1 --port 8000
```

Open [the interactive API](http://127.0.0.1:8000/docs) or send a request in PowerShell.

```powershell
Invoke-RestMethod http://127.0.0.1:8000/generate -Method Post -ContentType 'application/json' -Body '{"prompt":"Reply with only the city. City: Paris.","max_tokens":16,"cache_prompt":true}'
```

The response uses newline-delimited JSON. Text events contain generated fragments. The final event includes the backend token count and decode time. A mid-stream failure produces an error event. The gateway exposes liveness at `/health`, backend readiness at `/ready`, and Prometheus-format outcome counters at `/metrics`. It admits up to eight requests and enforces a 90-second deadline. The default bind addresses are for local use.

## Reproduce the original experiment

The runner starts its own gateway and backend on loopback ports 8765 and 8766. Use a separate output filename to preserve the published run.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m inferscale.bench --server runtime/b5046/llama-server.exe --models runtime/SmolLM2-360M-Instruct-Q4_K_M.gguf runtime/SmolLM2-360M-Instruct-Q8_0.gguf --hardware "Intel Core Ultra 5 226V" --output benchmarks/repeat.json
.\.venv\Scripts\python.exe -m inferscale.report benchmarks/repeat.json
```

Use your actual CPU name when running elsewhere. On Linux, supply a compatible llama-server executable and the same GGUF files. To package the gateway, build the Dockerfile and set `INFER_BACKEND` to the URL of a reachable llama-server instance. These earlier traces were collected on native Windows. See the Linux and Compose results above for the new studies. GPU inference remains untested.

## Measurement notes

- **576 requests across 18 configurations.** Two quantizations, three slot/cache settings, and one, two or four clients. Each configuration ran two independently warmed trials of 16 requests. The server restarted before each trial. Each trial replayed eight prompts twice in seeded, shuffled order.
- **Latency and throughput.** First-token time runs from request start to the first nonempty text at the client. End-to-end latency includes stream completion. TPOT estimates time after the first fragment per remaining output token. The runner also records backend decode time. Aggregate tokens/s divides successful generated tokens by elapsed workload time and takes the median across trials.
- **Memory and quality.** Memory is the maximum sampled sum of gateway and backend process-tree RSS, polled every 50 ms. Extraction and sentiment labels use normalized exact match. Failures count against accuracy and reliability. Sampled RSS may miss brief peaks or count shared pages twice.
- **Scope.** Repeated short prompts favor prefix reuse. The eight unique examples make quality differences easy to inspect, and 32 requests per setting make p99 exploratory. Configuration order was fixed, so laptop temperature and background activity can affect comparisons. These results describe this workload on one CPU.

The release uses llama.cpp build b5046, four CPU inference threads, 512 context tokens per slot, greedy decoding and a 16-token output limit. Model hashes, runtime build details and per-request measurements are in the raw report. [Runtime release](https://github.com/ggml-org/llama.cpp/releases/tag/b5046) · [Pinned model revision](https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/tree/7be6f65f1db715fe5dc5a4634c0d459b4eed42ec)
