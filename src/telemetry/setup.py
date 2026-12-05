"""OpenTelemetry SDK bootstrap.

Server traces and metrics are exported over standard OTLP/HTTP (protobuf) to an OTLP endpoint.
By default that endpoint is this app's own receiver (`/otlp`, see receiver.py), which also accepts
the browser SDK's OTLP/JSON, and persists spans/metrics under data/telemetry/. Set
OTEL_EXPORTER_OTLP_ENDPOINT to point at any external OTLP collector instead.
Scripts without a server use a file exporter (same JSONL schema)."""
from __future__ import annotations

import os

from opentelemetry import metrics, trace
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

_done = False


def init_telemetry(service: str = "graph-rag-api", endpoint: str | None = None, export_interval_ms: int = 5000) -> None:
    global _done
    if _done:
        return
    endpoint = endpoint or os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    res = Resource.create({"service.name": service, "service.version": "0.1.0", "deployment.environment": "local"})
    tp = TracerProvider(resource=res)
    if endpoint:
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        tp.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"), schedule_delay_millis=1000))
        reader = PeriodicExportingMetricReader(OTLPMetricExporter(endpoint=f"{endpoint}/v1/metrics"), export_interval_millis=export_interval_ms)
    else:
        from src.telemetry.file_exporters import FileMetricExporter, FileSpanExporter

        tp.add_span_processor(BatchSpanProcessor(FileSpanExporter(), schedule_delay_millis=1000))
        reader = PeriodicExportingMetricReader(FileMetricExporter(), export_interval_millis=export_interval_ms)
    trace.set_tracer_provider(tp)
    metrics.set_meter_provider(MeterProvider(resource=res, metric_readers=[reader]))
    _done = True


def instrument_app(app) -> None:
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
    from opentelemetry.instrumentation.redis import RedisInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls="otlp/.*,healthz,static/.*", exclude_spans=["send", "receive"])
    HTTPXClientInstrumentor().instrument()
    RedisInstrumentor().instrument()
