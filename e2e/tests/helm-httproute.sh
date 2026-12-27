#!/bin/sh
set -eu

CHART=${1:-/src/helm}
PREVIEW_VALUES=${2:-/src/e2e/k8s/preview-values.yaml}
WORK=${TMPDIR:-/tmp}/home-app-helm-test-$$
mkdir -p "$WORK"
trap 'rm -rf "$WORK"' EXIT INT TERM

render() {
  name=$1
  shift
  helm template home-app-e2e "$CHART" "$@" >"$WORK/$name.yaml"
}

assert_kind() {
  file=$1
  kind=$2
  grep -q "^kind: $kind$" "$file"
}

assert_no_ingress_kind() {
  file=$1
  if grep -Eq '^kind: (HTTPRoute|ProxySettingsPolicy)$' "$file"; then
    echo "unexpected ingress resource in $file" >&2
    exit 1
  fi
}

# No httproute.enabled override: the backward-compatible default is true.
render default \
  --set httproute.parentRef.name=e2e-gateway \
  --set httproute.backendTimeout=180s
assert_kind "$WORK/default.yaml" HTTPRoute
assert_kind "$WORK/default.yaml" ProxySettingsPolicy

# Explicitly enabled renders both resources.
render enabled \
  --set httproute.enabled=true \
  --set httproute.parentRef.name=e2e-gateway \
  --set httproute.backendTimeout=180s
assert_kind "$WORK/enabled.yaml" HTTPRoute
assert_kind "$WORK/enabled.yaml" ProxySettingsPolicy

# Disabled renders neither resource, even with a timeout and no parentRef.
render disabled \
  --set httproute.enabled=false \
  --set httproute.parentRef.name= \
  --set httproute.backendTimeout=180s
assert_no_ingress_kind "$WORK/disabled.yaml"

# The supplied preview must be private and must not request persistent volumes.
if [ -f "$PREVIEW_VALUES" ]; then
  render preview -f "$PREVIEW_VALUES"
  assert_no_ingress_kind "$WORK/preview.yaml"
  if grep -q '^kind: PersistentVolumeClaim$' "$WORK/preview.yaml"; then
    echo "unexpected PersistentVolumeClaim in preview render" >&2
    exit 1
  fi
fi

echo "Helm HTTPRoute default/enabled/disabled and preview render assertions passed"
