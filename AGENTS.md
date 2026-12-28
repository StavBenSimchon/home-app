# AGENTS.md

## Project
Multi-service "home-app" platform. The fitness module is an **AI coaching app**: AI Coach creates/manages a plan → Calendar schedules it → Workout tracks execution → Progress shows results → AI analyzes and adjusts.

## Layout
- `backend/` — FastAPI + SQLAlchemy + Postgres. Tests and app run in Docker (uv for deps). 
- `frontend/` — React + Vite. Fitness app is `src/components/fitness/*` (5 tabs: AI Coach, Calendar, Workout, Progress, Profile).
- `docker-compose.yml` — services `db`, `backend`, `frontend`, plus `backend-test` (one-off pytest runner against Postgres).

## Backend
- Use `kiri compose -p home-app up -d db` for the DB.
- Every feature must have a test; `tests/conftest.py` requires `DATABASE_URL` (Postgres). To run tests, run pytest inside the `backend` image/container with `DATABASE_URL` set in `.env`.
- `routers/__init__.py` aggregates routers without a prefix. `main.py` mounts them at `/` and `/api`: local Vite/nginx strips `/api`, while the Kubernetes Gateway forwards it unchanged.
- New tables/columns are added as idempotent DDL in `database.py:init_db` (project convention; not alembic).
- Cross-dialect SQL types use `app/models/types.py` (GUID, JSONBCompat).
- AI endpoints call OpenCode Zen (`AI_*` env vars).

## Frontend
- Run `npm i` + `npm run dev` (in a container: use the dev target). Vitest setup configured in `vite.config.ts`.
- `src/api.ts` — typed client for all backend routes.

## Conventions
- **Never run or test anything on the host.** No npm/node, uv/pip, pytest, builds or other tooling on the host machine — if something needs to run, run it inside a container (`kiri run`, `kiri compose run`, `kiri build`).
- `kiri` CLI only — `kiri compose -p home-app …`, `kiri build …`, `kiri run …` (not host-side docker/npm/uv).
- Backend/frontend must build in containers (no host-side tooling).
- Don't commit git unless explicitly asked.

## Architecture and delivery
- Canonical cross-repository guidance: [Home Platform Architecture](https://github.com/StavBenSimchon/home-platform-docs/blob/main/ARCHITECTURE.md) and [Delivery Flow](https://github.com/StavBenSimchon/home-platform-docs/blob/main/docs/delivery-flow.md).
- This repository owns application source, tests, the Helm chart, E2E assets, publishing workflows, and the local `update-home-infra` bot. `home-infra` owns live desired state; `github-actions` owns generic reusable actions.
- Normal flow: PR CI → human merge to `main` → publish changed images/chart to GHCR → bot opens a `home-infra` PR → offline validation → human GitOps merge → Argo CD pulls and reconciles.
- Dependabot opens weekly dependency PRs; it does not auto-merge or deploy. The GitOps bot creates a new unique branch/PR per run and no-ops when intended files have no diff; it does not update older PRs.

## Delivery safety
- Never put production cluster credentials in PR CI or deploy directly from application PR workflows.
- Use disposable candidate tags other than `latest` for images built by the candidate workflow, record image digests, and digest-pin any third-party image that uses a mutable tag such as `latest`. Test the exact chart, images, values, and relevant migrations before production approval.
- Chart version changes are explicit in `helm/Chart.yaml`; keep locked chart dependencies consistent.
- Merging the validated `home-infra` PR is the production approval. Consolidate compatible latest candidates and avoid intermediate backend downgrades.
- Previews must be private and disposable, use synthetic secrets, expose no public ingress, and always be cleaned up.
- When creating or modifying privileged workflow references, pin reusable actions to a full commit SHA with a version comment. Do not copy legacy mutable `@main` references.
- Keep application-specific AI/E2E logic local and generic reusable logic in `github-actions`.
- Update `home-platform-docs` when changing delivery triggers, approval boundaries, infrastructure expectations, or rollback behavior.

## Security baselines and artifact retention
- Follow `.github/security/README.md`. Baselines require stable fingerprints, owner, reason, issue/PR, and inclusive expiry; block only new or expired HIGH/CRITICAL findings and fail closed on malformed input/infrastructure errors.
- Remove baseline entries as remediation lands; never broadly ignore findings or automatically extend expiry. Keep security evidence artifacts for 30 days.
- Keep `generate-sbom: "false"` in both image scans unless explicitly changed. Trivy blocks CI for new/expired HIGH/CRITICAL findings; it does not directly gate the separate publishing workflows.
- Automatic GHCR cleanup is disabled by `home-app` PR **#30** and `github-actions` PR **#7**. Do not re-enable deletion or use the action manually; verify and retain rollback artifacts directly until an explicit-allowlist design is approved.
