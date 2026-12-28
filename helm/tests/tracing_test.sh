#!/bin/sh
set -eu

workdir=$(mktemp -d)
trap 'rm -rf "$workdir"' EXIT INT TERM

helm template ci helm --namespace ci \
  -f .github/ci/helm-values.yaml > "$workdir/default.yaml"
helm template ci helm --namespace ci \
  -f .github/ci/helm-values.yaml \
  -f .github/ci/helm-tracing-values.yaml > "$workdir/enabled.yaml"

assert_env() {
  file=$1
  name=$2
  expected=$3
  if ! grep -F -A1 -- "- name: $name" "$file" | grep -F "value: \"$expected\"" >/dev/null; then
    echo "missing $name=$expected in $file" >&2
    exit 1
  fi
}

assert_absent() {
  file=$1
  name=$2
  if grep -F -- "- name: $name" "$file" >/dev/null; then
    echo "unexpected $name in $file" >&2
    exit 1
  fi
}

assert_env "$workdir/default.yaml" OTEL_SDK_DISABLED true
assert_env "$workdir/default.yaml" OTEL_TRACES_EXPORTER none
assert_env "$workdir/default.yaml" OTEL_METRICS_EXPORTER none
assert_env "$workdir/default.yaml" OTEL_LOGS_EXPORTER none
assert_env "$workdir/default.yaml" OTEL_PYTHON_DISTRO home_app
assert_env "$workdir/default.yaml" OTEL_PYTHON_CONFIGURATOR home_app
assert_absent "$workdir/default.yaml" OTEL_SERVICE_NAME
assert_absent "$workdir/default.yaml" OTEL_EXPORTER_OTLP_ENDPOINT
assert_absent "$workdir/default.yaml" OTEL_EXPORTER_OTLP_PROTOCOL
assert_absent "$workdir/default.yaml" OTEL_TRACES_SAMPLER

assert_env "$workdir/enabled.yaml" OTEL_SDK_DISABLED false
assert_env "$workdir/enabled.yaml" OTEL_TRACES_EXPORTER otlp
assert_env "$workdir/enabled.yaml" OTEL_METRICS_EXPORTER none
assert_env "$workdir/enabled.yaml" OTEL_LOGS_EXPORTER none
assert_env "$workdir/enabled.yaml" OTEL_SERVICE_NAME home-app-backend
assert_env "$workdir/enabled.yaml" OTEL_EXPORTER_OTLP_PROTOCOL grpc
assert_env "$workdir/enabled.yaml" OTEL_EXPORTER_OTLP_ENDPOINT http://victoria-traces-collector.monitoring.svc.cluster.local:4317
assert_env "$workdir/enabled.yaml" OTEL_TRACES_SAMPLER parentbased_always_on

if grep -F OTEL_INSTRUMENTATION_HTTP_CAPTURE_HEADERS "$workdir/default.yaml" "$workdir/enabled.yaml" >/dev/null; then
  echo "HTTP header capture must remain unset" >&2
  exit 1
fi

if helm template ci helm --namespace ci \
  -f .github/ci/helm-values.yaml \
  -f .github/ci/helm-tracing-values.yaml \
  --set backend.tracing.sampler=parentbased_traceidratio >/dev/null 2>&1; then
  echo "an SDK ratio sampler must not be accepted silently" >&2
  exit 1
fi

if helm template ci helm --namespace ci \
  -f .github/ci/helm-values.yaml \
  -f .github/ci/helm-tracing-values.yaml \
  --set backend.tracing.endpoint='' >/dev/null 2>&1; then
  echo "OTLP tracing must require an explicit endpoint" >&2
  exit 1
fi

echo "Helm tracing opt-in, environment, and validation checks passed"
