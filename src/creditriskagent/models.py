"""Core data models. Every model is JSON-serializable via to_dict()/from_dict().

All demo data is fictional (Fernwood Credit Union). Nothing here is real
lending advice.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

LOAN_PURPOSES = (
    "personal",
    "auto",
    "home_improvement",
    "debt_consolidation",
    "education",
)
INCOME_VERIFICATIONS = ("verified", "stated", "unverified")
# Recommended outcomes from the rules. Nothing is effective until a named
# approver acts on the staged decision.
RECOMMENDED_OUTCOMES = ("approve", "refer", "decline")
DECISION_STATUSES = ("pending_approval", "approved", "declined")
# Effective outcomes once approved: a referral is sent to manual review.
EFFECTIVE_OUTCOMES = ("approve", "refer", "decline")


def _parse_date(value: str) -> date:
    return date.fromisoformat(value)


@dataclass
class Application:
    """One credit application to the (fictional) Fernwood Credit Union."""

    application_id: str
    applicant: str
    loan_amount: float
    loan_purpose: str  # one of LOAN_PURPOSES
    loan_term_months: int
    submitted_date: date
    # Bureau-style signals (None = not provided)
    credit_score: int | None = None  # 300-850
    on_time_pct: float | None = None  # share of payments on time, 0-100
    utilization_pct: float | None = None  # revolving utilization, 0-100
    inquiries_12m: int | None = None
    delinquencies_24m: int | None = None
    public_records: int | None = None
    employment_tenure_months: int | None = None
    # Income (verified preferred; stated usable; unverified unusable)
    annual_income_verified: float | None = None
    annual_income_stated: float | None = None
    income_verification: str | None = None  # verified | stated | unverified
    monthly_debts: float | None = None  # existing monthly debt payments
    # Self-reported group, used only for aggregate fairness monitoring.
    self_reported_group: str | None = None
    status: str = "received"  # received | scored | staged | approved | declined

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["submitted_date"] = self.submitted_date.isoformat()
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Application":
        d = dict(data)
        d["submitted_date"] = _parse_date(d["submitted_date"])
        return cls(**d)


@dataclass
class CreditBook:
    """A book of applications."""

    applications: list[Application] = field(default_factory=list)
    book_id: str = "default"

    def application_by_id(self, application_id: str) -> Application | None:
        for app in self.applications:
            if app.application_id == application_id:
                return app
        return None

    def to_dict(self) -> dict[str, Any]:
        return {
            "book_id": self.book_id,
            "applications": [a.to_dict() for a in self.applications],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CreditBook":
        return cls(
            book_id=data.get("book_id", "default"),
            applications=[Application.from_dict(a) for a in data.get("applications", [])],
        )


@dataclass
class RiskFactor:
    code: str
    detail: str
    points: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RiskFactor":
        return cls(**data)


@dataclass
class RiskAssessment:
    score: int | None  # 0-100; None when abstaining
    factors: list[RiskFactor] = field(default_factory=list)
    insufficient_data: bool = False
    missing_signals: list[str] = field(default_factory=list)
    band: str = ""  # low | moderate | elevated | high | "" when abstaining

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "factors": [f.to_dict() for f in self.factors],
            "insufficient_data": self.insufficient_data,
            "missing_signals": self.missing_signals,
            "band": self.band,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "RiskAssessment":
        return cls(
            score=data.get("score"),
            factors=[RiskFactor.from_dict(f) for f in data.get("factors", [])],
            insufficient_data=data.get("insufficient_data", False),
            missing_signals=data.get("missing_signals", []),
            band=data.get("band", ""),
        )


@dataclass
class Affordability:
    """Affordability check for a scored application.

    ``monthly_payment`` is the amortised payment on the requested loan at
    the APR implied by the risk band. ``dti`` is (existing debts + new
    payment) / monthly income; ``pti`` is new payment / monthly income.
    """

    monthly_income: float
    monthly_payment: float
    apr: float
    dti: float
    pti: float
    loan_to_income: float
    income_source: str  # "verified" | "stated"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Affordability":
        return cls(**data)


@dataclass
class AdverseReason:
    code: str
    plain_language: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AdverseReason":
        return cls(**data)


@dataclass
class CreditDecision:
    """A staged credit decision.

    The rules only *recommend* an outcome. The decision is created
    ``pending_approval`` and becomes effective only when a named approver
    approves it (effective_outcome = recommended_outcome) or declines it
    (effective_outcome = "decline"). There is no auto-approve/auto-deny
    path anywhere in the codebase.
    """

    decision_id: str
    application_id: str
    recommended_outcome: str  # approve | refer | decline
    status: str = "pending_approval"  # pending_approval | approved | declined
    effective_outcome: str | None = None
    approved_by: str | None = None
    reasons: list[AdverseReason] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "application_id": self.application_id,
            "recommended_outcome": self.recommended_outcome,
            "status": self.status,
            "effective_outcome": self.effective_outcome,
            "approved_by": self.approved_by,
            "reasons": [r.to_dict() for r in self.reasons],
            "history": self.history,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CreditDecision":
        return cls(
            decision_id=data["decision_id"],
            application_id=data["application_id"],
            recommended_outcome=data["recommended_outcome"],
            status=data.get("status", "pending_approval"),
            effective_outcome=data.get("effective_outcome"),
            approved_by=data.get("approved_by"),
            reasons=[AdverseReason.from_dict(r) for r in data.get("reasons", [])],
            history=data.get("history", []),
        )


@dataclass
class FairnessGroupReport:
    group: str
    applications: int
    approved: int
    approval_rate: float | None  # None when the group is too small to judge
    ratio_to_best: float | None
    status: str  # compliant | disparity | inconclusive

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FairnessGroupReport":
        return cls(**data)


@dataclass
class FairnessReport:
    groups: list[FairnessGroupReport] = field(default_factory=list)
    best_approval_rate: float | None = None
    disparity_found: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "groups": [g.to_dict() for g in self.groups],
            "best_approval_rate": self.best_approval_rate,
            "disparity_found": self.disparity_found,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "FairnessReport":
        return cls(
            groups=[FairnessGroupReport.from_dict(g) for g in data.get("groups", [])],
            best_approval_rate=data.get("best_approval_rate"),
            disparity_found=data.get("disparity_found", False),
        )


@dataclass
class Alert:
    alert_id: str
    rule: str
    severity: str  # low | medium | high
    message: str
    application_id: str | None = None
    fired_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Alert":
        return cls(**data)


@dataclass
class ApplicationAssessment:
    """Per-application pipeline output, persisted alongside the application."""

    application_id: str
    completeness: float = 0.0
    risk: RiskAssessment | None = None
    affordability: Affordability | None = None
    decision_id: str | None = None
    provider_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "application_id": self.application_id,
            "completeness": self.completeness,
            "risk": self.risk.to_dict() if self.risk else None,
            "affordability": (
                self.affordability.to_dict() if self.affordability else None
            ),
            "decision_id": self.decision_id,
            "provider_note": self.provider_note,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ApplicationAssessment":
        return cls(
            application_id=data["application_id"],
            completeness=data.get("completeness", 0.0),
            risk=RiskAssessment.from_dict(data["risk"]) if data.get("risk") else None,
            affordability=(
                Affordability.from_dict(data["affordability"])
                if data.get("affordability")
                else None
            ),
            decision_id=data.get("decision_id"),
            provider_note=data.get("provider_note", ""),
        )
