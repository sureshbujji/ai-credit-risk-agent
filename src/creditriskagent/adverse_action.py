"""Adverse-action reason codes.

Every decline or referral carries named reason codes in plain language,
so the applicant (and any reviewer) can see exactly which facts drove the
outcome. Codes are derived from the same named inputs as the score and
the affordability check — never invented after the fact.
"""

from __future__ import annotations

from .config import Config
from .models import (
    AdverseReason,
    Affordability,
    Application,
    RiskAssessment,
)

# code -> plain-language explanation
CODE_TEXT = {
    "INSUFFICIENT_CREDIT_HISTORY": (
        "Credit history is too limited or too weak for this loan"
    ),
    "DELINQUENT_PAST_OBLIGATIONS": (
        "Past obligations were delinquent in the last 24 months"
    ),
    "EXCESSIVE_OBLIGATIONS": (
        "Existing obligations are too high relative to income "
        "(debt-to-income ratio above the limit)"
    ),
    "INSUFFICIENT_INCOME_FOR_AMOUNT": (
        "Income is insufficient for the requested loan amount"
    ),
    "HIGH_REVOLVING_UTILIZATION": (
        "Revolving credit utilization is too high"
    ),
    "TOO_MANY_RECENT_INQUIRIES": (
        "Too many recent credit inquiries in the last 12 months"
    ),
    "PUBLIC_RECORDS_PRESENT": (
        "Public records (such as a bankruptcy or judgment) are present"
    ),
    "INCOME_NOT_VERIFIED": (
        "Income could not be verified from documentation"
    ),
    "ELEVATED_RISK_SCORE": (
        "Overall risk score is above the threshold for this loan"
    ),
    "INSUFFICIENT_DATA": (
        "Required information is missing, so no decision could be made"
    ),
}


def _reason(code: str) -> AdverseReason:
    return AdverseReason(code=code, plain_language=CODE_TEXT[code])


def adverse_reasons(
    app: Application,
    risk: RiskAssessment,
    affordability: Affordability | None,
    outcome: str,
    config: Config,
) -> list[AdverseReason]:
    """Reason codes for a decline, referral or abstention.

    Approvals carry no adverse reasons. An abstention carries only
    INSUFFICIENT_DATA.
    """
    if outcome == "approve":
        return []
    if risk.insufficient_data or affordability is None:
        return [_reason("INSUFFICIENT_DATA")]

    reasons: list[AdverseReason] = []
    if (
        app.credit_score is not None
        and app.credit_score < config.low_credit_threshold
    ):
        reasons.append(_reason("INSUFFICIENT_CREDIT_HISTORY"))
    if app.delinquencies_24m is not None and app.delinquencies_24m >= 1:
        reasons.append(_reason("DELINQUENT_PAST_OBLIGATIONS"))
    if affordability.dti > config.dti_limit:
        reasons.append(_reason("EXCESSIVE_OBLIGATIONS"))
    if (
        affordability.pti > config.pti_limit
        or affordability.loan_to_income > config.loan_income_cap
    ):
        reasons.append(_reason("INSUFFICIENT_INCOME_FOR_AMOUNT"))
    if app.utilization_pct is not None and app.utilization_pct >= 75:
        reasons.append(_reason("HIGH_REVOLVING_UTILIZATION"))
    if app.inquiries_12m is not None and app.inquiries_12m >= 5:
        reasons.append(_reason("TOO_MANY_RECENT_INQUIRIES"))
    if app.public_records is not None and app.public_records >= 1:
        reasons.append(_reason("PUBLIC_RECORDS_PRESENT"))
    if app.income_verification == "stated":
        reasons.append(_reason("INCOME_NOT_VERIFIED"))
    if not reasons:
        # A decline/referral must never go out without a named reason.
        reasons.append(_reason("ELEVATED_RISK_SCORE"))
    return reasons
