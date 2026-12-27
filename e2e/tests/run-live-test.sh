#!/usr/bin/env bash
set -euo pipefail

TEST_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd -- "$TEST_DIR/../.." && pwd)
RUN_LIVE="$REPO_ROOT/e2e/run-live.sh"
TEST_ROOT=$(mktemp -d)
trap 'rm -rf "$TEST_ROOT"' EXIT

fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

assert_contains() {
  local file=$1 text=$2
  grep -Fq -- "$text" "$file" || fail "$file does not contain: $text"
}

CASE_DIR="$TEST_ROOT/case"
MOCK_BIN="$CASE_DIR/bin"
MOCK_STATE="$CASE_DIR/state"
mkdir -p "$MOCK_BIN" "$MOCK_STATE" "$CASE_DIR/home/.kube" "$CASE_DIR/tmp"
printf 'apiVersion: v1\ncurrent-context: home-app-e2e-preview\n' >"$CASE_DIR/kubeconfig"
printf 'apiVersion: v1\ncurrent-context: production\n' >"$CASE_DIR/production-kubeconfig"
cp "$CASE_DIR/kubeconfig" "$CASE_DIR/home/.kube/config"
: >"$CASE_DIR/kubectl.log"
: >"$CASE_DIR/helm.log"
: >"$CASE_DIR/yq.log"

cat >"$MOCK_BIN/git" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "-C" && "${3:-}" == "rev-parse" && "${4:-}" == "HEAD" ]] || exit 2
printf '%s\n' "$MOCK_SOURCE_REF"
EOF

cat >"$MOCK_BIN/kubectl" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%q ' "$@" >>"$MOCK_KUBECTL_LOG"
printf '\n' >>"$MOCK_KUBECTL_LOG"

if [[ "${1:-}" == "config" && "${2:-}" == "current-context" ]]; then
  printf '%s\n' "${MOCK_CONTEXT:-home-app-e2e-preview}"
  exit 0
fi
if [[ "${1:-}" == "get" && "${2:-}" == "namespace" ]]; then
  namespace=$3
  if [[ -f "$MOCK_STATE/$namespace.owner" ]]; then
    cat "$MOCK_STATE/$namespace.owner"
  fi
  exit 0
fi
if [[ "${1:-}" == "create" && "${2:-}" == "-f" ]]; then
  manifest=$3
  namespace=$(awk '$1 == "name:" { print $2; exit }' "$manifest")
  run_token=$(awk '$1 == "e2e_run_token:" { print $2; exit }' "$manifest")
  [[ "$namespace" == home-app-e2e-* && -n "$run_token" ]] || exit 2
  [[ ! -e "$MOCK_STATE/$namespace.owner" ]] || exit 1
  printf '%s' "$run_token" >"$MOCK_STATE/$namespace.owner"
  printf '%s\n' "$namespace" >>"$MOCK_STATE/created"
  exit 0
fi
if [[ "${1:-}" == "delete" && "${2:-}" == "namespace" ]]; then
  namespace=$3
  [[ -f "$MOCK_STATE/$namespace.owner" ]] || exit 0
  rm -f "$MOCK_STATE/$namespace.owner"
  printf '%s\n' "$namespace" >>"$MOCK_STATE/deleted"
  exit 0
fi
if [[ "${1:-}" == "-n" ]]; then
  namespace=$2
  shift 2
  [[ "$namespace" == home-app-e2e-* ]] || exit 2
  case "${1:-}" in
    apply|rollout)
      exit 0
      ;;
    wait)
      [[ "${MOCK_FAIL_WAIT:-0}" != "1" ]]
      exit
      ;;
    logs)
      printf 'Synthetic API and Playwright evidence for %s\n' "$namespace"
      exit 0
      ;;
    get)
      printf 'Synthetic kubectl get evidence for %s\n' "$namespace"
      exit 0
      ;;
    *)
      exit 2
      ;;
  esac
fi
exit 2
EOF

cat >"$MOCK_BIN/helm" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
printf '%q ' "$@" >>"$MOCK_HELM_LOG"
printf '\n' >>"$MOCK_HELM_LOG"
case "${1:-}" in
  dependency)
    [[ "${2:-}" == "build" ]]
    ;;
  template)
    cat <<MANIFEST
apiVersion: apps/v1
kind: Deployment
metadata:
  name: home-app-e2e-backend
