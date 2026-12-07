"""Tests for adverse-action reason codes."""

import unittest
from datetime import date

from creditriskagent.adverse_action import CODE_TEXT, adverse_reasons
from creditriskagent.affordability import compute_affordability
from creditriskagent.config import Config
from creditriskagent.models import Application
from creditriskagent.risk import score_application

CFG = Config(data_dir="/tmp/x")


def _app(**over):
    base = {
        "application_id": "A1",
        "applicant": "Test",
        "loan_amount": 12000,
        "loan_purpose": "personal",
        "loan_term_months": 36,
        "submitted_date": date(2026, 11, 2),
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
    }
    base.update(over)
    return Application(**base)


def _codes(app, outcome):
    risk = score_application(app)
    aff = None if risk.insufficient_data else compute_affordability(app, risk)
    return {r.code for r in adverse_reasons(app, risk, aff, outcome, CFG)}


class TestAdverseReasons(unittest.TestCase):
    def test_approve_has_no_reasons(self):
        self.assertEqual(_codes(_app(), "approve"), set())

    def test_insufficient_data_only(self):
        app = _app(credit_score=None)
        self.assertEqual(_codes(app, "refer"), {"INSUFFICIENT_DATA"})

    def test_low_credit(self):
        codes = _codes(_app(credit_score=600), "refer")
        self.assertIn("INSUFFICIENT_CREDIT_HISTORY", codes)

    def test_delinquency(self):
        codes = _codes(_app(delinquencies_24m=1), "refer")
        self.assertIn("DELINQUENT_PAST_OBLIGATIONS", codes)

    def test_excessive_obligations(self):
        app = _app(loan_amount=35000, loan_term_months=60,
                   annual_income_verified=48000, monthly_debts=2100)
        codes = _codes(app, "decline")
        self.assertIn("EXCESSIVE_OBLIGATIONS", codes)

    def test_insufficient_income_pti(self):
        app = _app(loan_amount=22000, loan_term_months=36, credit_score=640,
                   on_time_pct=92, utilization_pct=45, inquiries_12m=3,
                   employment_tenure_months=20, annual_income_verified=36000,
                   monthly_debts=500)
        codes = _codes(app, "refer")
        self.assertIn("INSUFFICIENT_INCOME_FOR_AMOUNT", codes)

    def test_high_utilization(self):
        codes = _codes(_app(utilization_pct=80), "refer")
        self.assertIn("HIGH_REVOLVING_UTILIZATION", codes)

    def test_too_many_inquiries(self):
        codes = _codes(_app(inquiries_12m=5), "refer")
        self.assertIn("TOO_MANY_RECENT_INQUIRIES", codes)

    def test_public_records(self):
        codes = _codes(_app(public_records=1), "refer")
        self.assertIn("PUBLIC_RECORDS_PRESENT", codes)

    def test_stated_income(self):
        app = _app(income_verification="stated",
                   annual_income_verified=None, annual_income_stated=96000)
        codes = _codes(app, "refer")
        self.assertIn("INCOME_NOT_VERIFIED", codes)

    def test_fallback_code_when_nothing_else_applies(self):
        # Score-based referral with no single-factor trigger: score 60-79
        # driven by a spread of small factors.
        app = _app(credit_score=640, on_time_pct=90, utilization_pct=52,
                   inquiries_12m=3, employment_tenure_months=19)
        codes = _codes(app, "refer")
        self.assertEqual(codes, {"ELEVATED_RISK_SCORE"})

    def test_every_code_has_plain_language(self):
        for code, text in CODE_TEXT.items():
            self.assertTrue(text.strip())
            self.assertNotIn(code, text)

    def test_reasons_carry_plain_language(self):
        app = _app(credit_score=600)
        risk = score_application(app)
        aff = compute_affordability(app, risk)
        reasons = adverse_reasons(app, risk, aff, "refer", CFG)
        self.assertTrue(all(r.plain_language for r in reasons))


if __name__ == "__main__":
    unittest.main()
