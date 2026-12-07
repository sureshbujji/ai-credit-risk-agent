"""Rule-based risk scoring (0-100) from bureau-style signals.

Rules decide; every point is named. When a required signal is missing the
assessment honestly abstains (``insufficient_data``) instead of inventing
a score — a missing signal must never silently count as zero risk.
"""

from __future__ import annotations

from .bureau import missing_signals
from .models import Application, RiskAssessment, RiskFactor


def _band(score: int) -> str:
    if score < 25:
        return "low"
    if score < 50:
        return "moderate"
    if score < 70:
        return "elevated"
    return "high"


def _credit_score_points(score: int) -> int:
    if score >= 750:
        return 0
    if score >= 700:
        return 6
    if score >= 650:
        return 14
    if score >= 600:
        return 24
    if score >= 550:
        return 34
    return 45


def _on_time_points(pct: float) -> int:
    if pct >= 98:
        return 0
    if pct >= 95:
        return 5
    if pct >= 90:
        return 12
    if pct >= 80:
        return 20
    return 30


def _utilization_points(pct: float) -> int:
    if pct < 10:
        return 0
    if pct < 30:
        return 4
    if pct < 50:
        return 10
    if pct < 75:
        return 18
    return 26


def _inquiries_points(count: int) -> int:
    if count == 0:
        return 0
    if count <= 2:
        return 3
    if count <= 4:
        return 8
    return 14


def _delinquency_points(count: int) -> int:
    if count == 0:
        return 0
    if count == 1:
        return 15
    if count == 2:
        return 25
    return 35


def _public_records_points(count: int) -> int:
    return min(24, 12 * count)


def _tenure_points(months: int) -> int:
    if months >= 36:
        return 0
    if months >= 12:
        return 5
    if months >= 6:
        return 10
    return 16


def _verification_points(status: str | None) -> int:
    return {"verified": 0, "stated": 6, "unverified": 12}.get(status or "", 12)


def score_application(app: Application) -> RiskAssessment:
    """Score an application 0-100 with per-factor reasons.

    Returns an abstaining assessment (``score is None``) when a required
    signal is missing.
    """
    missing = missing_signals(app)
    if missing:
        return RiskAssessment(
            score=None,
            factors=[],
            insufficient_data=True,
            missing_signals=missing,
            band="",
        )

    factors: list[RiskFactor] = []
    total = 0

    def add(code: str, detail: str, points: int) -> None:
        nonlocal total
        if points:
            factors.append(RiskFactor(code=code, detail=detail, points=points))
        total += points

    add(
        "credit_score",
        f"credit score {app.credit_score}",
        _credit_score_points(app.credit_score),  # type: ignore[arg-type]
    )
    add(
        "payment_history",
        f"{app.on_time_pct}% of payments on time",
        _on_time_points(app.on_time_pct),  # type: ignore[arg-type]
    )
    add(
        "utilization",
        f"revolving utilization {app.utilization_pct}%",
        _utilization_points(app.utilization_pct),  # type: ignore[arg-type]
    )
    add(
        "inquiries",
        f"{app.inquiries_12m} credit inquiry(ies) in 12 months",
        _inquiries_points(app.inquiries_12m),  # type: ignore[arg-type]
    )
    add(
        "delinquencies",
        f"{app.delinquencies_24m} delinquenc(ies) in 24 months",
        _delinquency_points(app.delinquencies_24m),  # type: ignore[arg-type]
    )
    if app.public_records is not None:
        add(
            "public_records",
            f"{app.public_records} public record(s)",
            _public_records_points(app.public_records),
        )
    add(
        "employment_tenure",
        f"employment tenure {app.employment_tenure_months} months",
        _tenure_points(app.employment_tenure_months),  # type: ignore[arg-type]
    )
    add(
        "income_verification",
        f"income verification {app.income_verification}",
        _verification_points(app.income_verification),
    )

    score = min(100, total)
    return RiskAssessment(
        score=score,
        factors=factors,
        insufficient_data=False,
        missing_signals=[],
        band=_band(score),
    )
