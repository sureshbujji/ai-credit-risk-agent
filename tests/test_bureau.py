"""Tests for bureau-style signal aggregation."""

import unittest
from datetime import date

from creditriskagent.bureau import (
    aggregate_signals,
    credit_score_band,
    effective_income,
    missing_signals,
)
from creditriskagent.models import Application


def _app(**over):
    base = {
        "application_id": "A1",
        "applicant": "Test",
        "loan_amount": 10000,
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


class TestCreditScoreBand(unittest.TestCase):
    def test_boundaries(self):
        cases = [
            (850, "excellent"), (750, "excellent"), (749, "good"),
            (700, "good"), (699, "fair"), (650, "fair"), (649, "below_average"),
            (600, "below_average"), (599, "poor"), (550, "poor"),
            (549, "very_poor"), (300, "very_poor"),
        ]
        for score, band in cases:
            with self.subTest(score=score):
                self.assertEqual(credit_score_band(score), band)


class TestEffectiveIncome(unittest.TestCase):
    def test_verified_uses_verified_income(self):
        income, source = effective_income(_app())
        self.assertEqual((income, source), (96000, "verified"))

    def test_stated_uses_stated_income(self):
        app = _app(income_verification="stated",
                   annual_income_verified=None,
                   annual_income_stated=80000)
        self.assertEqual(effective_income(app), (80000, "stated"))

    def test_unverified_is_unusable(self):
        app = _app(income_verification="unverified")
        self.assertEqual(effective_income(app), (None, None))

    def test_missing_verification_is_unusable(self):
        app = _app(income_verification=None)
        self.assertEqual(effective_income(app), (None, None))

    def test_verified_but_no_verified_income(self):
        app = _app(annual_income_verified=None)
        self.assertEqual(effective_income(app), (None, None))

    def test_stated_but_no_stated_income(self):
        app = _app(income_verification="stated",
                   annual_income_verified=None, annual_income_stated=None)
        self.assertEqual(effective_income(app), (None, None))


class TestAggregateSignals(unittest.TestCase):
    def test_band_included(self):
        signals = aggregate_signals(_app())
        self.assertEqual(signals["credit_score_band"], "good")
        self.assertEqual(signals["effective_income"], 96000)
        self.assertEqual(signals["income_source"], "verified")

    def test_missing_credit_score_gives_none_band(self):
        signals = aggregate_signals(_app(credit_score=None))
        self.assertIsNone(signals["credit_score_band"])


class TestMissingSignals(unittest.TestCase):
    def test_complete_app_has_none_missing(self):
        self.assertEqual(missing_signals(_app()), [])

    def test_each_required_signal_listed(self):
        app = _app(credit_score=None, on_time_pct=None, utilization_pct=None,
                   inquiries_12m=None, delinquencies_24m=None,
                   employment_tenure_months=None, monthly_debts=None,
                   income_verification="unverified")
        missing = missing_signals(app)
        for name in ("credit_score", "on_time_pct", "utilization_pct",
                     "inquiries_12m", "delinquencies_24m",
                     "employment_tenure_months", "effective_income",
                     "monthly_debts"):
            self.assertIn(name, missing)

    def test_public_records_not_required(self):
        # public_records is optional: a missing value never blocks scoring.
        app = _app(public_records=None)
        self.assertNotIn("public_records", missing_signals(app))


if __name__ == "__main__":
    unittest.main()
