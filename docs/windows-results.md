# Windows benchmark archive

[Back to setup and reproduction](../README.md#run-on-windows)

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

[Confirmation prompts](../inferscale/confirmation.json) · [Plain outputs](../benchmarks/confirmation-plain.json) · [Structured outputs](../benchmarks/confirmation-structured.json)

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

[Held-out prompts and labels](../inferscale/holdout.json) · [Per-request outputs and timings](../benchmarks/heldout.json)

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

![Measured throughput and p95 first-token latency by client count](../benchmarks/local.png)

[Raw request traces](../benchmarks/local.json) · [Full comparison table](../benchmarks/local.csv)

