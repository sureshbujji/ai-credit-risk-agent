"""Affordability: debt-to-income, payment-to-income and loan-size caps.

The monthly payment is the amortised payment on the requested loan at
the APR implied by the risk band. DTI is (existing monthly debts + new
payment) / monthly income; PTI is new payment / monthly income.
"""

from __future__ import annotations

from .bureau import effective_income
from .models import Affordability, Application, RiskAssessment

# Indicative APR by risk band (fictional demo pricing, not a real offer).
APR_BY_BAND = {
    "low": 0.079,
    "moderate": 0.109,
    "elevated": 0.149,
    "high": 0.199,
}


def monthly_payment(principal: float, annual_rate: float, term_months: int) -> float:
    """Amortised monthly payment, rounded to cents."""
    if term_months <= 0:
        raise ValueError("loan term must be positive")
    monthly_rate = annual_rate / 12
    if monthly_rate == 0:
        return round(principal / term_months, 2)
    factor = (1 + monthly_rate) ** term_months
    payment = principal * monthly_rate * factor / (factor - 1)
    return round(payment, 2)


def apr_for_band(band: str) -> float:
    try:
        return APR_BY_BAND[band]
    except KeyError as exc:
        raise ValueError(f"unknown risk band {band!r}") from exc


def compute_affordability(
    app: Application, risk: RiskAssessment
) -> Affordability:
    """Compute affordability for a scored application.

    Raises ValueError when the application abstained (no risk score) or
    when no usable income exists — affordability must never be invented
    from missing data.
    """
    if risk.insufficient_data or risk.score is None:
        raise ValueError(
            "cannot compute affordability for an abstained application "
            f"({app.application_id})"
        )
    income, source = effective_income(app)
    if income is None or source is None:
        raise ValueError(
            f"no usable income for application {app.application_id}"
        )
    if app.monthly_debts is None:
        raise ValueError(
            f"monthly debts missing for application {app.application_id}"
        )
    apr = apr_for_band(risk.band)
    payment = monthly_payment(app.loan_amount, apr, app.loan_term_months)
    monthly_income = income / 12
    if monthly_income <= 0:
        raise ValueError(
            f"non-positive monthly income for application {app.application_id}"
        )
    dti = round((app.monthly_debts + payment) / monthly_income, 4)
    pti = round(payment / monthly_income, 4)
    loan_to_income = round(app.loan_amount / income, 4)
    return Affordability(
        monthly_income=round(monthly_income, 2),
        monthly_payment=payment,
        apr=apr,
        dti=dti,
        pti=pti,
        loan_to_income=loan_to_income,
        income_source=source,
    )