spec:
  template:
    spec:
      containers:
        - name: backend
          image: $BACKEND_IMAGE
          env:
            - name: AI_BASE_URL
              value: http://e2e-ai-mock:8080
            - name: AI_MODEL
              value: e2e-model
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: home-app-e2e-frontend
spec:
  template:
    spec:
      containers:
        - name: frontend
          image: $FRONTEND_IMAGE
---
apiVersion: v1
kind: Service
metadata:
  name: home-app-e2e-frontend
spec:
  type: ClusterIP
MANIFEST
    ;;
  upgrade)
    [[ "${2:-}" == "--install" ]]
    ;;
  *)
    exit 2
    ;;
esac
EOF

cat >"$MOCK_BIN/yq" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "${1:-}" == "-i" ]] || exit 2
expression=$2
file=$3
{
  printf 'expression=%s\nfile=%s\n' "$expression" "$file"
  printf 'BACKEND_IMAGE=%s\nFRONTEND_IMAGE=%s\nAI_MOCK_IMAGE=%s\nRUNNER_IMAGE=%s\n' \
    "$BACKEND_IMAGE" "$FRONTEND_IMAGE" "$AI_MOCK_IMAGE" "$RUNNER_IMAGE"
  printf 'BACKEND_IMAGE_TAG=%s\nFRONTEND_IMAGE_TAG=%s\n' \
    "$BACKEND_IMAGE_TAG" "$FRONTEND_IMAGE_TAG"
} >>"$MOCK_YQ_LOG"
case "$expression" in
  *'select(.name == "ai-mock")'*)
    sed -i "s|^[[:space:]]*image:.*|          image: $AI_MOCK_IMAGE|" "$file"
    ;;
  *'select(.name == "runner")'*)
    sed -i "s|^[[:space:]]*image:.*|          image: $RUNNER_IMAGE|" "$file"
    ;;
esac
EOF
chmod +x "$MOCK_BIN/git" "$MOCK_BIN/kubectl" "$MOCK_BIN/helm" "$MOCK_BIN/yq"

SOURCE_REF=0123456789abcdef0123456789abcdef01234567
CANDIDATE_TAG=rc-test-1
BACKEND_DIGEST=sha256:a6d6b0319476395039d1cbb8d64462e73cfd6d83fffa2de951266b80689ff7db
FRONTEND_DIGEST=sha256:45e19d46f24b1b71a341f65427e04f2bfe5debf85801e7e8f432e88aca460b14
AI_MOCK_DIGEST=sha256:f60098373d1befc789d31a76efd62f19ccd5e3aa9d23ab9458a27e56d4716267
RUNNER_DIGEST=sha256:3c16da293ce92fdbd4da6222ea762703502fef1ad57ef78c297577ca10f4a25f

base_env=(
  "PATH=$MOCK_BIN:$PATH"
  "HOME=$CASE_DIR/home"
  "TMPDIR=$CASE_DIR/tmp"
  "KUBECONFIG=$CASE_DIR/kubeconfig"
  "SOURCE_REF=$SOURCE_REF"
  "CANDIDATE_TAG=$CANDIDATE_TAG"
  "BACKEND_DIGEST=$BACKEND_DIGEST"
  "FRONTEND_DIGEST=$FRONTEND_DIGEST"
  "AI_MOCK_DIGEST=$AI_MOCK_DIGEST"
  "RUNNER_DIGEST=$RUNNER_DIGEST"
  "MOCK_SOURCE_REF=$SOURCE_REF"
  "MOCK_STATE=$MOCK_STATE"
  "MOCK_KUBECTL_LOG=$CASE_DIR/kubectl.log"
  "MOCK_HELM_LOG=$CASE_DIR/helm.log"
  "MOCK_YQ_LOG=$CASE_DIR/yq.log"
  "GITHUB_REPOSITORY=StavBenSimchon/home-app"
  "GITHUB_RUN_ID=123"
  "GITHUB_RUN_ATTEMPT=2"
)

run_live() {
  local evidence_dir=$1
  shift
  env "${base_env[@]}" EVIDENCE_DIR="$evidence_dir" "$@" bash "$RUN_LIVE"
}

run_cleanup() {
  local evidence_dir=$1
  shift
  env "${base_env[@]}" EVIDENCE_DIR="$evidence_dir" "$@" \
    bash "$RUN_LIVE" --cleanup-only
}

