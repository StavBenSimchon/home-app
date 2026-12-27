# Release-candidate E2E (initial increment)

**Status: live API smoke and the Playwright journey passed on 2026-12-27.** The
validated run used digest-pinned images in a disposable namespace. The namespace
and temporary kubeconfig were deleted afterward. Earlier iterations fixed the
mock request-size limit, added a service-readiness wait, and moved Playwright
results to `/tmp/test-results`.

## Safety and isolation

> **Disposable/private use only. Delete the namespace when finished.**
>
> The application APIs have **no authentication**. Do not expose this preview through
> ingress, DNS, a public load balancer, or a shared/untrusted cluster. Any workload
> that can reach the ClusterIP services may be able to call the APIs. The AI key and
> PostgreSQL password in these files are public synthetic values, not credentials.
> There are no production secrets, persistent volumes, publish workflows, or
> production values in this increment.

The preview uses a new PostgreSQL database with persistence disabled, an `emptyDir`
for Scribd downloads, a deterministic standard-library AI mock, and ClusterIP only.
`httproute.enabled: false` suppresses both HTTPRoute and ProxySettingsPolicy. The
runner needs no Kubernetes API access and does not automount a service-account token.

## Assets

- `mock-ai/mock_ai.py`: deterministic `POST /chat/completions` mock. Its
  `choices[0].message.content` is always a string; structured answers are JSON
  encoded inside that string. It covers questions, initial/finalized plans, a
  current-week flexible entry (`day_of_week: null`), coach/refinement messages, and
  training analysis with `assessment`.
- `api-smoke.mjs`: Node built-in `fetch`/`assert` API smoke against the real `/api`
  mount. It covers `/`, goals, AI settings, questions, plan persistence, Scribd
  jobs/files, coach chat, workout completion, AI refinement finalization, and
  `insights.payload.source == "ai"`.
- `browser/release-candidate.spec.ts`: one Playwright flow covering dashboard to
  Fitness, AI onboarding, a visible Calendar activity, and Workout/Progress tabs.
- `wait-for-services.mjs`: retries backend, frontend, and AI mock health checks before
  starting the tests; the same script is mounted from the runner ConfigMap.
- `k8s/`: synthetic Helm values, dummy AI key, AI mock Deployment/Service, and runner
  Job/ConfigMap. Application images are digest-pinned; the fixed mock uses `rc1-fix1`.
- `tests/helm-httproute.sh`: Helm assertions for the default, explicitly enabled,
  explicitly disabled, and supplied preview configurations.

Playwright and its npm lockfile are pinned to **1.56.1**, matching the digest-pinned
`mcr.microsoft.com/playwright:v1.56.1-jammy` browser image. The mock uses only the
Python standard library on digest-pinned `python:3.12.12-slim-bookworm`.

## Fresh-data and ordering contract

Every run requires a **new namespace/new database**. Initially there must be no goals,
Scribd jobs, or Scribd files, and `AI_MODEL` must be `e2e-model`. The API smoke runs
first and deletes its goal in `finally`. The browser test then asserts an empty goal
list and deletes only its `E2E Flexible Goal` in `finally`.

The mock returns `start_date: null`; the real backend normalizes that to the current
week's Sunday. Its flexible week-1 entry is therefore visible in Today on any weekday.
IDs/timestamps and the workout's `performed_at` (today) naturally vary; AI response
payloads do not.

Do not rerun against a failed or already-used preview. A failed cleanup, manually
created data, an earlier Scribd job, or a completed Job invalidates the fresh-data
contract. Delete and recreate the whole namespace instead. No Scribd download is
started by this smoke, so these checks do not contact Scribd.

## Checks executed in containers

From this checkout on the maintainer's Windows/Git Bash environment:

