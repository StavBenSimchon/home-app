#!/usr/bin/env bash
set -euo pipefail

ACTION_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ACTION_SH="$ACTION_DIR/action.sh"
TEST_ROOT=$(mktemp -d)
trap 'rm -rf "$TEST_ROOT"' EXIT

fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

assert_eq() {
  local expected=$1 actual=$2 description=$3
  [[ "$actual" == "$expected" ]] \
    || fail "$description (expected '$expected', got '$actual')"
}

assert_contains() {
  local file=$1 text=$2
  grep -Fq -- "$text" "$file" || fail "$file does not contain: $text"
}

new_case() {
  local name=$1
  CASE_DIR="$TEST_ROOT/$name"
  REMOTE="$CASE_DIR/remote.git"
  WORKSPACE="$CASE_DIR/workspace"
  REPO="$WORKSPACE/home-infra"
  MOCK_BIN="$CASE_DIR/bin"
  OUTPUT="$CASE_DIR/github-output"
  ACTION_LOG="$CASE_DIR/action.log"
  mkdir -p "$CASE_DIR/seed/environments/live/applications" \
    "$CASE_DIR/seed/environments/live/values" "$WORKSPACE" "$MOCK_BIN"

  cat >"$CASE_DIR/seed/environments/live/applications/home-app.yaml" <<'EOF'
spec:
  sources:
    - targetRevision: 1.0.0
EOF
  cat >"$CASE_DIR/seed/environments/live/applications/other-app.yaml" <<'EOF'
spec:
  sources:
    - targetRevision: 9.0.0
EOF
  cat >"$CASE_DIR/seed/environments/live/values/home-app-values.yaml" <<'EOF'
backend:
  image:
    tag: old-backend
frontend:
  image:
    tag: old-frontend
EOF
  cat >"$CASE_DIR/seed/environments/live/values/other-app-values.yaml" <<'EOF'
backend:
  image:
    tag: untouched
EOF
  printf 'original\n' >"$CASE_DIR/seed/unrelated.txt"

  git init -q --bare --initial-branch=main "$REMOTE"
  git init -q --initial-branch=main "$CASE_DIR/seed"
  git -C "$CASE_DIR/seed" config user.name Test
  git -C "$CASE_DIR/seed" config user.email test@example.com
  git -C "$CASE_DIR/seed" add environments/live/applications/home-app.yaml \
    environments/live/applications/other-app.yaml \
    environments/live/values/home-app-values.yaml \
    environments/live/values/other-app-values.yaml unrelated.txt
  git -C "$CASE_DIR/seed" commit -q -m initial
  git -C "$CASE_DIR/seed" remote add origin "$REMOTE"
  git -C "$CASE_DIR/seed" push -q -u origin main
  git clone -q "$REMOTE" "$REPO"
  MAIN_BEFORE=$(git -C "$REMOTE" rev-parse refs/heads/main)
  : >"$OUTPUT"

  cat >"$MOCK_BIN/yq" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "$1" == "-i" ]] || exit 2
expression=$2
file=$3
printf '%s\n' "$file" >>"$MOCK_YQ_LOG"
case "$expression" in
  *targetRevision*)
    sed -i "s|targetRevision:.*|targetRevision: ${CHART_VERSION}|" "$file"
    ;;
  *backend.image.tag*)
    sed -i "s|tag: old-backend|tag: ${BACKEND_TAG}|; s|tag: new-backend|tag: ${BACKEND_TAG}|" "$file"
    ;;
  *frontend.image.tag*)
    sed -i "s|tag: old-frontend|tag: ${FRONTEND_TAG}|; s|tag: new-frontend|tag: ${FRONTEND_TAG}|" "$file"
    ;;
  *) exit 2 ;;
esac
EOF

  # Any attempted GitHub CLI/PR call fails the test and leaves evidence.
  cat >"$MOCK_BIN/gh" <<'EOF'
#!/usr/bin/env bash
printf 'unexpected gh call: %s\n' "$*" >>"$MOCK_GH_LOG"
exit 99
EOF
  chmod +x "$MOCK_BIN/yq" "$MOCK_BIN/gh"
}

run_action() {
  local chart=$1 backend=$2 frontend=$3
  if ! (
    cd "$WORKSPACE"
    env \
      PATH="$MOCK_BIN:$PATH" \
      GITHUB_WORKSPACE="$WORKSPACE" \
      GITHUB_OUTPUT="$OUTPUT" \
      APP_NAME="${TEST_APP_NAME:-home-app}" \
      CHART_VERSION="$chart" \
      BACKEND_TAG="$backend" \
      FRONTEND_TAG="$frontend" \
      HOME_INFRA_TOKEN="test-token" \
      BASE_BRANCH="${TEST_BASE_BRANCH:-main}" \
      TARGET_REPOSITORY="StavBenSimchon/home-infra" \
      MOCK_GH_LOG="$CASE_DIR/gh-calls" \
      MOCK_YQ_LOG="$CASE_DIR/yq-files" \
      bash "$ACTION_SH"
  ) >"$ACTION_LOG" 2>&1; then
    cat "$ACTION_LOG" >&2
    return 1
  fi
  if grep -Fq 'test-token' "$ACTION_LOG"; then
    fail "action output exposed the token"
  fi
  [[ ! -e "$CASE_DIR/gh-calls" ]] || fail "action attempted to create a PR"
}

