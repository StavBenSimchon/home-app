#!/bin/sh
set -eu

CHART=${1:-/src/helm}
PREVIEW_VALUES=${2:-/src/e2e/k8s/preview-values.yaml}
TEST_DIR=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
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

assert_private_preview() {
  "$TEST_DIR/assert-private-preview.sh" "$1"
}

# Parsed-YAML fixtures cover field ordering, flow style, anchors, safe/unsafe
# tags, duplicate keys, forbidden kinds, Service types, and embedded PVC usage.
for fixture in "$TEST_DIR"/fixtures/private-*.yaml; do
  assert_private_preview "$fixture"
done
for fixture in "$TEST_DIR"/fixtures/reject-*.yaml; do
  if assert_private_preview "$fixture" >/dev/null 2>&1; then
    echo "unsafe preview fixture was accepted: $fixture" >&2
    exit 1
  fi
done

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

# Disabled renders neither route resource and remains private with no PVCs.
render disabled \
  --set httproute.enabled=false \
  --set httproute.parentRef.name= \
  --set httproute.backendTimeout=180s \
  --set postgresql.primary.persistence.enabled=false \
  --set backend.persistence.enabled=false
assert_private_preview "$WORK/disabled.yaml"

# The supplied preview rejects public ingress/gateway resources, non-ClusterIP
# Services, and persistent volume claims.
if [ -f "$PREVIEW_VALUES" ]; then
  render preview -f "$PREVIEW_VALUES"
  assert_private_preview "$WORK/preview.yaml"
fi

echo "Helm route defaults and private-preview safety fixture/render assertions passed"
