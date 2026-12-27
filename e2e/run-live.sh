#!/usr/bin/env bash
# Reference implementation for the DISABLED e2e-live.yml.disabled template.
# It requires an externally approved, preview-only kubeconfig and never uses
# production values. Tests replace cluster/chart tools with local mocks; YAML
# validation uses Python with PyYAML.
set -euo pipefail

fail() {
  printf 'Error: %s\n' "$1" >&2
  exit 1
}

usage() {
  fail "usage: $0 [--cleanup-only]"
}

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd -- "$SCRIPT_DIR/.." && pwd)
PREVIEW_ASSERT="$SCRIPT_DIR/tests/assert-private-preview.sh"
EXPECTED_CONTEXT=home-app-e2e-preview

validate_kubeconfig() {
  [[ -n "${KUBECONFIG:-}" ]] || fail "KUBECONFIG is required"
  [[ "$KUBECONFIG" != *:* && -f "$KUBECONFIG" ]] \
    || fail "KUBECONFIG must name one existing temporary file"
  [[ "$KUBECONFIG" != "${HOME:-}/.kube/config" ]] \
    || fail "the default/user kubeconfig is forbidden"

  command -v python3 >/dev/null 2>&1 || fail "required tool not found: python3"
  python3 -c 'import yaml' >/dev/null 2>&1 \
    || fail "Python PyYAML is required for safe kubeconfig parsing"

  # Parse the file directly so an invalid context is rejected without calling
  # kubectl (including during cleanup-only). SafeLoader rejects custom tags.
  current_context=$(python3 - "$KUBECONFIG" <<'PY'
import sys
import yaml

try:
    with open(sys.argv[1], encoding="utf-8") as stream:
        config = yaml.safe_load(stream)
except (OSError, UnicodeError, yaml.YAMLError):
    sys.exit(1)

if not isinstance(config, dict) or not isinstance(config.get("current-context"), str):
    sys.exit(1)
print(config["current-context"])
PY
  ) || fail "could not safely parse the preview kubeconfig"
  [[ "$current_context" == "$EXPECTED_CONTEXT" ]] \
    || fail "kubeconfig current-context must be $EXPECTED_CONTEXT"
}

collect_debug_evidence() {
  local evidence_dir=$1 namespace=$2
  mkdir -p "$evidence_dir/logs"
  kubectl -n "$namespace" get pods -o wide \
    >"$evidence_dir/logs/cleanup-pods.log" 2>&1 || true
  kubectl -n "$namespace" logs job/home-app-e2e-runner --all-pods=true \
    >"$evidence_dir/logs/cleanup-runner.log" 2>&1 || true
  kubectl -n "$namespace" get events --sort-by=.lastTimestamp \
    >"$evidence_dir/logs/cleanup-events.log" 2>&1 || true
}

cleanup_from_evidence() {
  local evidence_dir=$1 state namespace run_token ownership status
  state="$evidence_dir/cleanup.env"
  [[ -f "$state" ]] || return 0

  namespace=$(sed -n 's/^namespace=//p' "$state")
  run_token=$(sed -n 's/^run_token=//p' "$state")
  [[ "$namespace" =~ ^home-app-e2e-[a-z0-9-]+$ && "$run_token" =~ ^[a-z0-9-]+$ ]] \
    || { printf 'Error: invalid cleanup state\n' >&2; return 1; }

  if ! ownership=$(kubectl get namespace "$namespace" --ignore-not-found=true \
    -o 'jsonpath={.metadata.labels.e2e_run_token}'); then
    printf 'Error: could not verify ownership of namespace %s; refusing cleanup\n' "$namespace" >&2
    return 1
  fi
  [[ -n "$ownership" ]] || return 0
  if [[ "$ownership" != "$run_token" ]]; then
    printf 'Error: namespace %s has a different owner; refusing cleanup\n' "$namespace" >&2
    return 1
  fi

  collect_debug_evidence "$evidence_dir" "$namespace"
  mkdir -p "$evidence_dir/logs"
  if kubectl delete namespace "$namespace" --ignore-not-found=true --wait=true --timeout=120s \
    >>"$evidence_dir/logs/cleanup-namespace.log" 2>&1; then
    :
  else
    status=$?
    cat "$evidence_dir/logs/cleanup-namespace.log" >&2
    return "$status"
  fi
  printf 'Deleted disposable namespace %s.\n' "$namespace"
}

