"""Tests for fairness monitoring (4/5ths rule)."""

import unittest
from datetime import date

from creditriskagent.config import Config
from creditriskagent.fairness import compute_fairness
from creditriskagent.models import Application, CreditDecision

CFG = Config(data_dir="/tmp/x")


def _app(app_id, group, approve_it):
    kwargs = {
        "application_id": app_id,
        "applicant": "T",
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
        "self_reported_group": group,
    }
    if not approve_it:
        kwargs["credit_score"] = 540
    return Application(**kwargs)


def _decision(app_id, outcome):
    return CreditDecision(decision_id=f"DEC-{app_id}", application_id=app_id,
                          recommended_outcome=outcome)


def _build(spec):
    """spec: {group: (approves, declines)} -> (apps, decisions)."""
    apps, decisions = [], {}
    for group, (n_approve, n_decline) in spec.items():
        for i in range(n_approve):
            app = _app(f"{group}-a{i}", group, True)
            apps.append(app)
            decisions[app.application_id] = _decision(app.application_id, "approve")
        for i in range(n_decline):
            app = _app(f"{group}-d{i}", group, False)
            apps.append(app)
            decisions[app.application_id] = _decision(app.application_id, "decline")
    return apps, decisions


class TestFairness(unittest.TestCase):
    def test_equal_rates_compliant(self):
        apps, decisions = _build({"g1": (5, 5), "g2": (5, 5)})
        report = compute_fairness(apps, decisions, CFG)
        self.assertFalse(report.disparity_found)
        self.assertEqual(report.best_approval_rate, 0.5)
        self.assertTrue(all(g.status == "compliant" for g in report.groups))

    def test_four_fifths_boundary(self):
        # best 0.8; 0.8 * 0.8 = 0.64 -> a group at 0.64 is compliant,
        # a group at 0.6 is a disparity.
        apps, decisions = _build({"best": (8, 2), "edge": (16, 9), "low": (6, 4)})
        report = compute_fairness(apps, decisions, CFG)
        by_group = {g.group: g for g in report.groups}
        self.assertEqual(by_group["edge"].approval_rate, 0.64)
        self.assertEqual(by_group["edge"].status, "compliant")
        self.assertEqual(by_group["low"].approval_rate, 0.6)
        self.assertEqual(by_group["low"].status, "disparity")
        self.assertTrue(report.disparity_found)

    def test_small_group_inconclusive_not_compliant(self):
        apps, decisions = _build({"big": (8, 2), "small": (1, 2)})
        report = compute_fairness(apps, decisions, CFG)
        by_group = {g.group: g for g in report.groups}
        self.assertEqual(by_group["small"].status, "inconclusive")
        self.assertIsNone(by_group["small"].approval_rate)
        self.assertIsNone(by_group["small"].ratio_to_best)
        # A small group must not be called compliant either.
        self.assertNotEqual(by_group["small"].status, "compliant")

    def test_small_group_does_not_set_best_rate(self):
        # The 100% small group must not become the "best" rate.
        apps, decisions = _build({"big": (8, 2), "tiny": (2, 0)})
        report = compute_fairness(apps, decisions, CFG)
        self.assertEqual(report.best_approval_rate, 0.8)

    def test_abstained_applications_not_counted(self):
        apps, decisions = _build({"g1": (5, 5)})
        abstained = _app("g1-x", "g1", True)
        apps.append(abstained)  # no decision -> abstained
        report = compute_fairness(apps, decisions, CFG)
        by_group = {g.group: g for g in report.groups}
        self.assertEqual(by_group["g1"].applications, 10)

    def test_missing_group_not_counted(self):
        apps, decisions = _build({"g1": (5, 5)})
        app = _app("none-1", None, True)
        apps.append(app)
        decisions[app.application_id] = _decision(app.application_id, "approve")
        report = compute_fairness(apps, decisions, CFG)
        self.assertEqual([g.group for g in report.groups], ["g1"])

    def test_no_groups(self):
        report = compute_fairness([], {}, CFG)
        self.assertEqual(report.groups, [])
        self.assertIsNone(report.best_approval_rate)
        self.assertFalse(report.disparity_found)

    def test_ratio_rounded(self):
        apps, decisions = _build({"best": (9, 1), "other": (7, 3)})
        report = compute_fairness(apps, decisions, CFG)
        by_group = {g.group: g for g in report.groups}
        self.assertEqual(by_group["other"].ratio_to_best, round(0.7 / 0.9, 4))

    def test_refer_counts_as_not_approved(self):
        apps, decisions = _build({"g1": (5, 0)})
        app = _app("g1-r0", "g1", True)
        apps.append(app)
        decisions[app.application_id] = _decision(app.application_id, "refer")
        report = compute_fairness(apps, decisions, CFG)
        by_group = {g.group: g for g in report.groups}
        self.assertEqual(by_group["g1"].approval_rate, round(5 / 6, 4))


if __name__ == "__main__":
    unittest.main()
