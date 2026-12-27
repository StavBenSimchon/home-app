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
  MOCK_GH_DIR="$CASE_DIR/gh"
  OUTPUT="$CASE_DIR/github-output"
  ACTION_LOG="$CASE_DIR/action.log"
  mkdir -p "$CASE_DIR/seed/environments/live/applications" \
    "$CASE_DIR/seed/environments/live/values" "$WORKSPACE" "$MOCK_BIN" "$MOCK_GH_DIR"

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

  cat >"$MOCK_BIN/gh" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
[[ "${GH_TOKEN:-}" == "test-token" ]] || exit 3
[[ "${1:-}" == "pr" && "${2:-}" == "create" ]] || exit 2
shift 2
while (( $# )); do
  case "$1" in
    --repo|--base|--head|--title|--body)
      printf '%s' "$2" >"$MOCK_GH_DIR/${1#--}"
      shift 2
      ;;
    --draft)
      : >"$MOCK_GH_DIR/draft"
      shift
      ;;
    *) exit 2 ;;
  esac
done
printf 'https://github.com/StavBenSimchon/home-infra/pull/42\n'
EOF
  chmod +x "$MOCK_BIN/yq" "$MOCK_BIN/gh"
}

run_action() {
  local chart=$1 backend=$2 frontend=$3 run_id=$4 attempt=$5 draft=${6:-false}
  local validation=${7:-}
  if ! (
    cd "$WORKSPACE"
    env \
      PATH="$MOCK_BIN:$PATH" \
      GITHUB_WORKSPACE="$WORKSPACE" \
      GITHUB_OUTPUT="$OUTPUT" \
      GITHUB_RUN_ID="$run_id" \
      GITHUB_RUN_ATTEMPT="$attempt" \
      GITHUB_REPOSITORY="StavBenSimchon/home-app" \
      GITHUB_SERVER_URL="https://github.com" \
      APP_NAME="${TEST_APP_NAME:-home-app}" \
      CHART_VERSION="$chart" \
      BACKEND_TAG="$backend" \
      FRONTEND_TAG="$frontend" \
      HOME_INFRA_TOKEN="test-token" \
      BASE_BRANCH="${TEST_BASE_BRANCH:-main}" \
      TARGET_REPOSITORY="StavBenSimchon/home-infra" \
      BRANCH_PREFIX="${TEST_BRANCH_PREFIX:-automation}" \
      VALIDATION_URL="$validation" \
      DRAFT="$draft" \
      MOCK_GH_DIR="$MOCK_GH_DIR" \
      MOCK_YQ_LOG="$CASE_DIR/yq-files" \
      bash "$ACTION_SH"
  ) >"$ACTION_LOG" 2>&1; then
    cat "$ACTION_LOG" >&2
    return 1
  fi
  if grep -Fq 'test-token' "$ACTION_LOG"; then
    fail "action output exposed the token"
  fi
}

assert_no_pr() {
  [[ ! -e "$MOCK_GH_DIR/head" ]] || fail "gh was called unexpectedly"
  [[ ! -s "$OUTPUT" ]] || fail "outputs were written unexpectedly"
  assert_eq "$MAIN_BEFORE" "$(git -C "$REMOTE" rev-parse refs/heads/main)" "main moved"
  assert_eq "1" "$(git -C "$REMOTE" for-each-ref --format='%(refname)' refs/heads | wc -l | tr -d ' ')" "unexpected remote branch count"
}

test_no_inputs() {
  new_case no-inputs
  run_action "" "" "" 100 1
  assert_no_pr
  [[ ! -e "$CASE_DIR/yq-files" ]] || fail "yq was called without update inputs"
  printf 'PASS: no inputs is a no-op\n'
}

test_no_diff() {
  new_case no-diff
  printf 'unrelated local edit\n' >>"$REPO/unrelated.txt"
  run_action "1.0.0" "old-backend" "old-frontend" 101 1
  assert_no_pr
  assert_eq "main" "$(git -C "$REPO" branch --show-current)" "no-diff created a local branch"
  printf 'PASS: no intended diff is a no-op\n'
}

test_intended_files_and_unique_branch() {
  new_case intended-files
  printf 'must not be committed\n' >>"$REPO/unrelated.txt"
  printf 'also unstaged\n' >>"$REPO/environments/live/applications/other-app.yaml"
  git -C "$REPO" add unrelated.txt
  run_action "2.3.4" "new-backend" "new-frontend" 123 2

  local branch="automation/home-app-123-2"
  assert_eq "$branch" "$(git -C "$REPO" branch --show-current)" "wrong local branch"
  assert_eq "$MAIN_BEFORE" "$(git -C "$REMOTE" rev-parse refs/heads/main)" "action pushed main"
  git -C "$REMOTE" show-ref --verify --quiet "refs/heads/$branch" \
    || fail "unique remote branch was not pushed"
  assert_eq "$branch" "$(cat "$MOCK_GH_DIR/head")" "PR head differs from pushed branch"

  local changed
  changed=$(git -C "$REPO" diff-tree --no-commit-id --name-only -r HEAD | sort)
  assert_eq $'environments/live/applications/home-app.yaml\nenvironments/live/values/home-app-values.yaml' "$changed" "commit contains unintended files"
  assert_eq "original" "$(git -C "$REPO" show HEAD:unrelated.txt | tail -n 1)" "pre-staged unrelated file was committed"
  assert_contains "$CASE_DIR/yq-files" "environments/live/applications/home-app.yaml"
  assert_contains "$CASE_DIR/yq-files" "environments/live/values/home-app-values.yaml"
  if grep -Fq 'other-app' "$CASE_DIR/yq-files"; then
    fail "an unrelated Application or values file was updated"
  fi
  printf 'PASS: only intended files are committed and only a unique branch is pushed\n'
}

