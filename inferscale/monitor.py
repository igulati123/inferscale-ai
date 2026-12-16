import json
import logging
import time

import psutil
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

events = logging.getLogger("inferscale.requests")
events.setLevel(logging.INFO)
events.propagate = False
if not events.handlers:
    events.addHandler(logging.StreamHandler())


class Monitor:
    latency: Histogram
    ttft: Histogram
    tpot: Histogram

    def __init__(self):
        reg = self.registry = CollectorRegistry()
        self.completed = Counter("inferscale_requests", "Generation outcomes", ["outcome"], registry=reg)
        self.tokens = Counter(
            "inferscale_tokens", "Tokens reported at completion", ["direction"], registry=reg
        )
        self.active = Gauge("inferscale_active", "In-flight requests", registry=reg)
        self.waiting = Gauge("inferscale_queue", "Waiting requests", registry=reg)
        proc = psutil.Process()
        Gauge("inferscale_rss_bytes", "Gateway RSS", registry=reg).set_function(
            lambda: proc.memory_info().rss
        )
        Gauge("inferscale_cpu_percent", "Gateway CPU percent", registry=reg).set_function(proc.cpu_percent)
        for key in ("latency", "ttft", "tpot"):
            setattr(
                self,
                key,
                Histogram(
                    f"inferscale_{key}_seconds",
                    key,
                    registry=reg,
                    buckets=(
                        0.005,
                        0.01,
                        0.025,
                        0.05,
                        0.1,
                        0.2,
                        0.3,
                        0.5,
                        0.75,
                        1,
                        1.25,
                        1.5,
                        2,
                        3,
                        5,
                        10,
                        30,
                        90,
                    ),
                ),
            )

    def record(self, request_id, start, outcome):
        elapsed = time.monotonic() - start
        self.completed.labels(outcome).inc()
        self.latency.observe(elapsed)
        events.info(
            json.dumps(dict(request_id=request_id, outcome=outcome, elapsed_ms=round(elapsed * 1000, 2)))
        )
