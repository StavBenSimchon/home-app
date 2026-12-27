# Release-candidate E2E

**Status: historical manual live API smoke and Playwright journey passed on
2026-12-27.** That run used digest-pinned images in a disposable namespace and
removed the namespace and temporary kubeconfig afterward.

The new `.github/workflows/e2e-live.yml.disabled` template and `run-live.sh`
reference implementation are **disabled and have not been executed against a
cluster**. They have static and mocked safety tests only. Live E2E remains
pending a dedicated runner, environment approval, least-privilege RBAC, and the
external cleanup process described below.

## Safety and isolation

> **Disposable/private use only. Delete the namespace when finished.**
>
> The application APIs have **no authentication**. Do not expose this preview through
> ingress, DNS, a public load balancer, or a shared/untrusted cluster. Any workload
> that can reach the ClusterIP services may be able to call the APIs. The AI key and
> PostgreSQL password in these files are public synthetic values, not credentials.
> Never substitute production values, credentials, or a production kubeconfig.

The preview uses a new PostgreSQL database with persistence disabled, an
`emptyDir` for Scribd downloads, a deterministic standard-library AI mock, and
ClusterIP only. `httproute.enabled: false` suppresses both HTTPRoute and
ProxySettingsPolicy. The runner needs no Kubernetes API access and does not
automount a service-account token.

`tests/assert-private-preview.sh` uses Python/PyYAML safe parsing to validate
every document recursively, independent of field order or flow/block style. It
rejects Ingress, Gateway, HTTPRoute, ProxySettingsPolicy, and
PersistentVolumeClaim kinds; every explicitly configured Service type other
than ClusterIP (an omitted type retains the Kubernetes ClusterIP default); and
`volumeClaimTemplates`, `persistentVolumeClaim`, and `claimName` keys. Standard
anchors, aliases, and standard tags are resolved safely. Duplicate keys and
custom tags are rejected, while malformed kinds and Service specs fail closed.
Fixtures under `tests/fixtures/` cover these cases, including adversarial field
ordering, flow mappings, multi-document input, and embedded/existing claims.
The same guard checks rendered application, AI-mock, and runner assets before
the live reference creates a namespace.

## Assets

- `mock-ai/mock_ai.py`: deterministic `POST /chat/completions` mock. Its
  `choices[0].message.content` is always a string; structured answers are JSON
  encoded inside that string. It covers questions, initial/finalized plans, a
  current-week flexible entry (`day_of_week: null`), coach/refinement messages,
  and training analysis with `assessment`.
- `api-smoke.mjs`: Node built-in `fetch`/`assert` API smoke against the real `/api`
  mount. It covers `/`, goals, AI settings, questions, plan persistence, Scribd
  jobs/files, coach chat, workout completion, AI refinement finalization, and
  `insights.payload.source == "ai"`.
- `browser/release-candidate.spec.ts`: one Playwright flow covering dashboard to
  Fitness, AI onboarding, a visible Calendar activity, and Workout/Progress tabs.
- `wait-for-services.mjs`: retries backend, frontend, and AI mock health checks
  before starting the tests; the same script is mounted from the runner ConfigMap.
- `k8s/`: synthetic Helm values, dummy AI key, AI mock Deployment/Service, and
  runner Job/ConfigMap. The checked-in images are historical pinned examples;
  the live reference replaces all four application/E2E images with its explicit
  candidate tag and digest inputs.
- `run-live.sh`: safety-focused live reference. It requires a full source commit,
  an `rc...` candidate tag, four exact `sha256:` image digests, a new evidence
  directory, and a temporary kubeconfig whose current context is exactly
  `home-app-e2e-preview`. Python 3 with PyYAML is required. The same file/context
  validation guards normal execution and `--cleanup-only`; context is parsed
  directly so invalid cleanup requests make no `kubectl` calls. The script uses
  only `k8s/preview-values.yaml` and the other synthetic assets, renders and
  checks everything before cluster mutation, and records source/image/chart
  mappings, checksums, rendered assets, and logs.
- `tests/run-live-test.sh`: mocked `git`/`kubectl`/`helm`/`yq` tests for unsafe
  input rejection, exact evidence, unique namespaces, ownership checks,
  idempotent cleanup, cleanup after runner failure, and verification that
  invalid cleanup-only kubeconfigs never call `kubectl`. No cluster is contacted.
- `tests/helm-httproute.sh`: Helm assertions for default, enabled, disabled, and
  supplied preview configurations plus all private-preview fixtures.

Playwright and its npm lockfile are pinned to **1.56.1**, matching the
digest-pinned `mcr.microsoft.com/playwright:v1.56.1-jammy` browser image. The
mock uses only the Python standard library on digest-pinned
`python:3.12.12-slim-bookworm`.

