"""Tests for strict intake."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from creditriskagent.intake import (
    IntakeError,
    completeness_score,
    load_json,
    load_jsonl,
    validate_row,
)
from creditriskagent.models import Application


def _row(**over):
    base = {
        "application_id": "A1",
        "applicant": "Test",
        "loan_amount": 10000,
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


class TestValidateRow(unittest.TestCase):
    def test_valid_row(self):
        app = validate_row(_row(), 1)
        self.assertEqual(app.application_id, "A1")
        self.assertEqual(app.submitted_date, date(2026, 11, 2))

    def test_optional_signals_may_be_absent(self):
        row = _row()
        for key in ("credit_score", "on_time_pct", "utilization_pct",
                    "inquiries_12m", "delinquencies_24m", "public_records",
                    "employment_tenure_months", "annual_income_verified",
                    "monthly_debts", "self_reported_group"):
            del row[key]
        app = validate_row(row, 1)
        self.assertIsNone(app.credit_score)

    def test_missing_application_id(self):
        row = _row()
        del row["application_id"]
        with self.assertRaises(IntakeError) as ctx:
            validate_row(row, 3)
        self.assertIn("line 3", str(ctx.exception))
        self.assertIn("application_id", str(ctx.exception))

    def test_bad_loan_purpose(self):
        with self.assertRaises(IntakeError) as ctx:
            validate_row(_row(loan_purpose="yacht"), 2)
        self.assertIn("line 2", str(ctx.exception))
        self.assertIn("loan_purpose", str(ctx.exception))

    def test_negative_loan_amount(self):
        with self.assertRaises(IntakeError) as ctx:
            validate_row(_row(loan_amount=-100), 1)
        self.assertIn("loan_amount", str(ctx.exception))

    def test_zero_loan_amount(self):
        with self.assertRaises(IntakeError):
            validate_row(_row(loan_amount=0), 1)

    def test_credit_score_out_of_range(self):
        with self.assertRaises(IntakeError) as ctx:
            validate_row(_row(credit_score=900), 1)
        self.assertIn("credit_score", str(ctx.exception))

    def test_credit_score_must_be_int(self):
        with self.assertRaises(IntakeError):
            validate_row(_row(credit_score=720.5), 1)

    def test_bad_date(self):
        with self.assertRaises(IntakeError) as ctx:
            validate_row(_row(submitted_date="02/11/2026"), 1)
        self.assertIn("submitted_date", str(ctx.exception))

    def test_bad_verification_status(self):
        with self.assertRaises(IntakeError) as ctx:
            validate_row(_row(income_verification="maybe"), 1)
        self.assertIn("income_verification", str(ctx.exception))

    def test_non_object_row(self):
        with self.assertRaises(IntakeError):
            validate_row(["not", "a", "dict"], 1)

    def test_boolean_is_not_a_number(self):
        with self.assertRaises(IntakeError):
            validate_row(_row(credit_score=True), 1)


class TestLoadJsonl(unittest.TestCase):
    def _write(self, tmp, rows):
        path = Path(tmp) / "apps.jsonl"
        path.write_text("\n".join(json.dumps(r) for r in rows) + "\n",
                        encoding="utf-8")
        return path

    def test_loads_valid_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, [_row(), _row(application_id="A2")])
            apps = load_jsonl(path)
            self.assertEqual(len(apps), 2)

    def test_wholesale_reject_on_bad_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, [_row(), _row(application_id="A2",
                                                  loan_amount=-5)])
            with self.assertRaises(IntakeError) as ctx:
                load_jsonl(path)
            self.assertIn("line 2", str(ctx.exception))
            self.assertIn("loan_amount", str(ctx.exception))

    def test_invalid_json_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.jsonl"
            path.write_text(json.dumps(_row()) + "\nnot json\n",
                            encoding="utf-8")
            with self.assertRaises(IntakeError) as ctx:
                load_jsonl(path)
            self.assertIn("line 2", str(ctx.exception))

    def test_duplicate_ids_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, [_row(), _row(applicant="Other")])
            with self.assertRaises(IntakeError) as ctx:
                load_jsonl(path)
            self.assertIn("duplicate", str(ctx.exception))
            self.assertIn("A1", str(ctx.exception))

    def test_blank_lines_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.jsonl"
            path.write_text(json.dumps(_row()) + "\n\n", encoding="utf-8")
            self.assertEqual(len(load_jsonl(path)), 1)


class TestLoadJson(unittest.TestCase):
    def test_list_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.json"
            path.write_text(json.dumps([_row()]), encoding="utf-8")
            self.assertEqual(len(load_json(path)), 1)

    def test_book_form(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.json"
            path.write_text(json.dumps({"applications": [_row()]}),
                            encoding="utf-8")
            self.assertEqual(len(load_json(path)), 1)

    def test_bad_record_names_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.json"
            path.write_text(json.dumps([_row(), _row(credit_score=999)]),
                            encoding="utf-8")
            with self.assertRaises(IntakeError) as ctx:
                load_json(path)
            self.assertIn("line 2", str(ctx.exception))

    def test_non_list_top_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "apps.json"
            path.write_text(json.dumps({"nope": 1}), encoding="utf-8")
            with self.assertRaises(IntakeError):
                load_json(path)


class TestCompleteness(unittest.TestCase):
    def test_full_is_1(self):
        app = Application(**{**_row(), "submitted_date": date(2026, 11, 2)})
        self.assertEqual(completeness_score(app), 1.0)

    def test_missing_signals_lower_score(self):
        app = Application(**{**_row(), "submitted_date": date(2026, 11, 2),
                             "credit_score": None, "self_reported_group": None})
        self.assertEqual(completeness_score(app), 0.8)

    def test_empty_is_0(self):
        app = Application(application_id="A1", applicant="T", loan_amount=1,
                          loan_purpose="personal", loan_term_months=12,
                          submitted_date=date(2026, 11, 2))
        self.assertEqual(completeness_score(app), 0.0)


if __name__ == "__main__":
    unittest.main()
