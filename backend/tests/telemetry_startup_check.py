"""Executed under opentelemetry-instrument by test_telemetry.py."""

import asyncio

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from opentelemetry import trace
from opentelemetry.instrumentation.asyncpg import AsyncPGInstrumentor
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import (
    NonRecordingSpan,
    SpanKind,
    SpanContext,
    Status,
    StatusCode,
    TraceFlags,
    use_span,
)

from app.telemetry import SanitizingBatchSpanProcessor

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"
PARENT_ID = "00f067aa0ba902b7"

provider = trace.get_tracer_provider()
assert isinstance(provider, TracerProvider), type(provider)
assert provider.resource.attributes["service.name"] == "home-app-backend-test"

for instrumentor in (
    FastAPIInstrumentor(),
    HTTPXClientInstrumentor(),
    SQLAlchemyInstrumentor(),
    AsyncPGInstrumentor(),
):
    assert vars(instrumentor).get("_is_instrumented_by_opentelemetry") is True, type(instrumentor)

# parentbased_always_on samples new roots but honors an unsampled remote parent.
tracer = provider.get_tracer("telemetry-startup-check")
with tracer.start_as_current_span("root") as span:
    assert span.is_recording()
unsampled_parent = SpanContext(
    trace_id=int(TRACE_ID, 16),
    span_id=int(PARENT_ID, 16),
    is_remote=True,
    trace_flags=TraceFlags(0x00),
)
with use_span(NonRecordingSpan(unsampled_parent), end_on_exit=False):
    with tracer.start_as_current_span("unsampled-child") as span:
        assert not span.is_recording()

app = FastAPI()


@app.get("/items/{item_id}")
async def read_item(item_id: str) -> dict[str, str]:
    # Deliberately attempt to add payloads to verify the export boundary.
    span = trace.get_current_span()
    span.set_attribute("user.id", "private-user")
    span.set_attribute("db.statement", "SELECT private_payload")
    span.set_attribute("http.request.header.authorization", "Bearer private-token")
    span.add_event("private-event", {"request.body": "private-body"})
    span.set_status(Status(StatusCode.ERROR, "private status description"))
    return {"item_id": item_id}


async def exercise_fastapi() -> None:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get(
            "/items/private-user?query=private-query",
            headers={
                "traceparent": f"00-{TRACE_ID}-{PARENT_ID}-01",
                "tracestate": "vendor=opaqueValue",
            },
        )
        response.raise_for_status()


exporter = InMemorySpanExporter()
provider.add_span_processor(SanitizingBatchSpanProcessor(exporter))
asyncio.run(exercise_fastapi())
provider.force_flush()

server_spans = [span for span in exporter.get_finished_spans() if span.kind == SpanKind.SERVER]
assert len(server_spans) == 1, server_spans
span = server_spans[0]
assert span.context is not None
assert span.context.trace_id == int(TRACE_ID, 16)
assert span.parent is not None
assert span.parent.span_id == int(PARENT_ID, 16)
assert span.context.trace_state is not None
assert span.context.trace_state.get("vendor") == "opaqueValue"
assert span.name == "GET /items/{item_id}"
assert span.attributes["http.route"] == "/items/{item_id}"
assert span.attributes.get("http.request.method", span.attributes.get("http.method")) == "GET"
assert not (set(span.attributes) & {"user.id", "db.statement", "url.query", "url.path", "http.target"})
assert not any("header" in key for key in span.attributes)
assert span.events == ()
assert span.links == ()
assert span.status.description is None
assert span.resource.attributes["service.version"] == "1.2.3"
assert "host.id" not in span.resource.attributes
assert "user.id" not in span.resource.attributes

provider.shutdown()
print("telemetry startup, propagation, sampling, and sanitization checks passed")