expect_failure() {
  local log=$1
  shift
  if "$@" >"$log" 2>&1; then
    cat "$log" >&2
    fail "command unexpectedly succeeded: $*"
  fi
}

# Invalid inputs and a non-preview context fail before any namespace is created.
expect_failure "$CASE_DIR/invalid-digest.log" \
  run_live "$CASE_DIR/evidence-invalid-digest" BACKEND_DIGEST=latest
expect_failure "$CASE_DIR/invalid-tag.log" \
  run_live "$CASE_DIR/evidence-invalid-tag" CANDIDATE_TAG=latest
expect_failure "$CASE_DIR/invalid-context.log" \
  run_live "$CASE_DIR/evidence-invalid-context" \
  KUBECONFIG="$CASE_DIR/production-kubeconfig" MOCK_CONTEXT=production
[[ ! -e "$MOCK_STATE/created" ]] || fail "invalid input created a namespace"
printf 'PASS: unsafe digest, tag, and kubeconfig context are rejected\n'

# Cleanup-only performs the same path/context checks before any kubectl call,
# even when the evidence and ownership label would otherwise authorize deletion.
CLEANUP_GUARD_EVIDENCE="$CASE_DIR/evidence-cleanup-guard"
CLEANUP_GUARD_NAMESPACE=home-app-e2e-cleanup-guard
CLEANUP_GUARD_TOKEN=home-app-e2e-cleanup-guard-token
mkdir -p "$CLEANUP_GUARD_EVIDENCE"
printf 'namespace=%s\nrun_token=%s\n' \
  "$CLEANUP_GUARD_NAMESPACE" "$CLEANUP_GUARD_TOKEN" \
  >"$CLEANUP_GUARD_EVIDENCE/cleanup.env"
printf '%s' "$CLEANUP_GUARD_TOKEN" \
  >"$MOCK_STATE/$CLEANUP_GUARD_NAMESPACE.owner"

: >"$CASE_DIR/kubectl.log"
expect_failure "$CASE_DIR/cleanup-default-kubeconfig.log" \
  run_cleanup "$CLEANUP_GUARD_EVIDENCE" KUBECONFIG="$CASE_DIR/home/.kube/config"
[[ ! -s "$CASE_DIR/kubectl.log" ]] \
  || fail "default-kubeconfig cleanup called kubectl"
[[ -f "$MOCK_STATE/$CLEANUP_GUARD_NAMESPACE.owner" ]] \
  || fail "default-kubeconfig cleanup deleted its namespace"

: >"$CASE_DIR/kubectl.log"
expect_failure "$CASE_DIR/cleanup-wrong-context.log" \
  run_cleanup "$CLEANUP_GUARD_EVIDENCE" \
  KUBECONFIG="$CASE_DIR/production-kubeconfig" MOCK_CONTEXT=production
[[ ! -s "$CASE_DIR/kubectl.log" ]] \
  || fail "wrong-context cleanup called kubectl"
[[ -f "$MOCK_STATE/$CLEANUP_GUARD_NAMESPACE.owner" ]] \
  || fail "wrong-context cleanup deleted its namespace"
[[ ! -e "$MOCK_STATE/deleted" ]] || fail "invalid cleanup deleted a namespace"
rm -f "$MOCK_STATE/$CLEANUP_GUARD_NAMESPACE.owner"
printf 'PASS: cleanup-only rejects default/user and wrong-context kubeconfigs without kubectl\n'

# Cleanup never deletes a namespace whose ownership label does not match.
STALE_EVIDENCE="$CASE_DIR/stale-evidence"
mkdir -p "$STALE_EVIDENCE"
printf 'namespace=home-app-e2e-stale\nrun_token=home-app-e2e-expected\n' \
  >"$STALE_EVIDENCE/cleanup.env"
printf 'home-app-e2e-other' >"$MOCK_STATE/home-app-e2e-stale.owner"
expect_failure "$CASE_DIR/stale-cleanup.log" run_cleanup "$STALE_EVIDENCE"
[[ ! -e "$MOCK_STATE/deleted" ]] || fail "cleanup deleted a namespace with a different owner"
rm -f "$MOCK_STATE/home-app-e2e-stale.owner"
printf 'PASS: cleanup refuses a namespace with mismatched ownership\n'

