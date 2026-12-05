"""Stage timing helper: records wall time into a dict AND opens an OpenTelemetry span
(no-op until the SDK is configured in src/telemetry/setup.py). Never put PHI in attributes."""
from __future__ import annotations

import time
from contextlib import contextmanager

from opentelemetry import trace

tracer = trace.get_tracer("healthcare-graph-rag")


@contextmanager
def stage(timings: dict, name: str, **attrs):
    t0 = time.perf_counter()
    with tracer.start_as_current_span(f"rag.{name}") as span:
        for k, v in attrs.items():
            span.set_attribute(k, v)
        try:
            yield span
        finally:
            timings[name] = round((time.perf_counter() - t0) * 1000, 2)
            span.set_attribute("rag.duration_ms", timings[name])