```bash
cd "C:\Users\stvbs\git\home-app"
export MSYS_NO_PATHCONV=1

# Mock protocol/unit tests: 5 tests passed.
kiri run --rm \
  -v "C:\Users\stvbs\git\home-app\e2e:/src/e2e" \
  -w /src/e2e/mock-ai \
  python:3.12.12-slim-bookworm@sha256:593bd06efe90efa80dc4eee3948be7c0fde4134606dd40d8dd8dbcade98e669c \
  python -m unittest discover -s tests -v

# Both E2E images built successfully.
kiri build -t home-app-e2e-ai-mock:rc1 e2e/mock-ai
kiri build -t home-app-e2e-runner:rc1 e2e

# API syntax passed; Playwright discovered one test without launching a browser.
kiri run --rm home-app-e2e-runner:rc1 npm run check:api
kiri run --rm home-app-e2e-runner:rc1 npm run test:list

# Default/enabled/disabled HTTPRoute and private/no-PVC preview renders passed.
kiri run --rm --entrypoint sh \
  -v "C:\Users\stvbs\git\home-app\helm:/src/helm" \
  -v "C:\Users\stvbs\git\home-app\e2e:/src/e2e" \
  alpine/helm:3.17.3@sha256:d899e6316789fec04ee95300a18e454b7942539cbb3d89bde3e0655d6ca2e895 \
  /src/e2e/tests/helm-httproute.sh /src/helm /src/e2e/k8s/preview-values.yaml

# Raw manifest schemas passed: 4 resources, 0 invalid/errors.
kiri run --rm \
  -v "C:\Users\stvbs\git\home-app\e2e:/src/e2e" \
  ghcr.io/yannh/kubeconform:v0.7.0@sha256:85dbef6b4b312b99133decc9c6fc9495e9fc5f92293d4ff3b7e1b30f5611823c \
  -strict -summary -kubernetes-version 1.37.0 \
  /src/e2e/k8s/ai-key.yaml /src/e2e/k8s/ai-mock.yaml /src/e2e/k8s/e2e-runner.yaml
```

Adjust the absolute mount paths if the checkout is elsewhere. Existing
backend/frontend test suites were not run because this increment does not change
their source. Live E2E subsequently passed; see the status above.

## Maintainer build and disposable deployment — REFERENCE RUNBOOK

The following manually builds/pushes only `rc1` images. The validated run instead
used the maintainer-controlled `publish-rc` and `publish-mock-rc1-fix1` label
workflows. These commands must never use `latest` or a production tag. Registry push
requires the maintainer's existing registry authentication; no credentials are read
or stored by these assets.

```bash
cd "C:\Users\stvbs\git\home-app"
export MSYS_NO_PATHCONV=1
export RC_TAG=rc1

kiri build --target prod -t ghcr.io/stavbensimchon/home-app/backend:${RC_TAG} backend
kiri build --target prod -t ghcr.io/stavbensimchon/home-app/frontend:${RC_TAG} frontend
kiri build -t ghcr.io/stavbensimchon/home-app/e2e-ai-mock:${RC_TAG} e2e/mock-ai
kiri build -t ghcr.io/stavbensimchon/home-app/e2e-runner:${RC_TAG} e2e

kiri push ghcr.io/stavbensimchon/home-app/backend:${RC_TAG}
kiri push ghcr.io/stavbensimchon/home-app/frontend:${RC_TAG}
kiri push ghcr.io/stavbensimchon/home-app/e2e-ai-mock:${RC_TAG}
kiri push ghcr.io/stavbensimchon/home-app/e2e-runner:${RC_TAG}
```

Using a configured, dedicated Kubernetes admin context, create a **new disposable
namespace**, install only the synthetic resources, and run the Job. The commands
below are a reference runbook; the validated run used equivalent operations.

```bash
kubectl create namespace home-app-e2e
kubectl -n home-app-e2e apply \
  -f e2e/k8s/ai-key.yaml \
  -f e2e/k8s/ai-mock.yaml
kubectl -n home-app-e2e rollout status deployment/e2e-ai-mock --timeout=2m

helm upgrade --install home-app-e2e ./helm \
  --namespace home-app-e2e \
  --values e2e/k8s/preview-values.yaml \
  --wait --timeout 5m

kubectl -n home-app-e2e apply -f e2e/k8s/e2e-runner.yaml
kubectl -n home-app-e2e wait \
  --for=condition=complete job/home-app-e2e-runner --timeout=5m
kubectl -n home-app-e2e logs job/home-app-e2e-runner --all-pods=true
```

If the Job fails, inspect it before deleting the namespace:

```bash
kubectl -n home-app-e2e get pods -l app.kubernetes.io/component=e2e-runner
kubectl -n home-app-e2e logs job/home-app-e2e-runner --all-pods=true
```

For private manual inspection **after** the runner, use only a local port-forward;
do not create ingress/DNS. Using the UI creates data, so recreate the namespace
before another runner invocation.

```bash
kubectl -n home-app-e2e port-forward service/home-app-e2e-frontend 8080:8080
# Open http://127.0.0.1:8080, then stop port-forward with Ctrl+C.
```

## Cleanup — COMPLETED for the validated run; REQUIRED after every future run

```bash
kubectl delete namespace home-app-e2e --wait=true
```

This removes the fresh database, dummy key, mock, application, Job, and all synthetic
data. Also remove the disposable `rc1` and `rc1-fix1` registry images when they are no longer needed.
Do not clean up or reuse any production namespace.
