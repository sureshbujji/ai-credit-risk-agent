"""Tests for credit decisions and the approval gate."""

import unittest
from datetime import date

from creditriskagent.affordability import compute_affordability
from creditriskagent.config import Config
from creditriskagent.decisions import (
    approve,
    decline,
    recommend_outcome,
    stage_decision,
)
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


def _assess(app):
    risk = score_application(app)
    aff = None if risk.insufficient_data else compute_affordability(app, risk)
    return risk, aff


class TestRecommendOutcome(unittest.TestCase):
    def test_clean_profile_approves(self):
        app = _app()
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "approve")

    def test_score_at_decline_threshold_declines(self):
        app = _app(credit_score=540, on_time_pct=82, utilization_pct=82,
                   inquiries_12m=6, delinquencies_24m=2,
                   employment_tenure_months=8)
        risk, aff = _assess(app)
        self.assertEqual(risk.score, 100)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "decline")

    def test_score_at_refer_threshold_refers(self):
        app = _app(credit_score=640, on_time_pct=90, utilization_pct=52,
                   inquiries_12m=3, employment_tenure_months=19)
        risk, aff = _assess(app)
        self.assertEqual(risk.score, 67)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "refer")

    def test_dti_decline(self):
        app = _app(loan_amount=35000, loan_term_months=60,
                   annual_income_verified=48000, monthly_debts=2100)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "decline")

    def test_dti_refer(self):
        app = _app(loan_amount=20000, loan_term_months=60, credit_score=680,
                   on_time_pct=94, utilization_pct=35, inquiries_12m=2,
                   employment_tenure_months=24, annual_income_verified=60000,
                   monthly_debts=1750)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "refer")

    def test_three_delinquencies_decline(self):
        app = _app(delinquencies_24m=3)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "decline")

    def test_two_public_records_decline(self):
        app = _app(public_records=2)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "decline")

    def test_credit_below_550_declines(self):
        app = _app(credit_score=540, on_time_pct=99, utilization_pct=10,
                   inquiries_12m=0, employment_tenure_months=60)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "decline")

    def test_stated_income_refers(self):
        app = _app(income_verification="stated",
                   annual_income_verified=None, annual_income_stated=96000)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "refer")

    def test_high_utilization_refers(self):
        app = _app(utilization_pct=80)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "refer")

    def test_many_inquiries_refers(self):
        app = _app(inquiries_12m=5)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "refer")

    def test_one_public_record_refers(self):
        app = _app(public_records=1)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "refer")

    def test_abstention_has_no_outcome(self):
        app = _app(credit_score=None)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG),
                         "insufficient_data")

    def test_decline_beats_refer(self):
        # Score 100 AND stated income: decline wins over refer.
        app = _app(credit_score=540, on_time_pct=82, utilization_pct=82,
                   inquiries_12m=6, delinquencies_24m=2,
                   employment_tenure_months=8, income_verification="stated",
                   annual_income_verified=None, annual_income_stated=58000)
        risk, aff = _assess(app)
        self.assertEqual(recommend_outcome(app, risk, aff, CFG), "decline")


class TestStageDecision(unittest.TestCase):
    def test_staged_pending_approval(self):
        app = _app()
        risk, aff = _assess(app)
        decision = stage_decision(app, risk, aff, CFG)
        self.assertIsNotNone(decision)
        self.assertEqual(decision.status, "pending_approval")
        self.assertIsNone(decision.effective_outcome)
        self.assertEqual(decision.decision_id, "DEC-A1")
        self.assertEqual(decision.recommended_outcome, "approve")

    def test_abstention_stages_nothing(self):
        app = _app(credit_score=None)
        risk, aff = _assess(app)
        self.assertIsNone(stage_decision(app, risk, aff, CFG))

    def test_history_records_staging(self):
        app = _app()
        risk, aff = _assess(app)
        decision = stage_decision(app, risk, aff, CFG)
        self.assertEqual(decision.history[0]["action"], "staged")


class TestApprovalGate(unittest.TestCase):
    def _staged(self, **over):
        app = _app(**over)
        risk, aff = _assess(app)
        return stage_decision(app, risk, aff, CFG)

    def test_approve_requires_named_approver(self):
        decision = self._staged()
        with self.assertRaises(ValueError):
            approve(decision, "")
        with self.assertRaises(ValueError):
            approve(decision, "   ")

    def test_approve_makes_recommendation_effective(self):
        decision = self._staged()
        approve(decision, "Dana Approver")
        self.assertEqual(decision.status, "approved")
        self.assertEqual(decision.effective_outcome, "approve")
        self.assertEqual(decision.approved_by, "Dana Approver")

    def test_approve_referral_keeps_refer_effective(self):
        decision = self._staged(utilization_pct=80)
        self.assertEqual(decision.recommended_outcome, "refer")
        approve(decision, "Dana Approver")
        self.assertEqual(decision.effective_outcome, "refer")

    def test_cannot_approve_twice(self):
        decision = self._staged()
        approve(decision, "Dana Approver")
        with self.assertRaises(ValueError):
            approve(decision, "Someone Else")

    def test_decline_requires_named_approver(self):
        decision = self._staged()
        with self.assertRaises(ValueError):
            decline(decision, "")

    def test_decline_overrides_to_decline(self):
        decision = self._staged()
        decline(decision, "Dana Approver", "manual review")
        self.assertEqual(decision.status, "declined")
        self.assertEqual(decision.effective_outcome, "decline")
        self.assertEqual(decision.approved_by, "Dana Approver")

    def test_cannot_decline_after_approve(self):
        decision = self._staged()
        approve(decision, "Dana Approver")
        with self.assertRaises(ValueError):
            decline(decision, "Dana Approver")

    def test_history_records_actions(self):
        decision = self._staged()
        approve(decision, "Dana Approver")
        actions = [h["action"] for h in decision.history]
        self.assertEqual(actions, ["staged", "approved"])


if __name__ == "__main__":
    unittest.main()
