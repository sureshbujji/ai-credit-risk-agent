"""Tests for core data models."""

import unittest
from datetime import date

from creditriskagent.models import (
    AdverseReason,
    Affordability,
    Application,
    ApplicationAssessment,
    CreditBook,
    CreditDecision,
    FairnessGroupReport,
    FairnessReport,
    RiskAssessment,
    RiskFactor,
)


def _app(**over):
    base = {
        "application_id": "A1",
        "applicant": "Test",
        "loan_amount": 10000,
        "loan_purpose": "personal",
        "loan_term_months": 36,
        "submitted_date": date(2026, 11, 2),
    }
    base.update(over)
    return Application(**base)


class TestApplication(unittest.TestCase):
    def test_round_trip(self):
        app = _app(credit_score=720, self_reported_group="white")
        data = app.to_dict()
        self.assertEqual(data["submitted_date"], "2026-11-02")
        self.assertEqual(Application.from_dict(data), app)

    def test_defaults(self):
        app = _app()
        self.assertIsNone(app.credit_score)
        self.assertEqual(app.status, "received")

    def test_book_lookup(self):
        book = CreditBook(applications=[_app(), _app(application_id="A2")])
        self.assertEqual(book.application_by_id("A2").applicant, "Test")
        self.assertIsNone(book.application_by_id("ZZ"))

    def test_book_round_trip(self):
        book = CreditBook(applications=[_app()], book_id="b1")
        self.assertEqual(CreditBook.from_dict(book.to_dict()), book)


class TestRiskAssessment(unittest.TestCase):
    def test_round_trip(self):
        risk = RiskAssessment(
            score=42,
            factors=[RiskFactor("credit_score", "credit score 680", 14)],
            band="moderate",
        )
        self.assertEqual(RiskAssessment.from_dict(risk.to_dict()), risk)

    def test_abstain_round_trip(self):
        risk = RiskAssessment(
            score=None, insufficient_data=True, missing_signals=["credit_score"]
        )
        restored = RiskAssessment.from_dict(risk.to_dict())
        self.assertIsNone(restored.score)
        self.assertTrue(restored.insufficient_data)


class TestAffordability(unittest.TestCase):
    def test_round_trip(self):
        aff = Affordability(
            monthly_income=8000, monthly_payment=375.48, apr=0.079,
            dti=0.1594, pti=0.0469, loan_to_income=0.125,
            income_source="verified",
        )
        self.assertEqual(Affordability.from_dict(aff.to_dict()), aff)


class TestCreditDecision(unittest.TestCase):
    def test_defaults(self):
        d = CreditDecision(decision_id="DEC-A1", application_id="A1",
                           recommended_outcome="approve")
        self.assertEqual(d.status, "pending_approval")
        self.assertIsNone(d.effective_outcome)
        self.assertIsNone(d.approved_by)

    def test_round_trip(self):
        d = CreditDecision(
            decision_id="DEC-A1", application_id="A1",
            recommended_outcome="refer", status="approved",
            effective_outcome="refer", approved_by="Boss",
            reasons=[AdverseReason("X", "why")],
            history=[{"action": "staged"}],
        )
        self.assertEqual(CreditDecision.from_dict(d.to_dict()), d)


class TestFairness(unittest.TestCase):
    def test_round_trip(self):
        report = FairnessReport(
            groups=[FairnessGroupReport("g", 5, 3, 0.6, 0.75, "compliant")],
            best_approval_rate=0.8,
            disparity_found=False,
        )
        self.assertEqual(FairnessReport.from_dict(report.to_dict()), report)


class TestApplicationAssessment(unittest.TestCase):
    def test_round_trip(self):
        a = ApplicationAssessment(
            application_id="A1", completeness=1.0,
            risk=RiskAssessment(score=18, band="low"),
            decision_id="DEC-A1", provider_note="note",
        )
        self.assertEqual(ApplicationAssessment.from_dict(a.to_dict()), a)

    def test_empty_round_trip(self):
        a = ApplicationAssessment(application_id="A1")
        self.assertEqual(ApplicationAssessment.from_dict(a.to_dict()), a)


if __name__ == "__main__":
    unittest.main()
