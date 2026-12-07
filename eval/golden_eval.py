"""Golden eval: deterministic checks with hand-computed expectations.

Run from the project root:
    PYTHONPATH=src python3 eval/golden_eval.py
"""

from __future__ import annotations

import sys
import tempfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from creditriskagent.adverse_action import adverse_reasons  # noqa: E402
from creditriskagent.affordability import compute_affordability, monthly_payment  # noqa: E402
from creditriskagent.bureau import credit_score_band, effective_income  # noqa: E402
from creditriskagent.config import Config  # noqa: E402
from creditriskagent.decisions import approve, decline, stage_decision  # noqa: E402
from creditriskagent.demo import run_demo  # noqa: E402
from creditriskagent.engine import Engine  # noqa: E402
from creditriskagent.fairness import compute_fairness  # noqa: E402
from creditriskagent.intake import (  # noqa: E402
    IntakeError,
    completeness_score,
    load_jsonl,
)
from creditriskagent.models import Application  # noqa: E402
from creditriskagent.risk import score_application  # noqa: E402

CHECKS: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    CHECKS.append((name, ok, detail))
    print(f"{'PASS' if ok else 'FAIL'}: {name}" + (f" — {detail}" if detail else ""))


def _app(**over) -> Application:
    base = {
        "application_id": "T1",
        "applicant": "Test Person",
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
        "self_reported_group": "white",
    }
    base.update(over)
    return Application(**base)


