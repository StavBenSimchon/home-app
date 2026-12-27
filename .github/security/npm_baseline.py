#!/usr/bin/env python3
"""Generate and compare owned, expiring baselines for npm audit reports."""

from __future__ import annotations

import argparse
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from typing import Any


BLOCKING_SEVERITIES = {"HIGH", "CRITICAL"}
REPORT_SEVERITIES = {"INFO", "LOW", "MODERATE", "HIGH", "CRITICAL"}
FINGERPRINT_RE = re.compile(r"^[0-9a-f]{64}$")


class BaselineError(Exception):
    """Invalid audit or baseline input."""


def _severity(value: Any) -> str:
    if not isinstance(value, str) or not value or value != value.strip():
        raise BaselineError("severity must be a nonempty, unpadded string")
    normalized = value.upper()
    if normalized not in REPORT_SEVERITIES:
        raise BaselineError(f"unsupported npm severity: {value!r}")
    return normalized


def _required_text(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BaselineError(f"{field} must be a nonempty string")
    return value


def _fingerprint(finding: dict[str, Any]) -> str:
    identity = {
        "tool": "npm",
        "package": finding["package"],
        "id": finding["id"],
        "range": finding.get("range", ""),
    }
    canonical = json.dumps(identity, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _finding(
    package: str,
    finding_id: str,
    severity: str,
    title: str,
    url: str,
    range_value: str,
    fix_available: Any,
) -> dict[str, Any]:
    finding = {
        "package": package,
        "id": finding_id,
        "severity": severity,
        "title": title,
        "url": url,
        "range": range_value,
        "fixAvailable": fix_available,
    }
    finding["fingerprint"] = _fingerprint(finding)
    return finding


def audit_findings(audit: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(audit, dict) or "error" in audit:
        raise BaselineError("npm audit contains an error or is not an object")
    vulnerabilities = audit.get("vulnerabilities")
    if not isinstance(vulnerabilities, dict):
        raise BaselineError("npm audit has no vulnerabilities object")
    findings: list[dict[str, Any]] = []
    for package, item in vulnerabilities.items():
        package = _required_text(package, "package name")
        if not isinstance(item, dict):
            raise BaselineError(f"invalid npm vulnerability entry for {package}")
        item_severity = _severity(item.get("severity"))
        via = item.get("via")
        if not isinstance(via, list) or not via:
            raise BaselineError(f"npm vulnerability {package} has no valid via list")
        advisories: list[dict[str, Any]] = []
        references: list[str] = []
        for entry in via:
            if isinstance(entry, dict):
                advisories.append(entry)
            elif isinstance(entry, str):
                references.append(_required_text(entry, "via reference"))
            else:
                raise BaselineError(f"invalid via entry for {package}")

        for advisory in advisories:
            name = _required_text(advisory.get("name"), "advisory name")
            title = _required_text(advisory.get("title"), "advisory title")
            url = _required_text(advisory.get("url"), "advisory URL")
            severity = _severity(advisory.get("severity"))
            range_value = advisory.get("range", "")
            if not isinstance(range_value, str):
                raise BaselineError("advisory range must be a string")
            findings.append(
                _finding(
                    name,
                    url,
                    severity,
                    title,
                    url,
                    range_value,
                    item.get("fixAvailable"),
                )
            )

        if not advisories:
            findings.append(
                _finding(
                    package,
                    f"package:{package}",
                    item_severity,
                    f"npm advisory affecting {package}",
                    f"package:{package}",
                    "",
                    item.get("fixAvailable"),
                )
            )
        else:
            # Never silently discard a string reference in a mixed via list.
            for reference in references:
                findings.append(
                    _finding(
                        package,
                        f"package:{package}:via:{reference}",
                        item_severity,
                        f"npm advisory affecting {package} via {reference}",
                        f"package:{package}:via:{reference}",
                        "",
                        item.get("fixAvailable"),
                    )
                )
    return sorted(findings, key=lambda item: item["fingerprint"])


def generate_baseline(
    audit: dict[str, Any], owner: str, reason: str, issue: str, expires_at: str
) -> dict[str, Any]:
    for value, name in ((owner, "owner"), (reason, "reason"), (issue, "issue")):
        if not value.strip():
            raise BaselineError(f"{name} is required")
    _parse_date(expires_at)
    findings = []
    for finding in audit_findings(audit):
        findings.append(
            {
                "fingerprint": finding["fingerprint"],
                "package": finding["package"],
                "id": finding["id"],
                "severity": finding["severity"],
                "title": finding["title"],
                "url": finding["url"],
                "owner": owner,
                "reason": reason,
                "issue": issue,
                "expires_at": expires_at,
            }
        )
    return {
        "version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "findings": findings,
    }


def _parse_date(value: Any) -> date:
    if not isinstance(value, str):
        raise BaselineError("expires_at must be an ISO date")
    try:
        return date.fromisoformat(value)
    except ValueError:
        raise BaselineError(f"invalid ISO date: {value}") from None


def load_baseline(data: dict[str, Any]) -> dict[str, dict[str, Any]]:
    if not isinstance(data, dict) or data.get("version") != 1:
        raise BaselineError("unsupported baseline version")
    raw_findings = data.get("findings")
    if not isinstance(raw_findings, list):
        raise BaselineError("baseline findings must be a list")
    baseline: dict[str, dict[str, Any]] = {}
    for entry in raw_findings:
        if not isinstance(entry, dict):
            raise BaselineError("invalid baseline entry")
        fingerprint = entry.get("fingerprint")
        if not isinstance(fingerprint, str) or not FINGERPRINT_RE.fullmatch(fingerprint):
            raise BaselineError("invalid baseline fingerprint")
        if fingerprint in baseline:
            raise BaselineError("duplicate baseline fingerprint")
        for field in ("owner", "reason", "issue"):
            if not isinstance(entry.get(field), str) or not entry[field].strip():
                raise BaselineError(f"baseline {field} is required")
        _parse_date(entry.get("expires_at"))
        baseline[fingerprint] = entry
    return baseline


def compare_findings(
    audit: dict[str, Any], baseline_data: dict[str, Any], today: date
) -> dict[str, Any]:
    baseline = load_baseline(baseline_data)
    current = audit_findings(audit)
    current_fingerprints = {finding["fingerprint"] for finding in current}
    results: list[dict[str, Any]] = []
    for finding in current:
        fingerprint = finding["fingerprint"]
        exception = baseline.get(fingerprint)
        if exception is None:
            status = "new"
        elif _parse_date(exception["expires_at"]) < today:
            status = "expired"
        else:
            status = "baselined"
        blocking = finding["severity"] in BLOCKING_SEVERITIES and status in (
            "new",
            "expired",
        )
        results.append(
            {
                **finding,
                "status": status,
                "blocking": blocking,
                "exception": exception,
            }
        )
    for fingerprint, exception in baseline.items():
        if fingerprint not in current_fingerprints:
            results.append(
                {
                    "fingerprint": fingerprint,
                    "package": exception.get("package", ""),
                    "id": exception.get("id", ""),
                    "severity": exception.get("severity", "UNKNOWN"),
                    "title": exception.get("title", "stale baseline entry"),
                    "url": exception.get("url", ""),
                    "status": "stale",
                    "blocking": False,
                    "exception": exception,
                }
            )
    results.sort(key=lambda item: (not item["blocking"], item["fingerprint"]))
    summary = {
        "blocking": sum(item["blocking"] for item in results),
        "new": sum(item["status"] == "new" for item in results),
        "expired": sum(item["status"] == "expired" for item in results),
        "baselined": sum(item["status"] == "baselined" for item in results),
        "stale": sum(item["status"] == "stale" for item in results),
    }
    return {"summary": summary, "findings": results}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise BaselineError(f"cannot read JSON from {path}") from error
    if not isinstance(data, dict):
        raise BaselineError(f"expected a JSON object in {path}")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    generate = subparsers.add_parser("generate")
    generate.add_argument("--audit", type=Path, required=True)
    generate.add_argument("--output", type=Path, required=True)
    generate.add_argument("--owner", required=True)
    generate.add_argument("--reason", required=True)
    generate.add_argument("--issue", required=True)
    generate.add_argument("--expires-at", required=True)
    compare = subparsers.add_parser("compare")
    compare.add_argument("--audit", type=Path, required=True)
    compare.add_argument("--baseline", type=Path, required=True)
    compare.add_argument("--report", type=Path, required=True)
    compare.add_argument(
        "--date",
        type=date.fromisoformat,
        default=datetime.now(timezone.utc).date(),
    )
    args = parser.parse_args(argv)

    try:
        if args.command == "generate":
            baseline = generate_baseline(
                _read_json(args.audit),
                args.owner,
                args.reason,
                args.issue,
                args.expires_at,
            )
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(json.dumps(baseline, indent=2) + "\n", encoding="utf-8")
            print(f"wrote {len(baseline['findings'])} baseline findings to {args.output}")
            return 0
        report = compare_findings(
            _read_json(args.audit), _read_json(args.baseline), args.date
        )
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report["summary"], sort_keys=True))
        return 1 if report["summary"]["blocking"] else 0
    except BaselineError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
