# InferScale AI

InferScale will answer a deployment question: for a given workload and machine, which measured serving configuration delivers the most output tokens per second within a latency, memory and quality budget?

## Implementation plan

| Milestone | Build | Acceptance check |
|---|---|---|
| Local serving | A native Windows llama-server process, pinned SmolLM2-360M-Instruct GGUF, streaming FastAPI gateway with deadlines, cancellation, bounded admission, health and readiness | Generate real tokens over HTTP, release capacity on disconnect, and return a bounded error when the backend stops |
| Measurements | A seeded load generator, client-side timestamps, backend token counts, sampled process memory and a versioned task set for exact match and JSON validity | Recompute every summary from raw per-request records, including errors; exclude warm-ups and record sample counts |
| Experiments | Q4_K_M and Q8_0 from the same model revision; sweep server slots and concurrency separately; compare repeated and unique prefixes | Match the prompt set, decoding settings, output limits and hardware. Repeat trials and record cache state. Keep failures in the denominator |
| Optimizer | Filter by machine, workload, memory, quality, failure rate and p95 time to first token; maximize measured aggregate output tokens/s | Explain the selected configuration, missing evidence and infeasible constraints. Never extrapolate across unmeasured workloads |
| Portfolio release | Windows and Linux instructions, container, CI, test fixtures, measured charts, engineering case study and two evidence-backed resume bullets | Reproduce a recommendation from a clean checkout and trace it to the original requests |

## First experiment

Run one local CPU server with four inference threads, one slot and a bounded context. Pin the runtime release and model revision and record file hashes. Warm the model, issue one real streaming request, capture the first nonempty generated content and reconcile the final generated-token count with the backend. Then test concurrency 1, 2 and 4 using identical prompt sets. Expand toward 10 only after checking memory, queueing and error rates.

Use short extraction and classification tasks with deterministic scoring. Report quality by task, median throughput across repeats, request-level latency percentiles and the number of samples behind each percentile. Mark p99 from small samples as exploratory. Define throughput as total successful output tokens divided by elapsed workload time. Keep backend compute time separate from client-observed latency.

The first optimizer demonstration should show both a feasible choice and a latency budget that none of the measured candidates satisfies.

## Execution environments

The local baseline targets Python 3.12 and the native Windows x64 CPU build of llama.cpp. Intel Arc acceleration is a later compatibility experiment. A separate Linux GPU run can exercise the same workloads against vLLM if free hardware becomes available. Record each backend and hardware combination as its own experiment.

## Runtime references

- [llama.cpp releases](https://github.com/ggml-org/llama.cpp/releases)
- [Pinned SmolLM2 quantizations](https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/tree/7be6f65f1db715fe5dc5a4634c0d459b4eed42ec)
- [vLLM installation](https://docs.vllm.ai/en/latest/getting_started/installation/)
