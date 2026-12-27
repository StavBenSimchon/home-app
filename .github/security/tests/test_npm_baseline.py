import copy
from datetime import date
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).parents[1] / "npm_baseline.py"
SPEC = importlib.util.spec_from_file_location("npm_baseline", SCRIPT)
module = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = module
assert SPEC.loader is not None
SPEC.loader.exec_module(module)


AUDIT = {
    "vulnerabilities": {
        "react-router": {
            "severity": "high",
            "isDirect": False,
            "via": [
                {
                    "name": "react-router",
                    "title": "example high advisory",
                    "url": "https://example.test/advisory-high",
                    "severity": "high",
                    "range": ">=6.0.0 <7.18.3",
                },
                {
                    "name": "react-router",
                    "title": "example moderate advisory",
                    "url": "https://example.test/advisory-moderate",
                    "severity": "moderate",
                    "range": ">=6.0.0 <7.18.0",
                },
            ],
            "fixAvailable": {"version": "7.18.8"},
        }
    }
}


def baseline(audit=AUDIT, expires="2027-01-15"):
    return module.generate_baseline(
        audit,
        owner="home-app maintainers",
        reason="reviewed remediation",
        issue="https://example.test/issues/23",
        expires_at=expires,
    )


class NpmBaselineTests(unittest.TestCase):
    def test_unexpired_baseline_does_not_block(self):
        report = module.compare_findings(AUDIT, baseline(), date(2026, 12, 28))

        self.assertEqual(report["summary"]["blocking"], 0)
        self.assertEqual(report["summary"]["baselined"], 2)

    def test_new_high_and_critical_findings_block(self):
        for severity in ("high", "critical"):
            with self.subTest(severity=severity):
                audit = copy.deepcopy(AUDIT)
                audit["vulnerabilities"]["new-package"] = {
                    "severity": severity,
                    "via": [
                        {
                            "name": "new-package",
                            "title": "new advisory",
                            "url": f"https://example.test/{severity}",
                            "severity": severity,
                        }
                    ],
                }
                report = module.compare_findings(
                    audit, baseline(), date(2026, 12, 28)
                )
                self.assertEqual(report["summary"]["blocking"], 1)
                self.assertEqual(report["summary"]["new"], 1)

    def test_new_moderate_findings_are_reported_without_blocking(self):
        audit = copy.deepcopy(AUDIT)
        audit["vulnerabilities"]["new-package"] = {
            "severity": "moderate",
            "via": [
                {
                    "name": "new-package",
                    "title": "moderate advisory",
                    "url": "https://example.test/moderate",
                    "severity": "moderate",
                }
            ],
        }

        report = module.compare_findings(audit, baseline(), date(2026, 12, 28))

        self.assertEqual(report["summary"]["blocking"], 0)
        self.assertEqual(report["summary"]["new"], 1)

    def test_expired_high_finding_blocks(self):
        report = module.compare_findings(AUDIT, baseline(), date(2027, 1, 16))

        self.assertEqual(report["summary"]["blocking"], 1)
        self.assertEqual(report["summary"]["expired"], 2)
        self.assertEqual(report["summary"]["baselined"], 0)

    def test_stale_baseline_entry_is_reported_without_blocking(self):
        report = module.compare_findings(
            {"vulnerabilities": {}}, baseline(), date(2026, 12, 28)
        )

        self.assertEqual(report["summary"]["blocking"], 0)
        self.assertEqual(report["summary"]["stale"], 2)

    def test_string_only_via_has_stable_package_fingerprint(self):
        audit = {
            "vulnerabilities": {
                "transitive-package": {
                    "severity": "high",
                    "via": ["parent-package"],
                }
            }
        }

        first = module.audit_findings(audit)
        second = module.audit_findings(copy.deepcopy(audit))

        self.assertEqual(len(first), 1)
        self.assertEqual(first[0]["fingerprint"], second[0]["fingerprint"])
        self.assertEqual(first[0]["id"], "package:transitive-package")

    def test_malformed_baselines_are_rejected(self):
        malformed = (
            {"version": 2, "findings": []},
            {"version": 1, "findings": [{"fingerprint": "short"}]},
            {"version": 1, "findings": [{"fingerprint": "a" * 64}]},
        )
        for candidate in malformed:
            with self.subTest(candidate=candidate):
                with self.assertRaises(module.BaselineError):
                    module.load_baseline(candidate)

    def test_duplicate_baseline_fingerprint_is_rejected(self):
        candidate = baseline()
        candidate["findings"].append(copy.deepcopy(candidate["findings"][0]))

        with self.assertRaisesRegex(module.BaselineError, "duplicate"):
            module.load_baseline(candidate)

    def test_cli_writes_report_and_returns_blocking_status(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            audit_path = root / "audit.json"
            baseline_path = root / "baseline.json"
            report_path = root / "report.json"
            audit_path.write_text(json.dumps(AUDIT), encoding="utf-8")
            baseline_path.write_text(json.dumps(baseline()), encoding="utf-8")

            passing = module.main(
                [
                    "compare",
                    "--audit",
                    str(audit_path),
                    "--baseline",
                    str(baseline_path),
                    "--report",
                    str(report_path),
                    "--date",
                    "2026-12-28",
                ]
            )
            self.assertEqual(passing, 0)
            self.assertEqual(
                json.loads(report_path.read_text(encoding="utf-8"))["summary"]["blocking"],
                0,
            )

            failing = module.main(
                [
                    "compare",
                    "--audit",
                    str(audit_path),
                    "--baseline",
                    str(baseline_path),
                    "--report",
                    str(report_path),
                    "--date",
                    "2027-01-16",
                ]
            )
            self.assertEqual(failing, 1)

    def test_exact_expiry_date_is_inclusive(self):
        report = module.compare_findings(AUDIT, baseline(), date(2027, 1, 15))

        self.assertEqual(report["summary"]["blocking"], 0)
        self.assertEqual(report["summary"]["expired"], 0)
        self.assertEqual(report["summary"]["baselined"], 2)

    def test_malformed_audits_fail_closed(self):
        object_via = copy.deepcopy(AUDIT)
        object_via["vulnerabilities"]["react-router"]["via"] = {"name": "react-router"}
        whitespace_severity = copy.deepcopy(AUDIT)
        whitespace_severity["vulnerabilities"]["react-router"]["severity"] = "HIGH "
        missing_url = copy.deepcopy(AUDIT)
        del missing_url["vulnerabilities"]["react-router"]["via"][0]["url"]
        invalid_entry = copy.deepcopy(AUDIT)
        invalid_entry["vulnerabilities"]["react-router"]["via"] = [42]
        candidates = (
            object_via,
            whitespace_severity,
            missing_url,
            invalid_entry,
            dict(AUDIT, error="audit failed"),
        )
        for candidate in candidates:
            with self.subTest(candidate=candidate):
                with self.assertRaises(module.BaselineError):
                    module.audit_findings(candidate)

    def test_missing_report_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            baseline_path = root / "baseline.json"
            baseline_path.write_text(json.dumps(baseline()), encoding="utf-8")
            result = module.main(
                [
                    "compare",
                    "--audit",
                    str(root / "missing.json"),
                    "--baseline",
                    str(baseline_path),
                    "--report",
                    str(root / "report.json"),
                ]
            )
            self.assertEqual(result, 2)

    def test_real_report_fingerprints_match_reviewed_baseline(self):
        github_root = Path(__file__).parents[2]
        audit = json.loads(
            (Path(__file__).parent / "fixtures" / "npm-audit.json").read_text(
                encoding="utf-8"
            )
        )
        baseline_data = json.loads(
            (github_root / "security" / "baselines" / "npm-audit.json").read_text(
                encoding="utf-8"
            )
        )

        actual = {finding["fingerprint"] for finding in module.audit_findings(audit)}
        expected = {entry["fingerprint"] for entry in baseline_data["findings"]}
        self.assertEqual(actual, expected)

    def test_ci_requires_report_comparator_and_tests(self):
        workflow = (
            Path(__file__).parents[2] / "workflows" / "ci.yml"
        ).read_text(encoding="utf-8")

        self.assertIn("security-baselines:", workflow)
        self.assertIn("[ -s /artifacts/npm-audit.json ]", workflow)
        self.assertNotIn("hashFiles('artifacts/npm-audit.json')", workflow)
        self.assertIn("if-no-files-found: error", workflow)


if __name__ == "__main__":
    unittest.main()
