# InferScale AI

InferScale serves a quantized language model and selects a serving configuration against latency, memory and quality budgets. The gateway streams output from llama.cpp. A closed-loop load generator measures the service over HTTP, and a Python optimizer ranks only configurations measured on the requested workload and hardware.

## Short-answer accuracy on unseen prompts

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

## Original validation before structured decoding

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

## Configuration selection on the development benchmark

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

## Architecture

```mermaid
flowchart LR
  Client[Client or load generator] --> Gateway[FastAPI streaming gateway]
  Gateway --> Engine[llama.cpp CPU server]
  Engine --> Model[SmolLM2 GGUF]
  Client --> Traces[Per-request JSON traces]
  Traces --> Compare[Latency, throughput and quality report]
  Compare --> Optimizer[Constraint filter and throughput ranking]
```

llama.cpp implements inference, parallel serving slots and prefix reuse. InferScale implements admission control, stream handling, the workload runner, scoring, measurements and constrained selection.

## Reproduce the experiment

The runner starts its own gateway and backend on loopback ports 8765 and 8766. Use a separate output filename to preserve the published run.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m inferscale.bench --server runtime/b5046/llama-server.exe --models runtime/SmolLM2-360M-Instruct-Q4_K_M.gguf runtime/SmolLM2-360M-Instruct-Q8_0.gguf --hardware "Intel Core Ultra 5 226V" --output benchmarks/repeat.json
.\.venv\Scripts\python.exe -m inferscale.report benchmarks/repeat.json
```

Use your actual CPU name when running elsewhere. On Linux, supply a compatible llama-server executable and the same GGUF files. To package the gateway, build the Dockerfile and set `INFER_BACKEND` to the URL of a reachable llama-server instance. The recorded experiments used native Windows. Docker and GPU inference are unverified in this release.

## Measurement notes

- **576 requests across 18 configurations.** Two quantizations, three slot/cache settings, and one, two or four clients. Each configuration ran two independently warmed trials of 16 requests. The server restarted before each trial. Each trial replayed eight prompts twice in seeded, shuffled order.
- **Latency and throughput.** First-token time runs from request start to the first nonempty text at the client. End-to-end latency includes stream completion. TPOT estimates time after the first fragment per remaining output token. The runner also records backend decode time. Aggregate tokens/s divides successful generated tokens by elapsed workload time and takes the median across trials.
- **Memory and quality.** Memory is the maximum sampled sum of gateway and backend process-tree RSS, polled every 50 ms. Extraction and sentiment labels use normalized exact match. Failures count against accuracy and reliability. Sampled RSS may miss brief peaks or count shared pages twice.
- **Scope.** Repeated short prompts favor prefix reuse. The eight unique examples make quality differences easy to inspect, and 32 requests per setting make p99 exploratory. Configuration order was fixed, so laptop temperature and background activity can affect comparisons. These results describe this workload on one CPU.

The release uses llama.cpp build b5046, four CPU inference threads, 512 context tokens per slot, greedy decoding and a 16-token output limit. Model hashes, runtime build details and per-request measurements are in the raw report. [Runtime release](https://github.com/ggml-org/llama.cpp/releases/tag/b5046) · [Pinned model revision](https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/tree/7be6f65f1db715fe5dc5a4634c0d459b4eed42ec)
