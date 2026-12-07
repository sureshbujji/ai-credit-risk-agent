"""Tests for affordability checks."""

import unittest
from datetime import date

from creditriskagent.affordability import (
    APR_BY_BAND,
    apr_for_band,
    compute_affordability,
    monthly_payment,
)
from creditriskagent.models import Application
from creditriskagent.risk import score_application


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


class TestMonthlyPayment(unittest.TestCase):
    def test_known_payment(self):
        self.assertEqual(monthly_payment(12000, 0.079, 36), 375.48)

    def test_zero_rate(self):
        self.assertEqual(monthly_payment(12000, 0.0, 12), 1000.0)

    def test_longer_term_lower_payment(self):
        short = monthly_payment(20000, 0.109, 36)
        long = monthly_payment(20000, 0.109, 60)
        self.assertLess(long, short)

    def test_invalid_term(self):
        with self.assertRaises(ValueError):
            monthly_payment(10000, 0.079, 0)


class TestAprForBand(unittest.TestCase):
    def test_bands(self):
        self.assertEqual(APR_BY_BAND["low"], 0.079)
        self.assertEqual(APR_BY_BAND["moderate"], 0.109)
        self.assertEqual(APR_BY_BAND["elevated"], 0.149)
        self.assertEqual(APR_BY_BAND["high"], 0.199)
        self.assertEqual(apr_for_band("low"), 0.079)

    def test_unknown_band(self):
        with self.assertRaises(ValueError):
            apr_for_band("nope")


class TestComputeAffordability(unittest.TestCase):
    def test_full_calculation(self):
        app = _app()
        aff = compute_affordability(app, score_application(app))
        self.assertEqual(aff.monthly_income, 8000.0)
        self.assertEqual(aff.monthly_payment, 375.48)
        self.assertEqual(aff.apr, 0.079)
        self.assertEqual(aff.dti, 0.1594)
        self.assertEqual(aff.pti, 0.0469)
        self.assertEqual(aff.loan_to_income, 0.125)
        self.assertEqual(aff.income_source, "verified")

    def test_stated_income_source(self):
        app = _app(income_verification="stated",
                   annual_income_verified=None, annual_income_stated=96000)
        aff = compute_affordability(app, score_application(app))
        self.assertEqual(aff.income_source, "stated")

    def test_abstained_raises(self):
        app = _app(credit_score=None)
        with self.assertRaises(ValueError):
            compute_affordability(app, score_application(app))

    def test_unverified_income_raises(self):
        app = _app(income_verification="unverified")
        with self.assertRaises(ValueError):
            compute_affordability(app, score_application(app))

    def test_missing_debts_raises(self):
        app = _app(monthly_debts=None)
        with self.assertRaises(ValueError):
            compute_affordability(app, score_application(app))

    def test_dti_includes_existing_debts(self):
        app = _app(monthly_debts=2000)
        aff = compute_affordability(app, score_application(app))
        self.assertEqual(aff.dti, round((2000 + 375.48) / 8000, 4))

    def test_high_band_uses_high_apr(self):
        app = _app(credit_score=540, on_time_pct=82, utilization_pct=82,
                   inquiries_12m=6, delinquencies_24m=2,
                   employment_tenure_months=8)
        aff = compute_affordability(app, score_application(app))
        self.assertEqual(aff.apr, 0.199)


if __name__ == "__main__":
    unittest.main()