## Fresh-data and ordering contract

Every run requires a **new namespace/new database**. Initially there must be no
goals, Scribd jobs, or Scribd files, and `AI_MODEL` must be `e2e-model`. The API
smoke runs first and deletes its goal in `finally`. The browser test then asserts
an empty goal list and deletes only its `E2E Flexible Goal` in `finally`.

The mock returns `start_date: null`; the real backend normalizes that to the
current week's Sunday. Its flexible week-1 entry is therefore visible in Today on
any weekday. IDs/timestamps and the workout's `performed_at` (today) naturally
vary; AI response payloads do not.

Do not rerun against a failed or already-used preview. A failed cleanup, manually
created data, an earlier Scribd job, or a completed Job invalidates the fresh-data
contract. Delete and recreate the whole namespace instead. No Scribd download is
started by this smoke, so these checks do not contact Scribd.

## Containerized static and mocked checks

Never run project tooling on the host. The authoritative commands and pinned
images are in `.github/workflows/ci.yml` and `e2e-static.yml`:

- `CI / automation-scripts`: existing `update-home-infra` action tests, ShellCheck,
  and actionlint for the changed workflows and their inline scripts.
- `CI / helm`: chart lint/render with a synthetic nonempty `backendTimeout`, then
  strict kubeconform validation including the vendored ProxySettingsPolicy schema.
- `E2E Static Validation / live-script-mocks`: all mocked `run-live.sh` safety
  tests.
- `E2E Static Validation / e2e-helm`: route rendering and private-preview fixtures.
- `E2E Static Validation / e2e-manifests`: strict raw-resource schema validation.

For example, from a checkout on the maintainer's Windows/Git Bash environment:

```bash
export MSYS_NO_PATHCONV=1
export CHECKOUT="C:/path/to/home-app"

kiri run --rm \
  -v "${CHECKOUT}:/work" -w /work --entrypoint /bin/sh \
  alpine:3.20@sha256:d9e853e87e55526f6b2917df91a2115c36dd7c696a35be12163d44e6e2a4b6bc \
  -c 'set -eu; apk add --no-cache bash python3 py3-yaml >/dev/null; bash e2e/tests/run-live-test.sh'

kiri run --rm \
  -v "${CHECKOUT}:/work" -w /work --entrypoint /bin/sh \
  alpine/helm@sha256:7a67b35df96f2ebc295072d4748a82853224c8ea70eed5aaddc107482d0589ba \
  -c 'set -eu; apk add --no-cache python3 py3-yaml >/dev/null; helm dependency build helm; sh e2e/tests/helm-httproute.sh /work/helm /work/e2e/k8s/preview-values.yaml'
```

These checks may download container packages/chart dependencies inside the
container, but they do not contact a Kubernetes cluster.

## Disabled live automation — enablement prerequisites

`.github/workflows/e2e-live.yml.disabled` cannot be run by GitHub because of its
suffix. Before renaming it to `e2e-live.yml`, a human must complete all of the
following **outside** this repository automation:

1. Provision a dedicated `[self-hosted, linux, home-app-e2e]` runner and configure
   the `home-app-e2e-preview` GitHub environment with required reviewers.
2. Review externally provisioned least-privilege RBAC limited to disposable
   preview namespaces. Do not use cluster-admin or production credentials.
3. Store a preview-only kubeconfig in the `HOME_APP_E2E_PREVIEW_KUBECONFIG`
   secret. Its current context must be `home-app-e2e-preview`; the workflow
   writes it to an owner-only temporary file and always removes it.
4. Establish and run an **external stale-namespace cleanup process** for expired
   `home-app-e2e-*` namespaces. Verify the `e2e_run_token` ownership label before
   deletion. The reference script intentionally deletes only the unique namespace
   it created and refuses mismatched ownership; it does not clean up stale ones.
5. Install the required runner tools: Bash, Git, kubectl, Helm, mikefarah `yq`,
   and Python 3 with PyYAML. The script checks these dependencies before use.
6. Supply a full lowercase `source_ref`, a disposable `rc...` `candidate_tag`, and
   exact backend, frontend, AI-mock, and runner `sha256:` digests. The checklist
   and input descriptions are also embedded in the disabled workflow.

The script traps exits/signals for cleanup. The workflow also uploads evidence
with `if: always()` and invokes `run-live.sh --cleanup-only` with `if: always()`
as an idempotent cleanup retry. Both modes apply identical kubeconfig
file/context validation before any `kubectl` call. Evidence includes exact
source and chart lock mappings, full image references, effective synthetic
values, rendered manifests, checksums, runner output, and cleanup logs. No live enablement or execution is
part of this change.

After any future approved run, confirm namespace deletion and remove disposable
registry images when they are no longer needed. Never clean up or reuse a
production namespace.
