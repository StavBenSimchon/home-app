#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
  echo "usage: $0 RENDERED_MANIFEST" >&2
  exit 2
fi

file=$1
if [ ! -f "$file" ]; then
  echo "manifest not found: $file" >&2
  exit 2
fi

# Helm output is YAML, but these safety invariants intentionally need only a
# small document/kind scanner. This keeps the check usable in the Helm image
# without downloading a YAML parser or contacting a cluster.
awk '
  function reject(message) {
    printf "%s: %s\n", FILENAME, message > "/dev/stderr"
    rejected = 1
    exit 1
  }

  /^---([[:space:]]|$)/ {
    in_service = 0
    next
  }

  /^[[:space:]]*kind:[[:space:]]*/ {
    kind = $0
    sub(/^[[:space:]]*kind:[[:space:]]*/, "", kind)
    sub(/[[:space:]]+#.*$/, "", kind)
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", kind)
    gsub(/["\047]/, "", kind)

    if (kind ~ /^(Ingress|Gateway|HTTPRoute|ProxySettingsPolicy|PersistentVolumeClaim)$/) {
      reject("forbidden private-preview kind: " kind)
    }
    in_service = (kind == "Service")
    next
  }

  in_service && /^[[:space:]]+type:[[:space:]]*/ {
    service_type = $0
    sub(/^[[:space:]]+type:[[:space:]]*/, "", service_type)
    sub(/[[:space:]]+#.*$/, "", service_type)
    gsub(/^[[:space:]]+|[[:space:]]+$/, "", service_type)
    gsub(/["\047]/, "", service_type)
    if (service_type != "ClusterIP") {
      reject("private-preview Service must be ClusterIP, found: " service_type)
    }
  }

  END {
    if (rejected) {
      exit 1
    }
  }
' "$file"
