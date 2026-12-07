"""Tests for rule-based risk scoring."""

import unittest
from datetime import date

from creditriskagent.models import Application
from creditriskagent.risk import score_application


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


class TestScoreMath(unittest.TestCase):
    def test_perfect_profile_scores_zero(self):
        app = _app(credit_score=800, on_time_pct=100, utilization_pct=5,
                   inquiries_12m=0, employment_tenure_months=60)
        risk = score_application(app)
        self.assertEqual(risk.score, 0)
        self.assertEqual(risk.band, "low")
        self.assertEqual(risk.factors, [])

    def test_credit_score_points(self):
        cases = [(780, 0), (720, 6), (680, 14), (620, 24), (580, 34), (520, 45)]
        for score, points in cases:
            with self.subTest(score=score):
                risk = score_application(_app(credit_score=score))
                factor = next(f for f in risk.factors if f.code == "credit_score") \
                    if points else None
                if points:
                    self.assertEqual(factor.points, points)
                else:
                    self.assertIsNone(factor)

    def test_payment_history_points(self):
        cases = [(99, 0), (96, 5), (92, 12), (85, 20), (70, 30)]
        for pct, points in cases:
            with self.subTest(pct=pct):
                risk = score_application(_app(on_time_pct=pct))
                total = sum(f.points for f in risk.factors)
                # base profile contributes 6 (credit) + 4 (util) + 3 (inq)
                self.assertEqual(total, 13 + points)

    def test_utilization_points(self):
        cases = [(5, 0), (20, 4), (40, 10), (60, 18), (80, 26)]
        for pct, points in cases:
            with self.subTest(pct=pct):
                risk = score_application(_app(utilization_pct=pct))
                total = sum(f.points for f in risk.factors)
                self.assertEqual(total, 14 + points)  # 6 + 5 + 3 base

    def test_inquiries_points(self):
        cases = [(0, 0), (2, 3), (4, 8), (6, 14)]
        for count, points in cases:
            with self.subTest(count=count):
                risk = score_application(_app(inquiries_12m=count))
                total = sum(f.points for f in risk.factors)
                self.assertEqual(total, 15 + points)  # 6 + 5 + 4 base

    def test_delinquency_points(self):
        cases = [(0, 0), (1, 15), (2, 25), (4, 35)]
        for count, points in cases:
            with self.subTest(count=count):
                risk = score_application(_app(delinquencies_24m=count))
                total = sum(f.points for f in risk.factors)
                self.assertEqual(total, 18 + points)  # 6+5+4+3 base

    def test_public_records_capped(self):
        risk = score_application(_app(public_records=3))
        factor = next(f for f in risk.factors if f.code == "public_records")
        self.assertEqual(factor.points, 24)  # 12 each, capped at 24

    def test_tenure_points(self):
        cases = [(48, 0), (24, 5), (9, 10), (3, 16)]
        for months, points in cases:
            with self.subTest(months=months):
                risk = score_application(_app(employment_tenure_months=months))
                total = sum(f.points for f in risk.factors)
                self.assertEqual(total, 18 + points)

    def test_stated_income_adds_points(self):
        app = _app(income_verification="stated",
                   annual_income_verified=None, annual_income_stated=96000)
        risk = score_application(app)
        factor = next(f for f in risk.factors
                      if f.code == "income_verification")
        self.assertEqual(factor.points, 6)

    def test_factors_sum_to_score(self):
        # 24+20+18+3+15+12+5 = 97, below the cap, so factors sum to score.
        risk = score_application(_app(credit_score=640, on_time_pct=88,
                                      utilization_pct=62, inquiries_12m=2,
                                      delinquencies_24m=1, public_records=1,
                                      employment_tenure_months=20))
        self.assertEqual(sum(f.points for f in risk.factors), 97)
        self.assertEqual(risk.score, 97)

    def test_factors_show_true_points_when_score_capped(self):
        # 24+20+18+14+25+12+16 = 129 uncapped; the score caps at 100
        # while the factors keep the true points (auditable, not hidden).
        risk = score_application(_app(credit_score=640, on_time_pct=88,
                                      utilization_pct=62, inquiries_12m=6,
                                      delinquencies_24m=2, public_records=1,
                                      employment_tenure_months=3))
        self.assertEqual(sum(f.points for f in risk.factors), 129)
        self.assertEqual(risk.score, 100)


class TestBands(unittest.TestCase):
    def test_band_edges(self):
        # score 24 -> low; 25 -> moderate; 49 -> moderate; 50 -> elevated;
        # 69 -> elevated; 70 -> high
        cases = [
            ({"credit_score": 720}, 18, "low"),
            ({"credit_score": 680, "on_time_pct": 94, "utilization_pct": 35,
              "inquiries_12m": 2, "employment_tenure_months": 24}, 44, "moderate"),
            ({"credit_score": 640, "on_time_pct": 90, "utilization_pct": 52,
              "inquiries_12m": 3, "employment_tenure_months": 19}, 67, "elevated"),
            ({"credit_score": 540, "on_time_pct": 82, "utilization_pct": 82,
              "inquiries_12m": 6, "delinquencies_24m": 2,
              "employment_tenure_months": 8}, 100, "high"),
        ]
        for over, score, band in cases:
            with self.subTest(score=score):
                risk = score_application(_app(**over))
                self.assertEqual(risk.score, score)
                self.assertEqual(risk.band, band)


class TestAbstention(unittest.TestCase):
    def test_missing_any_required_signal_abstains(self):
        for field in ("credit_score", "on_time_pct", "utilization_pct",
                      "inquiries_12m", "delinquencies_24m",
                      "employment_tenure_months", "monthly_debts"):
            with self.subTest(field=field):
                risk = score_application(_app(**{field: None}))
                self.assertTrue(risk.insufficient_data)
                self.assertIsNone(risk.score)
                self.assertIn(field, risk.missing_signals)
                self.assertEqual(risk.band, "")

    def test_missing_income_abstains(self):
        risk = score_application(_app(income_verification="unverified"))
        self.assertTrue(risk.insufficient_data)
        self.assertIn("effective_income", risk.missing_signals)

    def test_missing_public_records_does_not_abstain(self):
        risk = score_application(_app(public_records=None))
        self.assertFalse(risk.insufficient_data)
        self.assertIsNotNone(risk.score)


if __name__ == "__main__":
    unittest.main()
