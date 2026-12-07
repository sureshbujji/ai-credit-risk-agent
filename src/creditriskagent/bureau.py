"""Bureau-style signal aggregation.

Turns the raw application fields into the named signals the risk model
consumes: a credit-score band, payment history, utilisation, inquiries,
delinquencies, public records, employment tenure and income-verification
status. Also answers which required signals are missing — a missing
required signal is never silently treated as zero risk.
"""

from __future__ import annotations

from .models import Application

# Signals required before any score or decision can be computed.
REQUIRED_SIGNALS = (
    "credit_score",
    "on_time_pct",
    "utilization_pct",
    "inquiries_12m",
    "delinquencies_24m",
    "employment_tenure_months",
    "effective_income",
    "monthly_debts",
)


def credit_score_band(credit_score: int) -> str:
    """FICO-style band for a 300-850 score."""
    if credit_score >= 750:
        return "excellent"
    if credit_score >= 700:
        return "good"
    if credit_score >= 650:
        return "fair"
    if credit_score >= 600:
        return "below_average"
    if credit_score >= 550:
        return "poor"
    return "very_poor"


def effective_income(app: Application) -> tuple[float | None, str | None]:
    """Return (annual income usable for underwriting, source).

    Verified income is used when the verification status is "verified";
    stated income when the status is "stated". An "unverified" (or
    missing) status means no income can be trusted, so ``(None, None)``
    is returned and the application abstains.
    """
    if app.income_verification == "verified":
        if app.annual_income_verified is None:
            return None, None
        return app.annual_income_verified, "verified"
    if app.income_verification == "stated":
        if app.annual_income_stated is None:
            return None, None
        return app.annual_income_stated, "stated"
    return None, None


def aggregate_signals(app: Application) -> dict:
    """Aggregate the bureau-style signals for one application."""
    income, income_source = effective_income(app)
    return {
        "application_id": app.application_id,
        "credit_score": app.credit_score,
        "credit_score_band": (
            credit_score_band(app.credit_score)
            if app.credit_score is not None
            else None
        ),
        "on_time_pct": app.on_time_pct,
        "utilization_pct": app.utilization_pct,
        "inquiries_12m": app.inquiries_12m,
        "delinquencies_24m": app.delinquencies_24m,
        "public_records": app.public_records,
        "employment_tenure_months": app.employment_tenure_months,
        "income_verification": app.income_verification,
        "effective_income": income,
        "income_source": income_source,
        "monthly_debts": app.monthly_debts,
    }


def missing_signals(app: Application) -> list[str]:
    """Required signals that are absent for this application."""
    signals = aggregate_signals(app)
    missing = []
    for name in REQUIRED_SIGNALS:
        if signals.get(name) is None:
            missing.append(name)
    return missing
