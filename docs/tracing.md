# Opt-in OpenTelemetry tracing

## Status and boundary

Tracing is **disabled by default**. The backend production image starts through
`opentelemetry-instrument`, but its custom distro honors `OTEL_SDK_DISABLED=true`
by skipping SDK configuration, instrumentor loading, and exporters. The Helm
chart renders that opt-out unless `backend.tracing.enabled=true`.

This application change does not make the collector live and does not claim
live ingestion, a dashboard, or an end-to-end trace. The intended collector is
defined by [home-infra PR #40](https://github.com/StavBenSimchon/home-infra/pull/40),
which must complete its own review and merge before enablement.

## Backend

The locked OpenTelemetry distro/exporter is `0.67b2` / `1.46.2`, with
instrumentation `0.67b2`. The containerized bootstrap selected compatible
FastAPI, HTTPX, SQLAlchemy, and asyncpg instrumentors while preserving the
existing pins: FastAPI `0.168.4`, HTTPX `0.27.2`, SQLAlchemy `2.0.59`, and
asyncpg `0.32.0`.

Dependencies were generated at development/build time with the upstream uv
workflow:

```sh
uv add opentelemetry-distro opentelemetry-exporter-otlp
uv run opentelemetry-bootstrap -a requirements | uv add --requirement -
```

The resulting `pyproject.toml` and `uv.lock` are committed. No mutable bootstrap
or dependency installation runs at container startup. The production CMD wraps
the existing single-worker Uvicorn process with `opentelemetry-instrument`.

The custom export processor allowlists low-cardinality method, route, status,
protocol, and database-operation metadata. It removes URL/path/query values,
SQL text, headers, credentials, user IDs, free-form attributes, resource
payloads, status descriptions, events, and links before batching. HTTP header
capture settings are intentionally unset. Collector-side deletion remains
useful defense in depth, not a substitute for this application boundary.

### Sampling and overhead

The chart accepts only `parentbased_always_on`; it does not silently select an
SDK ratio sampler. New local roots are therefore exported so the collector can
apply its deterministic **10% trace-ID sampling** consistently, while remote
parent sampling decisions are honored. This can substantially increase
application export, collector network, queue, and processing overhead because
the collector may discard approximately 90% of received traces. Parent/collector
sampling interactions can still yield incomplete traces and require live
review. Metrics and logs exporters remain `none`.

## Frontend propagation

`frontend/src/api.ts` uses `@opentelemetry/api` and the standard
`W3CTraceContextPropagator` from `@opentelemetry/core` to inject the **active**
context into same-origin API requests as `traceparent` and `tracestate`.

These are context/propagation libraries only: the frontend does not create
browser spans, install a browser tracer provider, or export to the ClusterIP
collector. A separately approved browser instrumentation setup must provide a
real active client-span context through `@opentelemetry/api`; without one, the
client sends no tracing headers. It must not reuse an arbitrary incoming parent
ID as though it were the active browser span.

Direct browser export to the cluster service is not supported. If browser spans
are later required, they need a separately reviewed same-origin proxy/exporter
path with its own privacy, sampling, and security design.

## home-infra enablement

After this chart and the changed images have completed the normal publish flow,
use this exact values snippet in the home-infra change:

```yaml
backend:
  tracing:
    enabled: true
    serviceName: home-app-backend
    tracesExporter: otlp
    protocol: grpc
    endpoint: http://victoria-traces-collector.monitoring.svc.cluster.local:4317
    sampler: parentbased_always_on
```

The chart renders these additional fixed settings:

```text
OTEL_SDK_DISABLED=false
OTEL_PYTHON_DISTRO=home_app
OTEL_PYTHON_CONFIGURATOR=home_app
OTEL_METRICS_EXPORTER=none
OTEL_LOGS_EXPORTER=none
```

For OTLP/HTTP instead, set `protocol: http/protobuf` and
`endpoint: http://victoria-traces-collector.monitoring.svc.cluster.local:4318/v1/traces`.
Do not add HTTP header-capture environment variables.

Enablement depends on home-infra PR #40 and follows the normal delivery boundary:
application PR review/merge, image and chart publication, a direct
`update-home-infra` commit and push to `home-infra/main`, then Argo CD
reconciliation. This PR does not edit home-infra, deploy, or approve production
enablement. Live OTLP
ingestion, trace continuity, sampling behavior, dashboards, and rollback must be
verified separately before claiming end-to-end tracing.
