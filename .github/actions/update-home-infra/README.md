# Update Home Infra action

Updates one application's Argo CD Application chart revision and/or image tags in `home-infra`, commits the intended files, and pushes directly to the base branch so Argo CD can reconcile the change. It does not create a branch or pull request.

## Behavior

- Inputs are `app-name`, `chart-version`, `backend-tag`, `frontend-tag`, `token`, `base-branch` (`main`), and `target-repository` (`StavBenSimchon/home-infra`).
- Empty version inputs, or updates that produce no diff in the intended files, exit successfully without a commit, push, or outputs.
- Only the selected Application and values files are staged and committed; unrelated working-tree changes are not included.
- The action pushes `HEAD` directly to `base-branch` with a normal, non-forced Git push. It never calls `gh` or creates a PR. A concurrent update that makes the push non-fast-forward is rejected rather than overwritten; rerun the publishing workflow from the latest `main`.
- Successful runs set the `commit-sha` and `branch` outputs.

Application, repository, and branch inputs are validated before checkout. The token needs `contents:write` for the base-branch push, and the repository's branch rules must permit the GitHub App to push. Checkout uses `persist-credentials: false`; a temporary askpass helper supplies the token only to the explicit base-branch push. The helper is removed afterward, and the token is never printed.

For normal CD, merging the application change into `home-app/main` authorizes artifact publication and the subsequent GitOps update. Ensure the exact artifacts and migrations are validated before that application merge. Manual and version-tag publishing runs use the same direct-push behavior and count as explicit operator approval.

## Focused tests

`tests/action_test.sh` uses temporary local Git repositories and mocked `yq`/`gh`; it does not contact GitHub or a cluster. From a Linux container with Bash and Git:

```sh
bash .github/actions/update-home-infra/tests/action_test.sh
shellcheck .github/actions/update-home-infra/action.sh \
  .github/actions/update-home-infra/tests/action_test.sh
```

The tests cover direct pushes, no-op updates, intended-file isolation, unsafe inputs, and non-fast-forward rejection. The `automation-scripts` job in `.github/workflows/ci.yml` runs these tests and ShellCheck in containers, and runs actionlint on the changed workflows. Do not pass this composite `action.yml` directly to actionlint; it treats that file as a workflow rather than a composite action. Publish workflows consume this action; see the canonical [Delivery Flow](https://github.com/StavBenSimchon/home-platform-docs/blob/main/docs/delivery-flow.md) for the end-to-end process.