def main() -> int:
    cfg = Config(data_dir="/tmp/credit-risk-eval")

    # 1. Score math: 720->6, 97%->5, 25%->4, 1 inquiry->3, rest 0 = 18 (low).
    app = _app()
    risk = score_application(app)
    check("score math 6+5+4+3 = 18 (low)",
          risk.score == 18 and risk.band == "low", f"got {risk.score} {risk.band}")

    # 2. Score cap: 45+20+26+14+25+0+16+0 = 146 -> capped at 100 (high).
    app = _app(credit_score=540, on_time_pct=82, utilization_pct=82,
               inquiries_12m=6, delinquencies_24m=2,
               employment_tenure_months=8)
    risk = score_application(app)
    check("score capped at 100 (high)",
          risk.score == 100 and risk.band == "high", f"got {risk.score}")

    # 3. Affordability: $12,000 @ 7.9% / 36mo = $375.48/mo; income $96k.
    app = _app()
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    check("affordability math",
          aff.monthly_payment == 375.48 and aff.dti == 0.1594
          and aff.pti == 0.0469 and aff.loan_to_income == 0.125,
          f"got payment={aff.monthly_payment} dti={aff.dti} pti={aff.pti} "
          f"lti={aff.loan_to_income}")

    # 4. DTI referral edge: $20,000 @ 10.9% / 60mo = $433.85/mo;
    #    (1750 + 433.85) / 5000 = 0.4368 -> refer (above 0.43, below 0.50).
    app = _app(loan_amount=20000, loan_term_months=60, credit_score=680,
               on_time_pct=94, utilization_pct=35, inquiries_12m=2,
               employment_tenure_months=24, annual_income_verified=60000,
               monthly_debts=1750)
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    decision = stage_decision(app, risk, aff, cfg)
    check("DTI 0.4368 refers",
          aff.dti == 0.4368 and decision is not None
          and decision.recommended_outcome == "refer",
          f"got dti={aff.dti} outcome={decision.recommended_outcome if decision else None}")

    # 5. DTI decline edge: $35,000 @ 10.9% / 60mo = $759.24/mo;
    #    (2100 + 759.24) / 4000 = 0.7148 -> decline.
    app = _app(loan_amount=35000, loan_term_months=60, credit_score=660,
               on_time_pct=93, utilization_pct=40, inquiries_12m=2,
               employment_tenure_months=30, annual_income_verified=48000,
               monthly_debts=2100)
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    decision = stage_decision(app, risk, aff, cfg)
    check("DTI 0.7148 declines",
          aff.dti == 0.7148 and decision is not None
          and decision.recommended_outcome == "decline",
          f"got dti={aff.dti}")

    # 6. PTI referral edge: score 59 (elevated band, APR 14.9%):
    #    $22,000 @ 14.9% / 36mo = $761.56/mo; 761.56 / 3000 = 0.2539
    #    -> refer (above 0.25, below 0.35; DTI 0.4205 stays under 0.43).
    app = _app(loan_amount=22000, loan_term_months=36, credit_score=640,
               on_time_pct=92, utilization_pct=45, inquiries_12m=3,
               employment_tenure_months=20, annual_income_verified=36000,
               monthly_debts=500)
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    decision = stage_decision(app, risk, aff, cfg)
    check("PTI 0.2539 refers",
          aff.monthly_payment == 761.56 and aff.pti == 0.2539
          and decision is not None
          and decision.recommended_outcome == "refer",
          f"got payment={aff.monthly_payment} pti={aff.pti}")

    # 7. Abstention: missing credit score -> no score, no decision.
    app = _app(credit_score=None)
    risk = score_application(app)
    decision = stage_decision(app, risk, None, cfg)
    check("missing credit score abstains",
          risk.insufficient_data and risk.score is None
          and risk.missing_signals == ["credit_score"] and decision is None,
          f"got missing={risk.missing_signals}")

    # 8. Unverified income is unusable -> abstain.
    app = _app(income_verification="unverified")
    income, source = effective_income(app)
    risk = score_application(app)
    check("unverified income abstains",
          income is None and source is None and risk.insufficient_data
          and "effective_income" in risk.missing_signals,
          f"got missing={risk.missing_signals}")

    # 9. Affordability on an abstained application raises, never invents.
    app = _app(credit_score=None)
    risk = score_application(app)
    try:
        compute_affordability(app, risk)
        check("affordability on abstained raises", False, "no error raised")
    except ValueError:
        check("affordability on abstained raises", True)

    # 10. Adverse-action codes for a decline name every driving fact.
    app = _app(credit_score=540, on_time_pct=82, utilization_pct=82,
               inquiries_12m=6, delinquencies_24m=2,
               employment_tenure_months=8, annual_income_verified=58000,
               monthly_debts=1700)
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    decision = stage_decision(app, risk, aff, cfg)
    codes = {r.code for r in decision.reasons} if decision else set()
    expected = {
        "INSUFFICIENT_CREDIT_HISTORY",
        "DELINQUENT_PAST_OBLIGATIONS",
        "EXCESSIVE_OBLIGATIONS",
        "HIGH_REVOLVING_UTILIZATION",
        "TOO_MANY_RECENT_INQUIRIES",
    }
    check("decline carries named adverse codes",
          decision is not None and decision.recommended_outcome == "decline"
          and expected <= codes,
          f"got {sorted(codes)}")

    # 11. Approval gate: staged pending_approval; empty approver refused;
    #     named approver makes it effective; second action refused.
    app = _app()
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    decision = stage_decision(app, risk, aff, cfg)
    gate_ok = decision is not None and decision.status == "pending_approval"
    try:
        approve(decision, "")
        gate_ok = False
    except ValueError:
        pass
    approve(decision, "Dana Approver")
    gate_ok = gate_ok and decision.status == "approved" \
        and decision.effective_outcome == "approve" \
        and decision.approved_by == "Dana Approver"
    try:
        approve(decision, "Someone Else")
        gate_ok = False
    except ValueError:
        pass
    check("approval gate holds then approves with a named approver", gate_ok)

    # 12. Decline path: a staged referral can be declined by a named approver.
    app = _app(loan_amount=20000, loan_term_months=60, credit_score=680,
               on_time_pct=94, utilization_pct=35, inquiries_12m=2,
               employment_tenure_months=24, annual_income_verified=60000,
               monthly_debts=1750)
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    decision = stage_decision(app, risk, aff, cfg)
    decline(decision, "Dana Approver", "manual review")
    check("decline path records effective decline",
          decision.status == "declined"
          and decision.effective_outcome == "decline",
          f"got {decision.status} {decision.effective_outcome}")

    # 13. Intake names the bad line and field; duplicates rejected.
    with tempfile.TemporaryDirectory() as tmp:
        bad = Path(tmp) / "bad.jsonl"
        bad.write_text(
            '{"application_id": "A1", "applicant": "X", "loan_amount": 1000,'
            ' "loan_purpose": "personal", "loan_term_months": 12,'
            ' "submitted_date": "2026-11-01"}\n'
            '{"application_id": "A2", "applicant": "Y", "loan_amount": -5,'
            ' "loan_purpose": "personal", "loan_term_months": 12,'
            ' "submitted_date": "2026-11-01"}\n',
            encoding="utf-8",
        )
        try:
            load_jsonl(bad)
            check("intake names bad line and field", False, "no error raised")
        except IntakeError as exc:
            check("intake names bad line and field",
                  "line 2" in str(exc) and "loan_amount" in str(exc), str(exc))
        dup = Path(tmp) / "dup.jsonl"
        dup.write_text(
            '{"application_id": "A1", "applicant": "X", "loan_amount": 1000,'
            ' "loan_purpose": "personal", "loan_term_months": 12,'
            ' "submitted_date": "2026-11-01"}\n'
            '{"application_id": "A1", "applicant": "Z", "loan_amount": 2000,'
            ' "loan_purpose": "personal", "loan_term_months": 12,'
            ' "submitted_date": "2026-11-01"}\n',
            encoding="utf-8",
        )
        try:
            load_jsonl(dup)
            check("duplicate application ids rejected", False, "no error raised")
        except IntakeError as exc:
            check("duplicate application ids rejected",
                  "duplicate" in str(exc) and "A1" in str(exc), str(exc))

    # 14. Completeness: a full application scores 1.0.
    check("completeness 1.0 for a full application",
          completeness_score(_app()) == 1.0)

    # 15. Fairness 4/5ths math: group X 8/10 approve (0.8), group Y 5/10
    #     approve (0.5) -> ratio 0.625 < 0.8 -> disparity; group Z n=3
    #     -> inconclusive.
    def _mk(app_id, group, approve_it):
        over = {"application_id": app_id, "self_reported_group": group}
        if not approve_it:
            over.update(credit_score=540, on_time_pct=82, utilization_pct=82,
                        inquiries_12m=6, delinquencies_24m=2,
                        employment_tenure_months=8)
        return _app(**over)

    apps = []
    decisions = {}
    for i in range(10):
        apps.append(_mk(f"X{i}", "group_x", i < 8))
    for i in range(10):
        apps.append(_mk(f"Y{i}", "group_y", i < 5))
    for i in range(3):
        apps.append(_mk(f"Z{i}", "group_z", i < 2))
    for app in apps:
        risk = score_application(app)
        aff = compute_affordability(app, risk)
        d = stage_decision(app, risk, aff, cfg)
        if d is not None:
            decisions[app.application_id] = d
    fairness = compute_fairness(apps, decisions, cfg)
    by_group = {g.group: g for g in fairness.groups}
    check("fairness 4/5ths math",
          by_group["group_x"].approval_rate == 0.8
          and by_group["group_y"].approval_rate == 0.5
          and by_group["group_y"].ratio_to_best == 0.625
          and by_group["group_y"].status == "disparity"
          and by_group["group_z"].status == "inconclusive"
          and fairness.disparity_found,
          f"got {[(g.group, g.approval_rate, g.status) for g in fairness.groups]}")

    # 16. Bureau bands: 750 excellent, 749 good, 549 very poor.
    check("credit score bands",
          credit_score_band(750) == "excellent"
          and credit_score_band(749) == "good"
          and credit_score_band(549) == "very_poor")

    # 17. Loan-to-income: $40,000 on $12,000 income = 3.3333 (above the
    #     3.0x cap; the decision is a decline here because the payment
    #     alone exceeds the PTI decline threshold).
    app = _app(loan_amount=40000, annual_income_verified=12000,
               monthly_debts=100)
    risk = score_application(app)
    aff = compute_affordability(app, risk)
    decision = stage_decision(app, risk, aff, cfg)
    check("loan-to-income 3.3333 above cap",
          aff.loan_to_income == 3.3333
          and decision is not None
          and decision.recommended_outcome == "decline",
          f"got lti={aff.loan_to_income} pti={aff.pti}")

    # 18. Demo aggregates + alert cooldown: first run fires 9 alerts
    #     (1 concentration + 1 fairness + 7 per-application high risk),
    #     second identical run fires 0.
    with tempfile.TemporaryDirectory() as tmp:
        engine = Engine(Config(data_dir=tmp))
        report = run_demo(engine, tmp)
        stats = report["stats"]
        first = stats["alerts_fired"]
        report2 = engine.run_pipeline()
        second = report2["stats"]["alerts_fired"]
        check("demo aggregates",
              stats["applications"] == 36
              and stats["decisions"] == {"approve": 18, "refer": 6, "decline": 8}
              and stats["abstained"] == 4 and stats["high_risk"] == 7
              and stats["decisions_staged"] == 32 and first == 9,
              f"got {stats}")
        check("cooldown suppresses re-fire",
              second == 0, f"second run fired {second}")

    failed = [c for c in CHECKS if not c[1]]
    print(f"\n{len(CHECKS) - len(failed)}/{len(CHECKS)} golden checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
