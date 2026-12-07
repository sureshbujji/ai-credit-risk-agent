"""Tests for threshold alerts with persisted cooldowns."""

import unittest
from datetime import date

from creditriskagent.alerts import AlertEngine, AlertRule, default_rules
from creditriskagent.config import Config
from creditriskagent.fairness import FairnessReport, FairnessGroupReport
from creditriskagent.models import (
    Application,
    ApplicationAssessment,
    CreditDecision,
    RiskAssessment,
)

CFG = Config(data_dir="/tmp/x")


def _app(app_id):
    return Application(
        application_id=app_id, applicant="T", loan_amount=10000,
        loan_purpose="personal", loan_term_months=36,
        submitted_date=date(2026, 11, 2),
    )


def _assessment(app_id, score):
    risk = RiskAssessment(score=score, band="high" if score >= 70 else "low")
    return ApplicationAssessment(application_id=app_id, risk=risk)


def _decision(app_id, outcome):
    return CreditDecision(decision_id=f"DEC-{app_id}", application_id=app_id,
                          recommended_outcome=outcome)


def _run(engine, assessments, decisions, fairness=None, n_apps=None):
    apps = [_app(aid) for aid in assessments] or [_app("A1")]
    return engine.evaluate(
        default_rules(CFG),
        applications=apps,
        assessments=assessments,
        decisions=decisions,
        fairness=fairness or FairnessReport(),
        high_risk_threshold=CFG.high_risk_threshold,
    )


class TestAlertRules(unittest.TestCase):
    def test_default_rules_cover_all_five(self):
        rules = default_rules(CFG)
        self.assertEqual(
            {r.rule for r in rules},
            {"high_risk_concentration", "fairness_disparity",
             "referral_backlog", "insufficient_data_share",
             "per_application_high_risk"},
        )

    def test_rule_round_trip(self):
        rule = AlertRule("x", "high", "desc", 0.5)
        self.assertEqual(AlertRule.from_dict(rule.to_dict()), rule)


class TestHighRiskConcentration(unittest.TestCase):
    def test_fires_above_share_threshold(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {f"A{i}": _assessment(f"A{i}", 80 if i < 3 else 10)
                       for i in range(10)}
        alerts = _run(engine, assessments, {})
        rules = {a.rule for a in alerts}
        self.assertIn("high_risk_concentration", rules)

    def test_does_not_fire_below_threshold(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {f"A{i}": _assessment(f"A{i}", 80 if i < 1 else 10)
                       for i in range(10)}
        alerts = _run(engine, assessments, {})
        self.assertNotIn("high_risk_concentration",
                         {a.rule for a in alerts})

    def test_per_application_alerts_carry_id(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {"A1": _assessment("A1", 90),
                       "A2": _assessment("A2", 10)}
        alerts = _run(engine, assessments, {})
        per_app = [a for a in alerts if a.rule == "per_application_high_risk"]
        self.assertEqual(len(per_app), 1)
        self.assertEqual(per_app[0].application_id, "A1")


class TestFairnessDisparityAlert(unittest.TestCase):
    def test_fires_on_disparity(self):
        engine = AlertEngine(cooldown_minutes=60)
        fairness = FairnessReport(
            groups=[FairnessGroupReport("g", 10, 5, 0.5, 0.625, "disparity")],
            best_approval_rate=0.8, disparity_found=True,
        )
        alerts = _run(engine, {"A1": _assessment("A1", 10)}, {}, fairness)
        self.assertIn("fairness_disparity", {a.rule for a in alerts})

    def test_quiet_when_compliant(self):
        engine = AlertEngine(cooldown_minutes=60)
        fairness = FairnessReport(
            groups=[FairnessGroupReport("g", 10, 8, 0.8, 1.0, "compliant")],
            best_approval_rate=0.8, disparity_found=False,
        )
        alerts = _run(engine, {"A1": _assessment("A1", 10)}, {}, fairness)
        self.assertNotIn("fairness_disparity", {a.rule for a in alerts})


class TestReferralBacklog(unittest.TestCase):
    def test_fires_at_threshold(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {f"A{i}": _assessment(f"A{i}", 10) for i in range(10)}
        decisions = {f"A{i}": _decision(f"A{i}", "refer") for i in range(10)}
        alerts = _run(engine, assessments, decisions)
        self.assertIn("referral_backlog", {a.rule for a in alerts})

    def test_approved_referrals_do_not_count(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {f"A{i}": _assessment(f"A{i}", 10) for i in range(10)}
        decisions = {}
        for i in range(10):
            d = _decision(f"A{i}", "refer")
            d.status = "approved"
            decisions[f"A{i}"] = d
        alerts = _run(engine, assessments, decisions)
        self.assertNotIn("referral_backlog", {a.rule for a in alerts})


class TestInsufficientDataShare(unittest.TestCase):
    def test_fires_above_threshold(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {"A1": _assessment("A1", 10)}
        apps = [_app(f"A{i}") for i in range(10)]
        alerts = engine.evaluate(
            default_rules(CFG), applications=apps, assessments=assessments,
            decisions={}, fairness=FairnessReport(),
            high_risk_threshold=70,
        )
        self.assertIn("insufficient_data_share", {a.rule for a in alerts})

    def test_quiet_below_threshold(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {f"A{i}": _assessment(f"A{i}", 10) for i in range(10)}
        alerts = _run(engine, assessments, {})
        self.assertNotIn("insufficient_data_share",
                         {a.rule for a in alerts})


class TestCooldowns(unittest.TestCase):
    def test_second_evaluation_fires_nothing(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {"A1": _assessment("A1", 90)}
        first = _run(engine, assessments, {})
        self.assertTrue(first)
        second = _run(engine, assessments, {})
        self.assertEqual(second, [])

    def test_cooldowns_survive_serialisation(self):
        engine = AlertEngine(cooldown_minutes=60)
        assessments = {"A1": _assessment("A1", 90)}
        _run(engine, assessments, {})
        restored = AlertEngine(
            cooldown_minutes=60,
            cooldowns=AlertEngine.cooldowns_from_dict(
                engine.cooldowns_to_dict()
            ),
        )
        self.assertEqual(_run(restored, assessments, {}), [])

    def test_zero_cooldown_refires(self):
        engine = AlertEngine(cooldown_minutes=0)
        assessments = {"A1": _assessment("A1", 90)}
        self.assertTrue(_run(engine, assessments, {}))
        self.assertTrue(_run(engine, assessments, {}))

    def test_different_applications_have_different_keys(self):
        engine = AlertEngine(cooldown_minutes=60)
        first = _run(engine, {"A1": _assessment("A1", 90)}, {})
        self.assertTrue(first)
        second = _run(engine, {"A2": _assessment("A2", 90)}, {})
        self.assertTrue(any(a.rule == "per_application_high_risk"
                            for a in second))


if __name__ == "__main__":
    unittest.main()
