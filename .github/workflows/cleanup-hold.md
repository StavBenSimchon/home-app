# GHCR cleanup safety hold

The cleanup workflow is renamed to `cleanup-images.yml.disabled` so GitHub does not register it, and its manual default is dry-run.

Independent review found deletion paths involving incomplete multi-arch graphs, duplicate digest records, and graph-validator execution errors. Existing green CI did not cover those cases. Do not re-enable automatic deletion or use the current action for manual deletion.

Before any future cleanup is enabled:

- Use a simpler explicit allowlist/deletion design rather than graph-inferred deletion.
- Prove unknown parents, duplicate digests, validator failures, and mixed readable/unreadable families cannot produce delete calls.
- Pin the reviewed action to a full commit SHA.
- Require a dry-run plan and independent human approval for every deletion.
- Preserve current and previous rollback artifacts, including E2E digest-pinned images.

Until then, verify rollback artifacts directly in GHCR and retain them manually. Security baselines and notification/E2E preparation are independent of this hold.
