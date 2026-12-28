# Security baselines

Baselines allow CI to block **new or expired HIGH/CRITICAL findings** without pretending the existing backlog is fixed. They are temporary, owned exceptions—not ignore rules.

## Current reviewed baselines

| File | Current entries | Remediation | Inclusive expiry |
|---|---:|---|---|
| `baselines/backend-trivy.json` | 143 | Debian/Chrome base remediation in `home-app#28`; Starlette entries use `home-app#15` | 2027-01-31; Starlette 2027-01-15 |
| `baselines/frontend-trivy.json` | 33 | Alpine base remediation in `home-app#27` | 2027-01-15 |
| `baselines/npm-audit.json` | 5 | React Router upgrade in `home-app#23` | 2027-01-15 |

The npm file contains four package advisories and one package-level moderate entry. Moderate npm findings are reported but do not block. Stale baseline entries are reported for cleanup and do not block.

Initial shadow evaluation of the downloaded reports found **0 new and 0 expired** findings: 143 backend Trivy, 33 frontend Trivy, and 5 npm entries baselined.

## Blocking contract

- New or expired HIGH/CRITICAL findings fail the relevant comparison.
- Unexpired baselined findings remain visible in JSON reports.
- Malformed baselines/reports and infrastructure failures fail closed.
- Existing `fail-on-findings` behavior is unchanged for consumers that do not supply a baseline.
- Security artifacts and comparison reports are retained for 30 days.

## SBOM and publishing scope

- Both `home-app` image scans set `generate-sbom: "false"`: Trivy scanning and baseline evaluation continue, but no SBOM is generated or uploaded. Previously uploaded artifacts are unchanged until their retention expires or they are deleted manually.
- Trivy evaluation runs in **CI**, not in `publish.yml` or `publish-helm.yml`. New or expired HIGH/CRITICAL findings fail CI and can indirectly prevent a merge when that check is required, but manual/tag publishing has no direct Trivy gate.

## npm comparison

```bash
python .github/security/npm_baseline.py compare \
  --audit artifacts/npm-audit.json \
  --baseline .github/security/baselines/npm-audit.json \
  --report artifacts/npm-baseline-report.json
```

Run unit tests:

```bash
python -m unittest discover -s .github/security/tests -v
```

Use an approved container for local execution. `--date YYYY-MM-DD` provides deterministic tests.

## Trivy comparison

The shared `image-security` action evaluates `baseline-file` using its versioned fingerprint algorithm. Its `baseline-report.json` contains the stable `sha256:` fingerprints and new/expired/baselined status. Do not invent or hand-edit fingerprints.

When remediating a group, rebuild and rescan, remove resolved entries, and shorten or close the corresponding exception. Every entry requires an owner, reason, issue/PR link, and inclusive UTC expiry. Expired exceptions must be renewed deliberately after review, not extended automatically.

## GHCR cleanup safety hold

Automatic GHCR cleanup is disabled by `home-app` PR **#30** and `github-actions` PR **#7** pending a safer design. Do not use the cleanup action for deletion. Verify rollback artifacts directly in GHCR and manually retain current/previous images, charts, and E2E digest-pinned artifacts. Any future design must use an explicit allowlist, independent multi-arch/duplicate/graph-failure tests, a full-SHA pin, and human approval for every deletion.
