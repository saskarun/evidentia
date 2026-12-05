"""File exporters (used when no OTLP endpoint is configured): same JSONL schema as the receiver."""
from __future__ import annotations

from opentelemetry.sdk.metrics.export import MetricExporter, MetricExportResult
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

from src.telemetry import records


def span_to_dict(s) -> dict:
    ctx = s.get_span_context()
    return {
        "trace_id": format(ctx.trace_id, "032x"), "span_id": format(ctx.span_id, "016x"),
        "parent_id": format(s.parent.span_id, "016x") if s.parent else None, "name": s.name,
        "start_ns": s.start_time, "end_ns": s.end_time, "duration_ms": round((s.end_time - s.start_time) / 1e6, 3),
        "attrs": {k: v for k, v in (s.attributes or {}).items()}, "service": s.resource.attributes.get("service.name"),
        "status": s.status.status_code.name,
    }


class FileSpanExporter(SpanExporter):
    def export(self, spans):
        for s in spans:
            records.append("spans.jsonl", span_to_dict(s))
        return SpanExportResult.SUCCESS

    def shutdown(self):
        pass


class FileMetricExporter(MetricExporter):
    def __init__(self):
        super().__init__()

    def export(self, metrics_data, timeout_millis: float = 10_000, **kw):
        for rm in metrics_data.resource_metrics:
            for sm in rm.scope_metrics:
                for m in sm.metrics:
                    for dp in m.data.data_points:
                        rec = {"name": m.name, "attrs": dict(dp.attributes or {})}
                        if hasattr(dp, "sum") and hasattr(dp, "count"):
                            rec.update(count=dp.count, sum=dp.sum)
                        else:
                            rec["value"] = dp.value
                        records.append("metrics.jsonl", rec)
        return MetricExportResult.SUCCESS

    def force_flush(self, timeout_millis: float = 10_000) -> bool:
        return True

    def shutdown(self, timeout_millis: float = 30_000, **kw):
        pass