if [[ "${1:-}" == "--cleanup-only" ]]; then
  (( $# == 1 )) || usage
  [[ -n "${EVIDENCE_DIR:-}" ]] || fail "EVIDENCE_DIR is required for cleanup"
  validate_kubeconfig
  cleanup_from_evidence "$EVIDENCE_DIR"
  exit 0
elif (( $# != 0 )); then
  usage
fi

for name in CANDIDATE_TAG SOURCE_REF BACKEND_DIGEST FRONTEND_DIGEST AI_MOCK_DIGEST RUNNER_DIGEST EVIDENCE_DIR KUBECONFIG; do
  [[ -n "${!name:-}" ]] || fail "$name is required"
done

[[ "$SOURCE_REF" =~ ^[0-9a-f]{40}$ ]] \
  || fail "SOURCE_REF must be a full lowercase Git commit SHA"
tag_lower=${CANDIDATE_TAG,,}
[[ "$tag_lower" =~ ^[a-z0-9][a-z0-9._-]{0,62}$ && "$tag_lower" =~ ^rc([a-z0-9]|[._-][a-z0-9]) ]] \
  || fail "CANDIDATE_TAG must be a safe, disposable rc... tag (not latest or production)"
for name in BACKEND_DIGEST FRONTEND_DIGEST AI_MOCK_DIGEST RUNNER_DIGEST; do
  [[ "${!name}" =~ ^sha256:[0-9a-f]{64}$ ]] \
    || fail "$name must be an exact sha256 digest"
done
[[ ! -e "$EVIDENCE_DIR" ]] \
  || fail "EVIDENCE_DIR must be new and unique for every run"

for tool in git kubectl helm yq awk sed grep sha256sum od tr; do
  command -v "$tool" >/dev/null 2>&1 || fail "required tool not found: $tool"
done
[[ -x "$PREVIEW_ASSERT" ]] || fail "private-preview assertion is not executable: $PREVIEW_ASSERT"

validate_kubeconfig
resolved_ref=$(git -C "$REPO_ROOT" rev-parse HEAD) \
  || fail "could not resolve the source commit"
[[ "$resolved_ref" == "$SOURCE_REF" ]] \
  || fail "checkout HEAD does not match SOURCE_REF"

registry=ghcr.io/stavbensimchon/home-app
backend_image="$registry/backend:$CANDIDATE_TAG@$BACKEND_DIGEST"
frontend_image="$registry/frontend:$CANDIDATE_TAG@$FRONTEND_DIGEST"
ai_mock_image="$registry/e2e-ai-mock:$CANDIDATE_TAG@$AI_MOCK_DIGEST"
runner_image="$registry/e2e-runner:$CANDIDATE_TAG@$RUNNER_DIGEST"
export CANDIDATE_TAG BACKEND_DIGEST FRONTEND_DIGEST AI_MOCK_DIGEST RUNNER_DIGEST
export BACKEND_IMAGE="$backend_image" FRONTEND_IMAGE="$frontend_image"
export BACKEND_IMAGE_TAG="$CANDIDATE_TAG@$BACKEND_DIGEST"
export FRONTEND_IMAGE_TAG="$CANDIDATE_TAG@$FRONTEND_DIGEST"
export AI_MOCK_IMAGE="$ai_mock_image" RUNNER_IMAGE="$runner_image"

mkdir -p "$EVIDENCE_DIR/source" "$EVIDENCE_DIR/images" \
  "$EVIDENCE_DIR/chart" "$EVIDENCE_DIR/logs" "$EVIDENCE_DIR/rendered"
WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/home-app-e2e-XXXXXXXX")
run_suffix=$(od -An -N8 -tx1 /dev/urandom | tr -d ' \n')
run_token="home-app-e2e-$run_suffix"
namespace=$run_token
printf 'namespace=%s\nrun_token=%s\n' "$namespace" "$run_token" \
  >"$EVIDENCE_DIR/cleanup.env"

cleanup() {
  status=$?
  trap - EXIT INT TERM
  set +e
  cleanup_from_evidence "$EVIDENCE_DIR"
  cleanup_status=$?
  rm -rf "$WORK_DIR"
  if (( status == 0 && cleanup_status != 0 )); then
    status=$cleanup_status
  fi
  exit "$status"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

run_logged() {
  local log=$1 status
  shift
  "$@" >>"$log" 2>&1 && return 0
  status=$?
  cat "$log" >&2
  return "$status"
}

assert_digest_pinned_images() {
  local file=$1
  awk '
    /^[[:space:]]*image:/ && $0 !~ /@sha256:[0-9a-f]{64}([[:space:]]|$)/ {
      printf "image is not exactly sha256 digest-pinned: %s\n", $0 > "/dev/stderr"
      failed = 1
    }
    END { exit failed }
  ' "$file" || fail "unpinned image in $file"
}

chart_dir="$REPO_ROOT/helm"
preview_values="$REPO_ROOT/e2e/k8s/preview-values.yaml"
ai_key="$REPO_ROOT/e2e/k8s/ai-key.yaml"
[[ -f "$chart_dir/Chart.lock" && -f "$preview_values" && -f "$ai_key" ]] \
  || fail "locked chart and synthetic E2E assets are required"
grep -Fq 'password: e2e-only-postgres-password' "$preview_values" \
  || fail "preview values must retain the public synthetic PostgreSQL password"
grep -Fq 'AI_API_KEY: e2e-dummy-key-not-a-secret' "$ai_key" \
  || fail "AI key asset must retain its public synthetic value"

cp "$preview_values" "$WORK_DIR/values.yaml"
cp "$REPO_ROOT/e2e/k8s/ai-mock.yaml" "$WORK_DIR/ai-mock.yaml"
cp "$REPO_ROOT/e2e/k8s/e2e-runner.yaml" "$WORK_DIR/e2e-runner.yaml"

run_logged "$EVIDENCE_DIR/logs/yq.log" yq -i '
  .image.tag = strenv(CANDIDATE_TAG) |
  .image.pullPolicy = "IfNotPresent" |
  .backend.image.tag = strenv(BACKEND_IMAGE_TAG) |
  .frontend.image.tag = strenv(FRONTEND_IMAGE_TAG) |
  .httproute.enabled = false |
  .httproute.hostname = "" |
  .httproute.parentRef.name = "" |
  .httproute.parentRef.namespace = "" |
  .postgresql.primary.persistence.enabled = false |
  .backend.persistence.enabled = false
' "$WORK_DIR/values.yaml"
run_logged "$EVIDENCE_DIR/logs/yq.log" yq -i \
  'with(select(.kind == "Deployment"); .spec.template.spec.containers[] | select(.name == "ai-mock") | .image = strenv(AI_MOCK_IMAGE))' \
  "$WORK_DIR/ai-mock.yaml"
run_logged "$EVIDENCE_DIR/logs/yq.log" yq -i \
  'with(select(.kind == "Job"); .spec.template.spec.containers[] | select(.name == "runner") | .image = strenv(RUNNER_IMAGE))' \
  "$WORK_DIR/e2e-runner.yaml"

run_logged "$EVIDENCE_DIR/logs/helm-dependency.log" \
  helm dependency build "$chart_dir"
helm template home-app-e2e "$chart_dir" --namespace "$namespace" \
  --values "$WORK_DIR/values.yaml" \
  >"$WORK_DIR/application.yaml" 2>"$EVIDENCE_DIR/logs/helm-template.log"

for manifest in "$WORK_DIR/application.yaml" "$WORK_DIR/ai-mock.yaml" "$WORK_DIR/e2e-runner.yaml"; do
  "$PREVIEW_ASSERT" "$manifest"
  assert_digest_pinned_images "$manifest"
done
grep -Fq "image: $backend_image" "$WORK_DIR/application.yaml" \
  || fail "rendered backend image does not match the requested digest"
grep -Fq "image: $frontend_image" "$WORK_DIR/application.yaml" \
  || fail "rendered frontend image does not match the requested digest"
grep -Fq "image: $ai_mock_image" "$WORK_DIR/ai-mock.yaml" \
  || fail "AI mock image does not match the requested digest"
grep -Fq "image: $runner_image" "$WORK_DIR/e2e-runner.yaml" \
  || fail "runner image does not match the requested digest"
grep -Fq 'http://e2e-ai-mock:8080' "$WORK_DIR/application.yaml" \
  || fail "backend is not wired to the synthetic AI mock"
grep -Fq 'e2e-model' "$WORK_DIR/application.yaml" \
  || fail "backend is not using the synthetic E2E model"

chart_version=$(awk '$1 == "version:" { print $2; exit }' "$chart_dir/Chart.yaml")
chart_lock_digest=$(awk '$1 == "digest:" { print $2; exit }' "$chart_dir/Chart.lock")
[[ "$chart_version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] \
  || fail "could not determine the chart version"
[[ "$chart_lock_digest" =~ ^sha256:[0-9a-f]{64}$ ]] \
  || fail "Chart.lock must contain an exact dependency digest"

printf 'source_ref=%s\nresolved_source_ref=%s\nrepository=%s\nrun_id=%s\nrun_attempt=%s\nnamespace=%s\ncandidate_tag=%s\n' \
  "$SOURCE_REF" "$resolved_ref" "${GITHUB_REPOSITORY:-local}" \
  "${GITHUB_RUN_ID:-local}" "${GITHUB_RUN_ATTEMPT:-local}" "$namespace" "$CANDIDATE_TAG" \
  >"$EVIDENCE_DIR/source/mapping.txt"
printf 'backend=%s\nfrontend=%s\nai_mock=%s\nrunner=%s\n' \
  "$backend_image" "$frontend_image" "$ai_mock_image" "$runner_image" \
  >"$EVIDENCE_DIR/images/mapping.txt"
printf 'source_ref=%s\nchart_path=helm\nchart_version=%s\nchart_lock_digest=%s\nvalues_source=e2e/k8s/preview-values.yaml\n' \
  "$SOURCE_REF" "$chart_version" "$chart_lock_digest" \
  >"$EVIDENCE_DIR/chart/mapping.txt"
(
  cd "$REPO_ROOT"
  sha256sum e2e/run-live.sh e2e/tests/assert-private-preview.sh \
    e2e/tests/assert-private-preview.py e2e/k8s/preview-values.yaml \
    e2e/k8s/ai-key.yaml e2e/k8s/ai-mock.yaml e2e/k8s/e2e-runner.yaml \
    helm/Chart.yaml helm/Chart.lock
) >"$EVIDENCE_DIR/source/SHA256SUMS"
cp "$chart_dir/Chart.yaml" "$chart_dir/Chart.lock" "$EVIDENCE_DIR/chart/"
cp "$preview_values" "$EVIDENCE_DIR/chart/source-values.yaml"
cp "$WORK_DIR/values.yaml" "$EVIDENCE_DIR/chart/effective-values.yaml"
cp "$WORK_DIR/application.yaml" "$WORK_DIR/ai-mock.yaml" "$WORK_DIR/e2e-runner.yaml" \
  "$EVIDENCE_DIR/rendered/"
cp "$ai_key" "$EVIDENCE_DIR/rendered/ai-key.yaml"

cat >"$WORK_DIR/namespace.yaml" <<EOF
apiVersion: v1
kind: Namespace
metadata:
  name: $namespace
  labels:
    app.kubernetes.io/name: home-app-e2e
    e2e_run_token: $run_token
EOF

# No cluster mutation occurs before every input and rendered asset passes above.
run_logged "$EVIDENCE_DIR/logs/namespace.log" kubectl create -f "$WORK_DIR/namespace.yaml"
run_logged "$EVIDENCE_DIR/logs/apply.log" \
  kubectl -n "$namespace" apply -f "$WORK_DIR/ai-mock.yaml" -f "$ai_key"
run_logged "$EVIDENCE_DIR/logs/ai-mock-rollout.log" \
  kubectl -n "$namespace" rollout status deployment/e2e-ai-mock --timeout=2m
run_logged "$EVIDENCE_DIR/logs/helm-upgrade.log" \
  helm upgrade --install home-app-e2e "$chart_dir" --namespace "$namespace" \
  --values "$WORK_DIR/values.yaml" --wait --timeout 5m
run_logged "$EVIDENCE_DIR/logs/apply.log" \
  kubectl -n "$namespace" apply -f "$WORK_DIR/e2e-runner.yaml"
run_logged "$EVIDENCE_DIR/logs/runner-wait.log" \
  kubectl -n "$namespace" wait --for=condition=complete \
  job/home-app-e2e-runner --timeout=5m
run_logged "$EVIDENCE_DIR/logs/runner.log" \
  kubectl -n "$namespace" logs job/home-app-e2e-runner --all-pods=true
cat "$EVIDENCE_DIR/logs/runner.log"

printf 'Live E2E passed in %s. Evidence: %s\n' "$namespace" "$EVIDENCE_DIR"