SUCCESS_EVIDENCE="$CASE_DIR/evidence-success"
run_live "$SUCCESS_EVIDENCE" >"$CASE_DIR/success.log"
namespace=$(sed -n 's/^namespace=//p' "$SUCCESS_EVIDENCE/cleanup.env")
[[ "$namespace" =~ ^home-app-e2e-[0-9a-f]{16}$ ]] || fail "namespace is not unique lowercase hex"
assert_contains "$MOCK_STATE/deleted" "$namespace"
assert_contains "$SUCCESS_EVIDENCE/source/mapping.txt" "source_ref=$SOURCE_REF"
assert_contains "$SUCCESS_EVIDENCE/source/mapping.txt" "run_id=123"
assert_contains "$SUCCESS_EVIDENCE/images/mapping.txt" \
  "backend=ghcr.io/stavbensimchon/home-app/backend:$CANDIDATE_TAG@$BACKEND_DIGEST"
assert_contains "$SUCCESS_EVIDENCE/images/mapping.txt" \
  "runner=ghcr.io/stavbensimchon/home-app/e2e-runner:$CANDIDATE_TAG@$RUNNER_DIGEST"
assert_contains "$CASE_DIR/yq.log" ".backend.image.tag = strenv(BACKEND_IMAGE_TAG)"
assert_contains "$CASE_DIR/yq.log" ".frontend.image.tag = strenv(FRONTEND_IMAGE_TAG)"
assert_contains "$CASE_DIR/yq.log" "BACKEND_IMAGE_TAG=$CANDIDATE_TAG@$BACKEND_DIGEST"
assert_contains "$CASE_DIR/yq.log" "FRONTEND_IMAGE_TAG=$CANDIDATE_TAG@$FRONTEND_DIGEST"
assert_contains "$SUCCESS_EVIDENCE/chart/mapping.txt" "chart_version=0.1.14"
assert_contains "$SUCCESS_EVIDENCE/chart/mapping.txt" \
  "chart_lock_digest=sha256:1e04e4cf14ac9466f44b95dc7fd06d71e66df736a8a145298e34a63cf0079a56"
assert_contains "$SUCCESS_EVIDENCE/rendered/ai-mock.yaml" "image: ghcr.io/stavbensimchon/home-app/e2e-ai-mock:$CANDIDATE_TAG@$AI_MOCK_DIGEST"
assert_contains "$SUCCESS_EVIDENCE/rendered/e2e-runner.yaml" "image: ghcr.io/stavbensimchon/home-app/e2e-runner:$CANDIDATE_TAG@$RUNNER_DIGEST"
[[ -s "$SUCCESS_EVIDENCE/source/SHA256SUMS" ]] || fail "source checksums are missing"
[[ -s "$SUCCESS_EVIDENCE/logs/runner.log" ]] || fail "runner log is missing"
[[ -s "$SUCCESS_EVIDENCE/logs/cleanup-runner.log" ]] || fail "cleanup evidence is missing"
run_cleanup "$SUCCESS_EVIDENCE" >"$CASE_DIR/repeated-cleanup.log"
printf 'PASS: exact mappings/evidence are recorded and cleanup is idempotent\n'

# A failed runner still produces debug evidence and deletes only its namespace.
FAILURE_EVIDENCE="$CASE_DIR/evidence-failure"
expect_failure "$CASE_DIR/runner-failure.log" \
  run_live "$FAILURE_EVIDENCE" MOCK_FAIL_WAIT=1
failed_namespace=$(sed -n 's/^namespace=//p' "$FAILURE_EVIDENCE/cleanup.env")
[[ "$failed_namespace" != "$namespace" ]] || fail "namespaces were reused"
assert_contains "$MOCK_STATE/deleted" "$failed_namespace"
[[ -s "$FAILURE_EVIDENCE/logs/cleanup-runner.log" ]] || fail "failure logs were not collected"
[[ -s "$FAILURE_EVIDENCE/logs/cleanup-events.log" ]] || fail "failure events were not collected"
[[ $(wc -l <"$MOCK_STATE/deleted" | tr -d ' ') == "2" ]] \
  || fail "unexpected number of deleted namespaces"
printf 'PASS: runner failure still collects evidence and cleans up\n'

printf 'All run-live mocked safety tests passed.\n'
