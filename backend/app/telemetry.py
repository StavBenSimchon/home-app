"""OpenTelemetry auto-instrumentation configuration with payload hygiene.

The production image selects these classes with OTEL_PYTHON_DISTRO and
OTEL_PYTHON_CONFIGURATOR.  The distro also implements OTEL_SDK_DISABLED because
the upstream Python auto-instrumentation entry point does not honor it itself.
"""

import os
import re
from collections.abc import Mapping
from typing import Any

from opentelemetry.distro import (
    OTEL_LOGS_EXPORTER,
    OTEL_METRICS_EXPORTER,
    OTEL_TRACES_EXPORTER,
    OpenTelemetryConfigurator,
    OpenTelemetryDistro,
)
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import Status

_OTEL_SDK_DISABLED = "OTEL_SDK_DISABLED"
_OTEL_CONFIG_FILE = "OTEL_CONFIG_FILE"

# Only low-cardinality operational metadata survives export. In particular,
# URLs, query strings, SQL text, headers, user IDs, and free-form attributes are
# deliberately not in this allowlist.
_SPAN_ATTRIBUTES = frozenset(
    {
        "db.operation",
        "db.sql.operation",
        "db.system",
        "error.type",
        "http.flavor",
        "http.method",
        "http.request.method",
        "http.request.method_original",
        "http.response.status_code",
        "http.route",
        "http.scheme",
        "http.status_code",
        "network.protocol.name",
        "network.protocol.version",
    }
)
_RESOURCE_ATTRIBUTES = frozenset(
    {
        "deployment.environment",
        "deployment.environment.name",
        "service.name",
        "service.namespace",
        "service.version",
        "telemetry.auto.version",
    }
)
_RESOURCE_PREFIXES = ("telemetry.sdk.",)
_HTTP_METHOD = re.compile(r"[A-Z]{1,20}")


def _tracing_disabled() -> bool:
    return os.environ.get(_OTEL_SDK_DISABLED, "").lower() == "true"


def _filtered_attributes(
    attributes: Mapping[str, Any], allowed: frozenset[str]
) -> dict[str, Any]:
    return {key: value for key, value in attributes.items() if key in allowed}


def _filtered_resource(resource: Resource) -> Resource:
    attributes = {
        key: value
        for key, value in resource.attributes.items()
        if key in _RESOURCE_ATTRIBUTES or key.startswith(_RESOURCE_PREFIXES)
    }
    # Avoid Resource.create here: its environment detector would read the
    # original OTEL_RESOURCE_ATTRIBUTES again and reintroduce filtered values.
    return Resource(attributes, schema_url=resource.schema_url)


def _safe_span_name(span: ReadableSpan, attributes: Mapping[str, Any]) -> str:
    method = attributes.get("http.request.method") or attributes.get("http.method")
    if isinstance(method, str) and _HTTP_METHOD.fullmatch(method):
        route = attributes.get("http.route")
        if isinstance(route, str) and route and len(route) <= 200 and "?" not in route:
            return f"{method} {route}"
        return method

    # Database and other instrumentation span names can contain statement or
    # path fragments. The instrumentation scope is stable and low cardinality.
    scope = span.instrumentation_scope
    return scope.name if scope is not None else "instrumented"


def _sanitize_span(span: ReadableSpan) -> ReadableSpan:
    attributes = _filtered_attributes(span.attributes, _SPAN_ATTRIBUTES)
    return ReadableSpan(
        name=_safe_span_name(span, attributes),
        context=span.context,
        parent=span.parent,
        resource=_filtered_resource(span.resource),
        attributes=attributes,
        # Exception messages, event attributes, and link attributes can contain
        # request, SQL, or user payloads. Trace context itself is preserved.
        events=(),
        links=(),
        kind=span.kind,
        instrumentation_scope=span.instrumentation_scope,
        # Keep the status code, but not a free-form exception description.
        status=Status(span.status.status_code),
        start_time=span.start_time,
        end_time=span.end_time,
    )


class SanitizingBatchSpanProcessor(BatchSpanProcessor):
    """Sanitize a copy immediately before the normal batching/export path."""

    def on_end(self, span: ReadableSpan) -> None:
        super().on_end(_sanitize_span(span))


class HomeAppDistro(OpenTelemetryDistro):
    """Honor the SDK opt-out for both configuration and instrumentor loading."""

    def _configure(self, **kwargs: Any) -> None:
        if _tracing_disabled():
            os.environ[OTEL_TRACES_EXPORTER] = "none"
            os.environ[OTEL_METRICS_EXPORTER] = "none"
            os.environ[OTEL_LOGS_EXPORTER] = "none"
            return
        super()._configure(**kwargs)

    def load_instrumentor(self, entry_point: Any, **kwargs: Any) -> None:
        if not _tracing_disabled():
            super().load_instrumentor(entry_point, **kwargs)


class HomeAppConfigurator(OpenTelemetryConfigurator):
    """Install payload sanitization ahead of every configured OTLP exporter."""

    def _configure(self, **kwargs: Any) -> None:
        if _tracing_disabled():
            return
        if os.environ.get(_OTEL_CONFIG_FILE):
            raise RuntimeError(
                "OTEL_CONFIG_FILE is not supported because it could bypass span sanitization"
            )
        kwargs["export_span_processor"] = SanitizingBatchSpanProcessor
        super()._configure(**kwargs)
