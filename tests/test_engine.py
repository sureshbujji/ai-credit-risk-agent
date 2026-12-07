"""Tests for the engine pipeline."""

import json
import tempfile
import unittest
from pathlib import Path

from creditriskagent.config import Config
from creditriskagent.engine import Engine


def _row(app_id, **over):
    base = {
        "application_id": app_id,
        "applicant": "Test",
        "loan_amount": 12000,
        "loan_purpose": "personal",
        "loan_term_months": 36,
        "submitted_date": "2026-11-02",
        "credit_score": 720,
        "on_time_pct": 97,
        "utilization_pct": 25,
        "inquiries_12m": 1,
        "delinquencies_24m": 0,
        "public_records": 0,
        "employment_tenure_months": 48,
        "annual_income_verified": 96000,
        "income_verification": "verified",
        "monthly_debts": 900,
        "self_reported_group": "white",
    }
    base.update(over)
    return base


class EngineTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.engine = Engine(Config(data_dir=self.tmp.name))

    def _ingest_rows(self, rows):
        path = Path(self.tmp.name) / "apps.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                        encoding="utf-8")
        return self.engine.ingest_file(path)


class TestIngest(EngineTestCase):
    def test_ingest_and_load_book(self):
        book = self._ingest_rows([_row("A1"), _row("A2")])
        self.assertEqual(len(book.applications), 2)
        self.assertEqual(len(self.engine.load_book().applications), 2)

    def test_ingest_twice_appends(self):
        self._ingest_rows([_row("A1")])
        self._ingest_rows([_row("A2")])
        self.assertEqual(len(self.engine.load_book().applications), 2)

    def test_ingest_duplicate_against_book_rejected(self):
        self._ingest_rows([_row("A1")])
        with self.assertRaises(ValueError):
            self._ingest_rows([_row("A1")])

    def test_ingest_bad_file_rejected(self):
        path = Path(self.tmp.name) / "bad.jsonl"
        path.write_text('{"application_id": "A1"}\n', encoding="utf-8")
        with self.assertRaises(ValueError):
            self.engine.ingest_file(path)

    def test_audit_records_ingest(self):
        self._ingest_rows([_row("A1")])
        actions = [e["action"] for e in self.engine.audit.read_all()]
        self.assertIn("ingest", actions)


class TestPipeline(EngineTestCase):
    def test_pipeline_requires_applications(self):
        with self.assertRaises(ValueError):
            self.engine.run_pipeline()

    def test_full_pipeline(self):
        self._ingest_rows([
            _row("A1"),
            _row("A2", credit_score=540, on_time_pct=82, utilization_pct=82,
                 inquiries_12m=6, delinquencies_24m=2,
                 employment_tenure_months=8),
            _row("A3", credit_score=None),
        ])
        report = self.engine.run_pipeline()
        stats = report["stats"]
        self.assertEqual(stats["applications"], 3)
        self.assertEqual(stats["decisions"], {"approve": 1, "decline": 1})
        self.assertEqual(stats["abstained"], 1)
        self.assertEqual(stats["high_risk"], 1)
        self.assertEqual(stats["decisions_staged"], 2)
        self.assertEqual(stats["decisions_approved"], 0)
        self.assertIn("summary", report)
        self.assertIn("fairness", report)

    def test_abstained_application_gets_no_decision(self):
        self._ingest_rows([_row("A1", credit_score=None)])
        report = self.engine.run_pipeline()
        self.assertEqual(report["decisions"], [])
        self.assertEqual(report["assessments"][0]["decision_id"], None)

    def test_provider_note_recorded_but_never_overrides(self):
        self._ingest_rows([_row("A1")])
        report = self.engine.run_pipeline()
        assessment = report["assessments"][0]
        self.assertIn("suggestion only", assessment["provider_note"])
        self.assertEqual(assessment["risk"]["score"], 18)

    def test_second_run_reuses_staged_decisions(self):
        self._ingest_rows([_row("A1")])
        first = self.engine.run_pipeline()
        self.engine.approve_decision("DEC-A1", "Dana Approver")
        second = self.engine.run_pipeline()
        decision = [d for d in second["decisions"]
                    if d["decision_id"] == "DEC-A1"][0]
        self.assertEqual(decision["status"], "approved")
        self.assertEqual(second["stats"]["decisions_approved"], 1)

    def test_audit_records_pipeline(self):
        self._ingest_rows([_row("A1")])
        self.engine.run_pipeline()
        actions = [e["action"] for e in self.engine.audit.read_all()]
        self.assertIn("pipeline", actions)


class TestLookups(EngineTestCase):
    def test_get_assessment_unknown_raises(self):
        with self.assertRaises(KeyError):
            self.engine.get_assessment("ZZ")

    def test_get_decision_unknown_raises(self):
        with self.assertRaises(KeyError):
            self.engine.get_decision("DEC-ZZ")

    def test_get_fairness_before_pipeline_raises(self):
        with self.assertRaises(KeyError):
            self.engine.get_fairness()

    def test_list_alerts_empty_before_pipeline(self):
        self.assertEqual(self.engine.list_alerts(), [])


class TestApprovalGate(EngineTestCase):
    def setUp(self):
        super().setUp()
        self._ingest_rows([_row("A1"), _row("A2", utilization_pct=80)])
        self.engine.run_pipeline()

    def test_approve_decision(self):
        decision = self.engine.approve_decision("DEC-A1", "Dana Approver")
        self.assertEqual(decision.status, "approved")
        self.assertEqual(decision.effective_outcome, "approve")
        book = self.engine.load_book()
        self.assertEqual(book.application_by_id("A1").status, "approved")

    def test_decline_decision(self):
        decision = self.engine.decline_decision(
            "DEC-A2", "Dana Approver", "manual review")
        self.assertEqual(decision.status, "declined")
        self.assertEqual(decision.effective_outcome, "decline")

    def test_approve_twice_raises(self):
        self.engine.approve_decision("DEC-A1", "Dana Approver")
        with self.assertRaises(ValueError):
            self.engine.approve_decision("DEC-A1", "Dana Approver")

    def test_approve_unknown_raises(self):
        with self.assertRaises(KeyError):
            self.engine.approve_decision("DEC-ZZ", "Dana Approver")

    def test_audit_records_approval(self):
        self.engine.approve_decision("DEC-A1", "Dana Approver")
        entries = [e for e in self.engine.audit.read_all()
                   if e["action"] == "approve"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["approver"], "Dana Approver")


if __name__ == "__main__":
    unittest.main()
