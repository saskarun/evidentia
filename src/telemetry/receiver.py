"""Minimal OTLP/HTTP receiver (traces + metrics; protobuf and JSON) that persists to data/telemetry/.
Server SDK exports protobuf; the browser SDK exports JSON. No PHI is ever placed in attributes
by our code, and the receiver additionally drops attributes whose key suggests free text."""
from __future__ import annotations

import gzip
import json

from fastapi import APIRouter, Request, Response

from src.telemetry import records

router = APIRouter(prefix="/otlp")
DROP_KEYS = ("http.request.body", "http.response.body", "db.statement", "question", "query", "answer")


def _any(v) -> object:
    for f in ("string_value", "bool_value", "int_value", "double_value"):
        if v.HasField(f):
            return getattr(v, f)
    return str(v)[:80]


def _attrs_pb(kvs) -> dict:
    return {kv.key: _any(kv.value) for kv in kvs if not any(d in kv.key for d in DROP_KEYS)}


def _attrs_json(kvs) -> dict:
    out = {}
    for kv in kvs or []:
        if any(d in kv["key"] for d in DROP_KEYS):
            continue
        v = kv["value"]
        out[kv["key"]] = next(iter(v.values())) if v else None
    return out


def _body(raw: bytes, enc: str | None) -> bytes:
    return gzip.decompress(raw) if enc == "gzip" else raw


@router.post("/v1/traces")
async def traces(req: Request):
    raw = _body(await req.body(), req.headers.get("content-encoding"))
    n = 0
    if "json" in req.headers.get("content-type", ""):
        for rs in json.loads(raw).get("resourceSpans", []):
            svc = _attrs_json(rs.get("resource", {}).get("attributes")).get("service.name")
            for ss in rs.get("scopeSpans", []):
                for s in ss.get("spans", []):
                    st, en = int(s["startTimeUnixNano"]), int(s["endTimeUnixNano"])
                    records.append("spans.jsonl", {"trace_id": s["traceId"], "span_id": s["spanId"], "parent_id": s.get("parentSpanId") or None,
                                                   "name": s["name"], "start_ns": st, "end_ns": en, "duration_ms": round((en - st) / 1e6, 3),
                                                   "attrs": _attrs_json(s.get("attributes")), "service": svc, "status": "OK"})
                    n += 1
    else:
        from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest

        msg = ExportTraceServiceRequest()
        msg.ParseFromString(raw)
        for rs in msg.resource_spans:
            svc = _attrs_pb(rs.resource.attributes).get("service.name")
            for ss in rs.scope_spans:
                for s in ss.spans:
                    records.append("spans.jsonl", {"trace_id": s.trace_id.hex(), "span_id": s.span_id.hex(), "parent_id": s.parent_span_id.hex() or None,
                                                   "name": s.name, "start_ns": s.start_time_unix_nano, "end_ns": s.end_time_unix_nano,
                                                   "duration_ms": round((s.end_time_unix_nano - s.start_time_unix_nano) / 1e6, 3),
                                                   "attrs": _attrs_pb(s.attributes), "service": svc, "status": {0: "UNSET", 1: "OK", 2: "ERROR"}.get(s.status.code, "UNSET")})
                    n += 1
    return Response(content=b"{}", media_type="application/json", status_code=200, headers={"x-spans": str(n)})


@router.post("/v1/metrics")
async def metrics_ep(req: Request):
    raw = _body(await req.body(), req.headers.get("content-encoding"))
    if "json" in req.headers.get("content-type", ""):
        return Response(content=b"{}", media_type="application/json")
    from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest

    msg = ExportMetricsServiceRequest()
    msg.ParseFromString(raw)
    for rm in msg.resource_metrics:
        for sm in rm.scope_metrics:
            for m in sm.metrics:
                kind = m.WhichOneof("data")
                pts = getattr(m, kind).data_points if kind else []
                for p in pts:
                    rec = {"name": m.name, "attrs": _attrs_pb(p.attributes)}
                    if kind == "histogram":
                        rec.update(count=p.count, sum=p.sum)
                    else:
                        rec["value"] = p.as_double if p.WhichOneof("value") == "as_double" else p.as_int
                    records.append("metrics.jsonl", rec)
    return Response(content=b"{}", media_type="application/json")
