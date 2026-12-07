"""Credit decisions and the approval gate.

The rules only *recommend* an outcome (approve / refer / decline). Every
decision is created ``pending_approval`` and becomes effective only when
a named approver explicitly approves it (the recommended outcome takes
effect) or declines it (the effective outcome becomes "decline").

There is NO auto-approve or auto-deny path: nothing in this module, the
engine or the API sets a decision to ``approved`` without an approver.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .adverse_action import adverse_reasons
from .config import Config
from .models import (
    AdverseReason,
    Affordability,
    Application,
    CreditDecision,
    RiskAssessment,
)


def recommend_outcome(
    app: Application,
    risk: RiskAssessment,
    affordability: Affordability | None,
    config: Config,
) -> str:
    """Rule-based recommendation. Abstentions recommend no outcome."""
    if risk.insufficient_data or affordability is None:
        return "insufficient_data"

    # Decline conditions (checked first).
    if risk.score is not None and risk.score >= config.decline_score_threshold:
        return "decline"
    if affordability.dti > config.dti_decline:
        return "decline"
    if app.delinquencies_24m is not None and app.delinquencies_24m >= 3:
        return "decline"
    if app.public_records is not None and app.public_records >= 2:
        return "decline"
    if (
        app.credit_score is not None
        and app.credit_score < config.decline_credit_threshold
    ):
        return "decline"
    if affordability.pti > config.pti_decline:
        return "decline"

    # Referral conditions.
    if risk.score is not None and risk.score >= config.refer_score_threshold:
        return "refer"
    if affordability.dti > config.dti_limit:
        return "refer"
    if affordability.pti > config.pti_limit:
        return "refer"
    if affordability.loan_to_income > config.loan_income_cap:
        return "refer"
    if (
        app.credit_score is not None
        and app.credit_score < config.low_credit_threshold
    ):
        return "refer"
    if app.income_verification == "stated":
        return "refer"
    if app.utilization_pct is not None and app.utilization_pct >= 75:
        return "refer"
    if app.inquiries_12m is not None and app.inquiries_12m >= 5:
        return "refer"
    if app.public_records is not None and app.public_records >= 1:
        return "refer"

    return "approve"


def stage_decision(
    app: Application,
    risk: RiskAssessment,
    affordability: Affordability | None,
    config: Config,
) -> CreditDecision | None:
    """Stage a decision for an application.

    Returns None for abstentions: no decision is computed (and none is
    staged) when required signals are missing.
    """
    outcome = recommend_outcome(app, risk, affordability, config)
    if outcome == "insufficient_data":
        return None
    reasons: list[AdverseReason] = adverse_reasons(
        app, risk, affordability, outcome, config
    )
    decision = CreditDecision(
        decision_id=f"DEC-{app.application_id}",
        application_id=app.application_id,
        recommended_outcome=outcome,
        status="pending_approval",
        reasons=reasons,
    )
    decision.history.append(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "action": "staged",
            "recommended_outcome": outcome,
            "reason_codes": [r.code for r in reasons],
        }
    )
    return decision


def approve(decision: CreditDecision, approver: str) -> CreditDecision:
    """Make a staged decision effective with its recommended outcome."""
    if not approver or not approver.strip():
        raise ValueError("approve() requires a named approver")
    if decision.status != "pending_approval":
        raise ValueError(
            f"decision {decision.decision_id} is {decision.status}, "
            "not pending_approval"
        )
    decision.status = "approved"
    decision.effective_outcome = decision.recommended_outcome
    decision.approved_by = approver
    decision.history.append(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "action": "approved",
            "approver": approver,
            "effective_outcome": decision.effective_outcome,
        }
    )
    return decision


def decline(
    decision: CreditDecision, approver: str, reason: str = ""
) -> CreditDecision:
    """Decline a staged decision. The effective outcome becomes "decline"."""
    if not approver or not approver.strip():
        raise ValueError("decline() requires a named approver")
    if decision.status != "pending_approval":
        raise ValueError(
            f"decision {decision.decision_id} is {decision.status}, "
            "not pending_approval"
        )
    decision.status = "declined"
    decision.effective_outcome = "decline"
    decision.approved_by = approver
    decision.history.append(
        {
            "at": datetime.now(timezone.utc).isoformat(),
            "action": "declined",
            "approver": approver,
            "reason": reason,
            "effective_outcome": "decline",
        }
    )
    return decision


def decision_to_dict(decision: CreditDecision) -> dict[str, Any]:
    return decision.to_dict()
