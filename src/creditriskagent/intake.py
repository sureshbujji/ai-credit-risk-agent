"""Strict intake: applications arrive as JSONL or JSON.

A file is rejected wholesale on any invalid record, and the error names
the bad line and field. Duplicate application ids are rejected. No record
is ever partially ingested.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from .models import (
    INCOME_VERIFICATIONS,
    LOAN_PURPOSES,
    Application,
)

# Signals that count towards completeness (all bureau + income signals).
COMPLETENESS_SIGNALS = (
    "credit_score",
    "on_time_pct",
    "utilization_pct",
    "inquiries_12m",
    "delinquencies_24m",
    "public_records",
    "employment_tenure_months",
    "annual_income_verified",
    "monthly_debts",
    "self_reported_group",
)


class IntakeError(ValueError):
    """Raised when a file fails strict intake. Names the bad line/field."""


def _require_number(
    row: dict[str, Any], field_name: str, line_no: int, *, minimum=None,
    maximum=None, integer: bool = False,
) -> float | int:
    value = row.get(field_name)
    if value is None:
        raise IntakeError(f"line {line_no}: missing required field {field_name!r}")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise IntakeError(
            f"line {line_no}: field {field_name!r} must be a number, got {value!r}"
        )
    if integer and not isinstance(value, int):
        raise IntakeError(
            f"line {line_no}: field {field_name!r} must be an integer, got {value!r}"
        )
    if minimum is not None and value < minimum:
        raise IntakeError(
            f"line {line_no}: field {field_name!r} must be >= {minimum}, got {value!r}"
        )
    if maximum is not None and value > maximum:
        raise IntakeError(
            f"line {line_no}: field {field_name!r} must be <= {maximum}, got {value!r}"
        )
    return value


def _optional_number(
    row: dict[str, Any], field_name: str, line_no: int, *, minimum=None,
    maximum=None, integer: bool = False,
) -> float | int | None:
    if row.get(field_name) is None:
        return None
    return _require_number(
        row, field_name, line_no, minimum=minimum, maximum=maximum,
        integer=integer,
    )


def validate_row(row: dict[str, Any], line_no: int) -> Application:
    """Validate one raw row and return an Application, or raise IntakeError."""
    if not isinstance(row, dict):
        raise IntakeError(f"line {line_no}: record must be a JSON object")

    application_id = row.get("application_id")
    if not isinstance(application_id, str) or not application_id.strip():
        raise IntakeError(
            f"line {line_no}: missing or invalid field 'application_id'"
        )
    applicant = row.get("applicant")
    if not isinstance(applicant, str) or not applicant.strip():
        raise IntakeError(
            f"line {line_no}: missing or invalid field 'applicant'"
        )

    loan_amount = _require_number(row, "loan_amount", line_no, minimum=0)
    if loan_amount <= 0:
        raise IntakeError(
            f"line {line_no}: field 'loan_amount' must be > 0, got {loan_amount!r}"
        )
    loan_purpose = row.get("loan_purpose")
    if loan_purpose not in LOAN_PURPOSES:
        raise IntakeError(
            f"line {line_no}: field 'loan_purpose' must be one of "
            f"{list(LOAN_PURPOSES)}, got {loan_purpose!r}"
        )
    loan_term_months = _require_number(
        row, "loan_term_months", line_no, minimum=1, integer=True
    )
    raw_date = row.get("submitted_date")
    if not isinstance(raw_date, str):
        raise IntakeError(
            f"line {line_no}: missing or invalid field 'submitted_date'"
        )
    try:
        submitted_date = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise IntakeError(
            f"line {line_no}: field 'submitted_date' is not an ISO date: "
            f"{raw_date!r}"
        ) from exc

    income_verification = row.get("income_verification")
    if income_verification is not None and income_verification not in INCOME_VERIFICATIONS:
        raise IntakeError(
            f"line {line_no}: field 'income_verification' must be one of "
            f"{list(INCOME_VERIFICATIONS)}, got {income_verification!r}"
        )
    self_reported_group = row.get("self_reported_group")
    if self_reported_group is not None and (
        not isinstance(self_reported_group, str) or not self_reported_group.strip()
    ):
        raise IntakeError(
            f"line {line_no}: field 'self_reported_group' must be a non-empty "
            f"string, got {self_reported_group!r}"
        )

    return Application(
        application_id=application_id,
        applicant=applicant,
        loan_amount=loan_amount,
        loan_purpose=loan_purpose,
        loan_term_months=loan_term_months,
        submitted_date=submitted_date,
        credit_score=_optional_number(
            row, "credit_score", line_no, minimum=300, maximum=850, integer=True
        ),
        on_time_pct=_optional_number(
            row, "on_time_pct", line_no, minimum=0, maximum=100
        ),
        utilization_pct=_optional_number(
            row, "utilization_pct", line_no, minimum=0, maximum=100
        ),
        inquiries_12m=_optional_number(
            row, "inquiries_12m", line_no, minimum=0, integer=True
        ),
        delinquencies_24m=_optional_number(
            row, "delinquencies_24m", line_no, minimum=0, integer=True
        ),
        public_records=_optional_number(
            row, "public_records", line_no, minimum=0, integer=True
        ),
        employment_tenure_months=_optional_number(
            row, "employment_tenure_months", line_no, minimum=0, integer=True
        ),
        annual_income_verified=_optional_number(
            row, "annual_income_verified", line_no, minimum=0
        ),
        annual_income_stated=_optional_number(
            row, "annual_income_stated", line_no, minimum=0
        ),
        income_verification=income_verification,
        monthly_debts=_optional_number(row, "monthly_debts", line_no, minimum=0),
        self_reported_group=self_reported_group,
    )


def _check_duplicates(applications: list[Application], source: str) -> None:
    seen: set[str] = set()
    for app in applications:
        if app.application_id in seen:
            raise IntakeError(
                f"duplicate application_id {app.application_id!r} in {source}"
            )
        seen.add(app.application_id)


def load_jsonl(path: str | Path) -> list[Application]:
    """Load and strictly validate a JSONL file (one object per line)."""
    path = Path(path)
    applications: list[Application] = []
    lines = path.read_text(encoding="utf-8").splitlines()
    for line_no, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise IntakeError(f"line {line_no}: invalid JSON: {exc}") from exc
        applications.append(validate_row(row, line_no))
    _check_duplicates(applications, str(path))
    return applications


def load_json(path: str | Path) -> list[Application]:
    """Load and strictly validate a JSON file (a list, or {"applications": [...]}).

    Line numbers in errors count records in document order (1-based).
    """
    path = Path(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "applications" in data:
        rows = data["applications"]
    else:
        rows = data
    if not isinstance(rows, list):
        raise IntakeError(f"{path}: top level must be a JSON list or an object "
                          "with an 'applications' list")
    applications = [validate_row(row, line_no) for line_no, row in enumerate(rows, start=1)]
    _check_duplicates(applications, str(path))
    return applications


def completeness_score(app: Application) -> float:
    """Share of relevant signals present, 0.0-1.0."""
    present = sum(
        1 for name in COMPLETENESS_SIGNALS if getattr(app, name) is not None
    )
    return round(present / len(COMPLETENESS_SIGNALS), 3)
