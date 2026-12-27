#!/usr/bin/env bash
set -euo pipefail

APP_NAME="${APP_NAME:-home-app}"
CHART_VERSION="${CHART_VERSION:-}"
BACKEND_TAG="${BACKEND_TAG:-}"
FRONTEND_TAG="${FRONTEND_TAG:-}"
BASE_BRANCH="${BASE_BRANCH:-main}"
TARGET_REPOSITORY="${TARGET_REPOSITORY:-StavBenSimchon/home-infra}"
BRANCH_PREFIX="${BRANCH_PREFIX:-automation}"
VALIDATION_URL="${VALIDATION_URL:-}"
DRAFT="${DRAFT:-false}"

fail() {
  printf 'Error: %s\n' "$1" >&2
  exit 1
}

validation_only=false
if [[ "${1:-}" == "--validate-only" ]]; then
  validation_only=true
elif (( $# != 0 )); then
  fail "usage: action.sh [--validate-only]"
fi

[[ "$APP_NAME" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] \
  || fail "app-name contains unsafe characters"
[[ "$APP_NAME" != *".."* && "$APP_NAME" != *"@{"* ]] \
  || fail "app-name contains an unsafe ref sequence"
[[ "$TARGET_REPOSITORY" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]] \
  || fail "target-repository must be in owner/name form"
[[ "$BASE_BRANCH" =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ ]] \
  || fail "base-branch contains unsafe characters"
[[ "$BRANCH_PREFIX" =~ ^[A-Za-z0-9][A-Za-z0-9._/-]*$ ]] \
  || fail "branch-prefix contains unsafe characters"
[[ "$BRANCH_PREFIX" != *".."* && "$BRANCH_PREFIX" != *"@{"* && "$BRANCH_PREFIX" != *"//"* && "$BRANCH_PREFIX" != */ ]] \
  || fail "branch-prefix contains an unsafe ref sequence"
[[ "$DRAFT" == "true" || "$DRAFT" == "false" ]] \
  || fail "draft must be true or false"
if [[ -n "$VALIDATION_URL" && ! "$VALIDATION_URL" =~ ^https?://[^[:space:]]+$ ]]; then
  fail "validation-url must be an HTTP(S) URL"
fi

git check-ref-format --branch "$BASE_BRANCH" >/dev/null \
  || fail "base-branch is not a valid Git branch"
git check-ref-format --branch "${BRANCH_PREFIX}/${APP_NAME}-0-0" >/dev/null \
  || fail "app-name and branch-prefix do not form a valid Git branch"

if [[ "$validation_only" == "true" ]]; then
  exit 0
fi

if [[ -z "$CHART_VERSION" && -z "$BACKEND_TAG" && -z "$FRONTEND_TAG" ]]; then
  printf 'No chart or image updates requested; nothing to do.\n'
  exit 0
fi

repository_dir="${GITHUB_WORKSPACE:-$PWD}/home-infra"
[[ -d "$repository_dir/.git" ]] || fail "home-infra checkout not found at $repository_dir"
cd "$repository_dir"

files=()
application_file="environments/live/applications/${APP_NAME}.yaml"
values_file="environments/live/values/${APP_NAME}-values.yaml"

if [[ -n "$CHART_VERSION" ]]; then
  files+=("$application_file")
fi
if [[ -n "$BACKEND_TAG" || -n "$FRONTEND_TAG" ]]; then
  files+=("$values_file")
fi

# Validate every destination before modifying any file.
for file in "${files[@]}"; do
  [[ -f "$file" ]] || fail "intended file does not exist: $file"
  git ls-files --error-unmatch -- "$file" >/dev/null 2>&1 \
    || fail "intended file is not tracked: $file"
done

export CHART_VERSION BACKEND_TAG FRONTEND_TAG
if [[ -n "$CHART_VERSION" ]]; then
  yq -i '.spec.sources[0].targetRevision = strenv(CHART_VERSION)' "$application_file"
fi
if [[ -n "$BACKEND_TAG" ]]; then
  yq -i '.backend.image.tag = strenv(BACKEND_TAG)' "$values_file"
fi
if [[ -n "$FRONTEND_TAG" ]]; then
  yq -i '.frontend.image.tag = strenv(FRONTEND_TAG)' "$values_file"
fi

if git diff --quiet HEAD -- "${files[@]}"; then
  printf 'No changes in the intended GitOps files; nothing to do.\n'
  exit 0
fi

run_id="${GITHUB_RUN_ID:-}"
run_attempt="${GITHUB_RUN_ATTEMPT:-}"
[[ "$run_id" =~ ^[0-9]+$ ]] || fail "GITHUB_RUN_ID must be numeric"
[[ "$run_attempt" =~ ^[0-9]+$ ]] || fail "GITHUB_RUN_ATTEMPT must be numeric"

branch="${BRANCH_PREFIX}/${APP_NAME}-${run_id}-${run_attempt}"
git check-ref-format --branch "$branch" >/dev/null \
  || fail "generated branch is not a valid Git ref"
if git show-ref --verify --quiet "refs/heads/$branch"; then
  fail "local branch already exists: $branch"
fi

git switch -c "$branch"
git config user.name "Home App Bot"
git config user.email "bot@home-app.bubblerock.org"
git add -- "${files[@]}"

if git diff --cached --quiet -- "${files[@]}"; then
  fail "intended files changed but produced no staged diff"
fi

message="chore: update ${APP_NAME}"
[[ -z "$CHART_VERSION" ]] || message="${message} to chart ${CHART_VERSION}"
[[ -z "$BACKEND_TAG" ]] || message="${message}, backend ${BACKEND_TAG}"
[[ -z "$FRONTEND_TAG" ]] || message="${message}, frontend ${FRONTEND_TAG}"
# Pathspec-limited commit also excludes any unrelated pre-staged changes.
git commit -m "$message" -- "${files[@]}"

: "${HOME_INFRA_TOKEN:?HOME_INFRA_TOKEN is required}"
temp_dir=$(mktemp -d)
askpass="$temp_dir/askpass"
trap 'rm -rf "$temp_dir"' EXIT
cat >"$askpass" <<'EOF'
#!/usr/bin/env sh
case "$1" in
  *Username*) printf '%s\n' "${GIT_USERNAME:-x-access-token}" ;;
  *Password*) printf '%s\n' "$HOME_INFRA_TOKEN" ;;
  *) exit 1 ;;
esac
EOF
chmod 700 "$askpass"

# checkout persist-credentials is false; askpass supplies credentials only to
# this explicit branch push and is removed on exit. The token is never echoed.
GIT_ASKPASS="$askpass" GIT_USERNAME="x-access-token" GIT_TERMINAL_PROMPT=0 \
  git push origin "HEAD:refs/heads/${branch}"
rm -rf "$temp_dir"
trap - EXIT

run_url="${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY:-StavBenSimchon/home-app}/actions/runs/${run_id}"
title="chore(${APP_NAME}): update GitOps configuration"
[[ -z "$CHART_VERSION" ]] || title="${title} chart ${CHART_VERSION}"
[[ -z "$BACKEND_TAG" ]] || title="${title} backend ${BACKEND_TAG}"
[[ -z "$FRONTEND_TAG" ]] || title="${title} frontend ${FRONTEND_TAG}"

body="## GitOps update"$'\n\n'"- **Application:** \`${APP_NAME}\`"
[[ -z "$CHART_VERSION" ]] || body="${body}"$'\n'"- **Chart version:** \`${CHART_VERSION}\`"
[[ -z "$BACKEND_TAG" ]] || body="${body}"$'\n'"- **Backend image tag:** \`${BACKEND_TAG}\`"
[[ -z "$FRONTEND_TAG" ]] || body="${body}"$'\n'"- **Frontend image tag:** \`${FRONTEND_TAG}\`"
body="${body}"$'\n'"- **Source workflow run:** ${run_url}"
[[ -z "$VALIDATION_URL" ]] || body="${body}"$'\n'"- **Validation evidence:** ${VALIDATION_URL}"
body="${body}"$'\n\n'"Merging this pull request authorizes Argo CD deployment."

gh_args=(
  pr create
  --repo "$TARGET_REPOSITORY"
  --base "$BASE_BRANCH"
  --head "$branch"
  --title "$title"
  --body "$body"
)
[[ "$DRAFT" != "true" ]] || gh_args+=(--draft)

pr_url=$(GH_TOKEN="$HOME_INFRA_TOKEN" gh "${gh_args[@]}")
: "${GITHUB_OUTPUT:?GITHUB_OUTPUT is required}"
printf 'pr-url=%s\nbranch=%s\n' "$pr_url" "$branch" >>"$GITHUB_OUTPUT"
printf 'Opened pull request %s from branch %s.\n' "$pr_url" "$branch"
