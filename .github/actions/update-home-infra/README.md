# Update Home Infra action

Updates one application's Argo CD Application chart revision and/or image tags in `home-infra`, then opens a pull request instead of pushing to the base branch.

## Behavior

- Inputs: `app-name`, `chart-version`, `backend-tag`, `frontend-tag`, and `token` retain their existing meaning. Optional inputs are `base-branch` (`main`), `target-repository` (`StavBenSimchon/home-infra`), `branch-prefix` (`automation`), `validation-url`, and `draft` (`false`).
- Empty version inputs, or updates that produce no diff in the intended files, exit successfully without a branch, push, PR, or outputs.
- The branch is `<branch-prefix>/<app-name>-<run-id>-<run-attempt>`. Only the selected Application and values files are staged and committed; unrelated working-tree changes are not included.
- The action pushes only that branch and uses `gh pr create` against `base-branch`. The PR describes the requested versions, links the source workflow run and optional validation evidence, and states that merging authorizes Argo CD deployment. `draft: true` adds `--draft`.
- Successful runs set the `pr-url` and `branch` outputs.

Application, repository, and branch inputs are validated before checkout. The token needs `contents:write` for the branch push and `pull-requests:write` for PR creation. Checkout uses `persist-credentials: false`; a temporary askpass helper supplies the token only to the explicit branch push. The helper is removed afterward, and the token is never printed. The same token is passed to `gh` as `GH_TOKEN`.

## Focused tests

`tests/action_test.sh` uses temporary local Git repositories and mocked `yq`/`gh`; it does not contact GitHub or a cluster. From a Linux container with Bash and Git:

```sh
bash .github/actions/update-home-infra/tests/action_test.sh
shellcheck .github/actions/update-home-infra/action.sh \
  .github/actions/update-home-infra/tests/action_test.sh
```

The `automation-scripts` job in `.github/workflows/ci.yml` runs these tests and ShellCheck in containers, and runs actionlint on the changed workflows. Do not pass this composite `action.yml` directly to actionlint; it treats that file as a workflow rather than a composite action. Publish workflows consume this action; see the canonical [Delivery Flow](https://github.com/StavBenSimchon/home-platform-docs/blob/main/docs/delivery-flow.md) for the end-to-end process.
