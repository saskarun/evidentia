// Browser OpenTelemetry: fetch instrumentation propagates `traceparent` so click → API → graph nodes is ONE trace.
// Spans carry only method/url/status; never message text (PHI safety).
import { trace, context } from "@opentelemetry/api";
import { WebTracerProvider } from "@opentelemetry/sdk-trace-web";
import { BatchSpanProcessor } from "@opentelemetry/sdk-trace-base";
import { OTLPTraceExporter } from "@opentelemetry/exporter-trace-otlp-http";
import { resourceFromAttributes } from "@opentelemetry/resources";
import { registerInstrumentations } from "@opentelemetry/instrumentation";
import { FetchInstrumentation } from "@opentelemetry/instrumentation-fetch";
import { ZoneContextManager } from "@opentelemetry/context-zone";

export function initOtel() {
  const provider = new WebTracerProvider({
    resource: resourceFromAttributes({ "service.name": "evidentia-web", "service.version": "0.1.0" }),
    spanProcessors: [new BatchSpanProcessor(new OTLPTraceExporter({ url: "/otlp/v1/traces" }), { scheduledDelayMillis: 1500 })],
  });
  provider.register({ contextManager: new ZoneContextManager() });
  registerInstrumentations({
    instrumentations: [new FetchInstrumentation({
      propagateTraceHeaderCorsUrls: [/.*/], ignoreUrls: [/\/otlp\//],
      applyCustomAttributesOnSpan: (span) => { span.setAttribute("app.component", "web"); },
    })],
  });
}

const tracer = () => trace.getTracer("evidentia-web");
/** Wrap a user action in a span so the fetches inside it become children (no content attributes). */
export async function withSpan<T>(name: string, attrs: Record<string, string | number | boolean>, fn: () => Promise<T>): Promise<T> {
  const span = tracer().startSpan(name, { attributes: attrs });
  try { return await context.with(trace.setSpan(context.active(), span), fn); }
  catch (e) { span.recordException(e as Error); throw e; }
  finally { span.end(); }
}