assert_no_update() {
  [[ ! -s "$OUTPUT" ]] || fail "outputs were written unexpectedly"
  assert_eq "$MAIN_BEFORE" "$(git -C "$REMOTE" rev-parse refs/heads/main)" "main moved"
  assert_eq "1" "$(git -C "$REMOTE" for-each-ref --format='%(refname)' refs/heads | wc -l | tr -d ' ')" "unexpected remote branch count"
}

test_no_inputs() {
  new_case no-inputs
  run_action "" "" ""
  assert_no_update
  [[ ! -e "$CASE_DIR/yq-files" ]] || fail "yq was called without update inputs"
  printf 'PASS: no inputs is a no-op\n'
}

test_no_diff() {
  new_case no-diff
  printf 'unrelated local edit\n' >>"$REPO/unrelated.txt"
  run_action "1.0.0" "old-backend" "old-frontend"
  assert_no_update
  assert_eq "main" "$(git -C "$REPO" branch --show-current)" "no-diff created a local branch"
  printf 'PASS: no intended diff is a no-op\n'
}

test_direct_main_push_and_intended_files() {
  new_case direct-main-push
  printf 'must not be committed\n' >>"$REPO/unrelated.txt"
  printf 'also unstaged\n' >>"$REPO/environments/live/applications/other-app.yaml"
  git -C "$REPO" add unrelated.txt
  run_action "2.3.4" "new-backend" "new-frontend"

  local commit_sha changed
  commit_sha=$(git -C "$REPO" rev-parse HEAD)
  assert_eq "main" "$(git -C "$REPO" branch --show-current)" "action created a local branch"
  assert_eq "$commit_sha" "$(git -C "$REMOTE" rev-parse refs/heads/main)" "main does not contain the update commit"
  [[ "$commit_sha" != "$MAIN_BEFORE" ]] || fail "main did not advance"
  assert_eq "1" "$(git -C "$REMOTE" for-each-ref --format='%(refname)' refs/heads | wc -l | tr -d ' ')" "action pushed an automation branch"

  changed=$(git -C "$REPO" diff-tree --no-commit-id --name-only -r HEAD | sort)
  assert_eq $'environments/live/applications/home-app.yaml\nenvironments/live/values/home-app-values.yaml' "$changed" "commit contains unintended files"
  assert_eq "original" "$(git -C "$REPO" show HEAD:unrelated.txt | tail -n 1)" "pre-staged unrelated file was committed"
  assert_contains "$CASE_DIR/yq-files" "environments/live/applications/home-app.yaml"
  assert_contains "$CASE_DIR/yq-files" "environments/live/values/home-app-values.yaml"
  if grep -Fq 'other-app' "$CASE_DIR/yq-files"; then
    fail "an unrelated Application or values file was updated"
  fi
  assert_contains "$OUTPUT" "commit-sha=$commit_sha"
  assert_contains "$OUTPUT" "branch=main"
  assert_contains "$ACTION_LOG" "Argo CD can reconcile the update"
  printf 'PASS: only intended files are committed and pushed directly to main without a PR\n'
}

test_non_fast_forward_is_rejected() {
  new_case non-fast-forward
  git clone -q "$REMOTE" "$CASE_DIR/concurrent"
  git -C "$CASE_DIR/concurrent" config user.name Concurrent
  git -C "$CASE_DIR/concurrent" config user.email concurrent@example.com
  printf 'concurrent update\n' >>"$CASE_DIR/concurrent/unrelated.txt"
  git -C "$CASE_DIR/concurrent" add unrelated.txt
  git -C "$CASE_DIR/concurrent" commit -q -m concurrent
  git -C "$CASE_DIR/concurrent" push -q origin main
  local concurrent_sha
  concurrent_sha=$(git -C "$CASE_DIR/concurrent" rev-parse HEAD)

  if run_action "2.0.0" "" ""; then
    fail "stale checkout overwrote a concurrent main update"
  fi
  assert_eq "$concurrent_sha" "$(git -C "$REMOTE" rev-parse refs/heads/main)" "non-fast-forward push changed main"
  assert_eq "1" "$(git -C "$REMOTE" for-each-ref --format='%(refname)' refs/heads | wc -l | tr -d ' ')" "failed push created a remote branch"
  printf 'PASS: concurrent main updates are rejected without force-pushing\n'
}

test_unsafe_inputs() {
  new_case unsafe-app
  TEST_APP_NAME="../home-app"
  if run_action "2.0.0" "" ""; then
    fail "unsafe app-name was accepted"
  fi
  assert_no_update
  unset TEST_APP_NAME

  new_case unsafe-branch
  TEST_BASE_BRANCH="main..unsafe"
  if run_action "2.0.0" "" ""; then
    fail "unsafe base-branch was accepted"
  fi
  assert_no_update
  unset TEST_BASE_BRANCH
  printf 'PASS: unsafe app and base-branch inputs are rejected\n'
}

test_no_inputs
test_no_diff
test_direct_main_push_and_intended_files
test_non_fast_forward_is_rejected
test_unsafe_inputs
printf 'All update-home-infra action tests passed.\n'