test_pr_arguments_body_and_outputs() {
  new_case pr-details
  run_action "2.3.4" "abc123" "def456" 456 3 false "https://ci.example.com/validation/456"

  assert_eq "StavBenSimchon/home-infra" "$(cat "$MOCK_GH_DIR/repo")" "wrong PR repository"
  assert_eq "main" "$(cat "$MOCK_GH_DIR/base")" "wrong PR base"
  assert_eq "automation/home-app-456-3" "$(cat "$MOCK_GH_DIR/head")" "wrong PR head"
  assert_contains "$MOCK_GH_DIR/title" "home-app"
  assert_contains "$MOCK_GH_DIR/title" "2.3.4"
  assert_contains "$MOCK_GH_DIR/title" "abc123"
  assert_contains "$MOCK_GH_DIR/title" "def456"
  assert_contains "$MOCK_GH_DIR/body" "**Application:** \`home-app\`"
  assert_contains "$MOCK_GH_DIR/body" "**Chart version:** \`2.3.4\`"
  assert_contains "$MOCK_GH_DIR/body" "**Backend image tag:** \`abc123\`"
  assert_contains "$MOCK_GH_DIR/body" "**Frontend image tag:** \`def456\`"
  assert_contains "$MOCK_GH_DIR/body" "https://github.com/StavBenSimchon/home-app/actions/runs/456"
  assert_contains "$MOCK_GH_DIR/body" "https://ci.example.com/validation/456"
  assert_contains "$MOCK_GH_DIR/body" "Merging this pull request authorizes Argo CD deployment."
  [[ ! -e "$MOCK_GH_DIR/draft" ]] || fail "non-draft PR was created as draft"
  assert_contains "$OUTPUT" "pr-url=https://github.com/StavBenSimchon/home-infra/pull/42"
  assert_contains "$OUTPUT" "branch=automation/home-app-456-3"
  printf 'PASS: PR arguments, body, outputs, and token use are correct\n'
}

test_draft_and_attempt_uniqueness() {
  new_case draft-one
  run_action "2.0.0" "" "" 789 1 true
  assert_eq "automation/home-app-789-1" "$(cat "$MOCK_GH_DIR/head")" "wrong first attempt branch"
  [[ -e "$MOCK_GH_DIR/draft" ]] || fail "draft input did not pass --draft"
  first_branch_tip=$(git -C "$REMOTE" rev-parse refs/heads/automation/home-app-789-1)

  # A fresh checkout and a new attempt must produce a different remote branch.
  rm -rf "$REPO"
  git clone -q "$REMOTE" "$REPO"
  : >"$OUTPUT"
  rm -f "${MOCK_GH_DIR:?}"/*
  run_action "2.0.1" "" "" 789 2 true
  assert_eq "automation/home-app-789-2" "$(cat "$MOCK_GH_DIR/head")" "run attempt was not included in branch"
  git -C "$REMOTE" show-ref --verify --quiet refs/heads/automation/home-app-789-1 \
    || fail "first attempt branch disappeared"
  assert_eq "$first_branch_tip" "$(git -C "$REMOTE" rev-parse refs/heads/automation/home-app-789-1)" "first branch was overwritten"
  assert_eq "$MAIN_BEFORE" "$(git -C "$REMOTE" rev-parse refs/heads/main)" "main moved during draft updates"
  printf 'PASS: draft mode and run-attempt branch uniqueness work\n'
}

test_unsafe_inputs() {
  new_case unsafe-app
  TEST_APP_NAME="../home-app"
  if run_action "2.0.0" "" "" 1 1; then
    fail "unsafe app-name was accepted"
  fi
  assert_no_pr
  unset TEST_APP_NAME

  new_case unsafe-branch
  TEST_BRANCH_PREFIX="automation..unsafe"
  if run_action "2.0.0" "" "" 1 1; then
    fail "unsafe branch-prefix was accepted"
  fi
  assert_no_pr
  unset TEST_BRANCH_PREFIX
  printf 'PASS: unsafe app and branch inputs are rejected\n'
}

test_no_inputs
test_no_diff
test_intended_files_and_unique_branch
test_pr_arguments_body_and_outputs
test_draft_and_attempt_uniqueness
test_unsafe_inputs
printf 'All update-home-infra action tests passed.\n'
