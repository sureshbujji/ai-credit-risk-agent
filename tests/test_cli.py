"""Tests for the CLI."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from creditriskagent.cli import main


def _run_cli(tmp, *argv):
    out = io.StringIO()
    with redirect_stdout(out):
        code = main(["--data-dir", tmp, *argv])
    return code, out.getvalue()


class CliTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def _demo(self):
        code, out = _run_cli(self.tmp.name, "demo")
        self.assertEqual(code, 0)
        return out

    def test_demo(self):
        code, out = _run_cli(self.tmp.name, "demo")
        self.assertEqual(code, 0)
        self.assertIn("Applications: 36", out)
        self.assertIn("Decisions staged: 32", out)

    def test_score_after_demo(self):
        self._demo()
        code, out = _run_cli(self.tmp.name, "score")
        self.assertEqual(code, 0)
        self.assertIn("Applications: 36", out)

    def test_ingest_and_score(self):
        path = Path(self.tmp.name) / "apps.jsonl"
        path.write_text(json.dumps({
            "application_id": "A1", "applicant": "Test", "loan_amount": 12000,
            "loan_purpose": "personal", "loan_term_months": 36,
            "submitted_date": "2026-11-02", "credit_score": 720,
            "on_time_pct": 97, "utilization_pct": 25, "inquiries_12m": 1,
            "delinquencies_24m": 0, "public_records": 0,
            "employment_tenure_months": 48, "annual_income_verified": 96000,
            "income_verification": "verified", "monthly_debts": 900,
        }) + "\n", encoding="utf-8")
        code, out = _run_cli(self.tmp.name, "ingest", str(path))
        self.assertEqual(code, 0)
        self.assertIn("Ingested 1 application", out)
        code, out = _run_cli(self.tmp.name, "score")
        self.assertEqual(code, 0)
        self.assertIn("Applications: 1", out)

    def test_decide_shows_recommendation_and_codes(self):
        self._demo()
        code, out = _run_cli(self.tmp.name, "decide", "APP-0028")
        self.assertEqual(code, 0)
        self.assertIn("decline", out)
        self.assertIn("DELINQUENT_PAST_OBLIGATIONS", out)

    def test_decide_abstained_reports_missing(self):
        self._demo()
        code, out = _run_cli(self.tmp.name, "decide", "APP-0033")
        self.assertEqual(code, 1)
        self.assertIn("insufficient data", out)
        self.assertIn("credit_score", out)

    def test_approve_and_decline(self):
        self._demo()
        code, out = _run_cli(self.tmp.name, "approve", "DEC-APP-0001",
                             "--approver", "Dana Approver")
        self.assertEqual(code, 0)
        self.assertIn("approved by Dana Approver", out)
        code, out = _run_cli(self.tmp.name, "decline", "DEC-APP-0002",
                             "--approver", "Dana Approver",
                             "--reason", "manual review")
        self.assertEqual(code, 0)
        self.assertIn("declined by Dana Approver", out)

    def test_approve_twice_fails(self):
        self._demo()
        _run_cli(self.tmp.name, "approve", "DEC-APP-0001",
                 "--approver", "Dana Approver")
        with self.assertRaises(ValueError):
            _run_cli(self.tmp.name, "approve", "DEC-APP-0001",
                     "--approver", "Dana Approver")

    def test_show(self):
        self._demo()
        code, out = _run_cli(self.tmp.name, "show", "APP-0001")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["application_id"], "APP-0001")
        self.assertEqual(data["risk"]["score"], 7)

    def test_alerts(self):
        self._demo()
        code, out = _run_cli(self.tmp.name, "alerts")
        self.assertEqual(code, 0)
        self.assertIn("high_risk_concentration", out)
        self.assertIn("fairness_disparity", out)

    def test_fairness(self):
        self._demo()
        code, out = _run_cli(self.tmp.name, "fairness")
        self.assertEqual(code, 0)
        self.assertIn("hispanic", out)
        self.assertIn("disparity", out)
        self.assertIn("inconclusive", out)

    def test_eval(self):
        code, out = _run_cli(self.tmp.name, "eval")
        self.assertEqual(code, 0)
        self.assertIn("20/20 golden checks passed", out)

    def test_missing_data_dir(self):
        with self.assertRaises(SystemExit):
            main(["demo"])


if __name__ == "__main__":
    unittest.main()
