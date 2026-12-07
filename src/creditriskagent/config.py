"""Configuration for ai-credit-risk-agent.

Precedence: explicit keyword argument > AI_CREDIT_RISK_AGENT_* env var > default.

The data directory is explicit-only: there is no implicit default path and the
code never writes to the user's home directory. A caller must pass ``data_dir``
or set ``AI_CREDIT_RISK_AGENT_DATA_DIR``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_float(name: str, default: float) -> float:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid float for {name}: {raw!r}") from exc


def _env_int(name: str, default: int) -> int:
    raw = _env(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid int for {name}: {raw!r}") from exc


@dataclass(frozen=True)
class Config:
    """Runtime configuration. All fields have explicit defaults except data_dir."""

    data_dir: str
    high_risk_threshold: int = 70  # risk score at/above which referral fires
    decline_score_threshold: int = 80  # risk score at/above which decline fires
    refer_score_threshold: int = 60  # risk score at/above which referral fires
    dti_limit: float = 0.43  # debt-to-income above which referral fires
    dti_decline: float = 0.50  # debt-to-income above which decline fires
    pti_limit: float = 0.25  # payment-to-income above which referral fires
    pti_decline: float = 0.35  # payment-to-income above which decline fires
    loan_income_cap: float = 3.0  # loan amount as a multiple of annual income
    low_credit_threshold: int = 620  # credit score below which referral fires
    decline_credit_threshold: int = 550  # credit score below which decline fires
    referral_backlog_threshold: int = 10  # open referrals above which an alert fires
    high_risk_share_threshold: float = 0.20  # share of high-risk apps for an alert
    insufficient_share_threshold: float = 0.15  # share abstaining for an alert
    fairness_min_group_n: int = 5  # groups smaller than this are inconclusive
    alert_cooldown_minutes: int = 60
    api_host: str = "127.0.0.1"
    api_port: int = 8082
    llm_provider: str = "fake"  # "fake" | "openai-compatible"
    llm_base_url: str | None = None
    llm_model: str = "fake-credit-risk-summariser"
    llm_api_key: str | None = field(default=None, repr=False)

    @classmethod
    def from_env(cls, data_dir: str | None = None, **overrides) -> "Config":
        """Build a Config from env vars, overridden by explicit kwargs."""
        env_data_dir = _env("AI_CREDIT_RISK_AGENT_DATA_DIR")
        resolved_dir = data_dir if data_dir is not None else env_data_dir
        if not resolved_dir:
            raise ValueError(
                "data_dir is required: pass it explicitly or set "
                "AI_CREDIT_RISK_AGENT_DATA_DIR"
            )
        kwargs: dict = {
            "data_dir": resolved_dir,
            "high_risk_threshold": _env_int(
                "AI_CREDIT_RISK_AGENT_HIGH_RISK_THRESHOLD", 70
            ),
            "decline_score_threshold": _env_int(
                "AI_CREDIT_RISK_AGENT_DECLINE_SCORE_THRESHOLD", 80
            ),
            "refer_score_threshold": _env_int(
                "AI_CREDIT_RISK_AGENT_REFER_SCORE_THRESHOLD", 60
            ),
            "dti_limit": _env_float("AI_CREDIT_RISK_AGENT_DTI_LIMIT", 0.43),
            "dti_decline": _env_float("AI_CREDIT_RISK_AGENT_DTI_DECLINE", 0.50),
            "pti_limit": _env_float("AI_CREDIT_RISK_AGENT_PTI_LIMIT", 0.25),
            "pti_decline": _env_float("AI_CREDIT_RISK_AGENT_PTI_DECLINE", 0.35),
            "loan_income_cap": _env_float(
                "AI_CREDIT_RISK_AGENT_LOAN_INCOME_CAP", 3.0
            ),
            "low_credit_threshold": _env_int(
                "AI_CREDIT_RISK_AGENT_LOW_CREDIT_THRESHOLD", 620
            ),
            "decline_credit_threshold": _env_int(
                "AI_CREDIT_RISK_AGENT_DECLINE_CREDIT_THRESHOLD", 550
            ),
            "referral_backlog_threshold": _env_int(
                "AI_CREDIT_RISK_AGENT_REFERRAL_BACKLOG_THRESHOLD", 10
            ),
            "high_risk_share_threshold": _env_float(
                "AI_CREDIT_RISK_AGENT_HIGH_RISK_SHARE_THRESHOLD", 0.20
            ),
            "insufficient_share_threshold": _env_float(
                "AI_CREDIT_RISK_AGENT_INSUFFICIENT_SHARE_THRESHOLD", 0.15
            ),
            "fairness_min_group_n": _env_int(
                "AI_CREDIT_RISK_AGENT_FAIRNESS_MIN_GROUP_N", 5
            ),
            "alert_cooldown_minutes": _env_int(
                "AI_CREDIT_RISK_AGENT_ALERT_COOLDOWN_MIN", 60
            ),
            "api_host": _env("AI_CREDIT_RISK_AGENT_API_HOST", "127.0.0.1")
            or "127.0.0.1",
            "api_port": _env_int("AI_CREDIT_RISK_AGENT_API_PORT", 8082),
            "llm_provider": _env("AI_CREDIT_RISK_AGENT_LLM_PROVIDER", "fake")
            or "fake",
            "llm_base_url": _env("AI_CREDIT_RISK_AGENT_LLM_BASE_URL"),
            "llm_model": _env(
                "AI_CREDIT_RISK_AGENT_LLM_MODEL", "fake-credit-risk-summariser"
            )
            or "fake-credit-risk-summariser",
            "llm_api_key": _env("AI_CREDIT_RISK_AGENT_LLM_API_KEY"),
        }
        kwargs.update({k: v for k, v in overrides.items() if v is not None})
        return cls(**kwargs)
