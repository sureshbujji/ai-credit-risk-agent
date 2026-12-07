"""Threshold alerts with persisted cooldowns.

Each rule fires at most once per cooldown window for the same key, so a
second identical run fires 0 alerts. Cooldown state is stored in the
engine state file and survives restarts.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from .config import Config
from .models import (
    Alert,
    Application,
    ApplicationAssessment,
    CreditDecision,
    FairnessReport,
)


@dataclass
class AlertRule:
    rule: str
    severity: str  # low | medium | high
    description: str
    threshold: float
    key: str = "book"  # cooldown key scope; "per_application" for per-app rules

    def to_dict(self) -> dict:
        return {
            "rule": self.rule,
            "severity": self.severity,
            "description": self.description,
            "threshold": self.threshold,
            "key": self.key,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "AlertRule":
        return cls(
            rule=data["rule"],
            severity=data["severity"],
            description=data["description"],
            threshold=data["threshold"],
            key=data.get("key", "book"),
        )


def default_rules(config: Config) -> list[AlertRule]:
    return [
        AlertRule(
            rule="high_risk_concentration",
            severity="high",
            description="share of scored applications at/above the high-risk "
            "threshold",
            threshold=config.high_risk_share_threshold,
        ),
        AlertRule(
            rule="fairness_disparity",
            severity="high",
            description="a self-reported group fails the 4/5ths rule",
            threshold=0.8,
        ),
        AlertRule(
            rule="referral_backlog",
            severity="medium",
            description="open referrals awaiting a human decision",
            threshold=config.referral_backlog_threshold,
        ),
        AlertRule(
            rule="insufficient_data_share",
            severity="medium",
            description="share of applications abstaining for missing signals",
            threshold=config.insufficient_share_threshold,
        ),
        AlertRule(
            rule="per_application_high_risk",
            severity="medium",
            description="a single application scored at/above the high-risk "
            "threshold",
            threshold=config.high_risk_threshold,
            key="per_application",
        ),
    ]


class AlertEngine:
    def __init__(
        self,
        cooldown_minutes: int = 60,
        cooldowns: dict[str, str] | None = None,
    ) -> None:
        self.cooldown = timedelta(minutes=cooldown_minutes)
        # key -> ISO timestamp of the last firing
        self.cooldowns: dict[str, str] = dict(cooldowns or {})

    @staticmethod
    def cooldowns_from_dict(data: dict) -> dict[str, str]:
        return dict(data or {})

    def cooldowns_to_dict(self) -> dict[str, str]:
        return dict(self.cooldowns)

    def _should_fire(self, key: str, now: datetime) -> bool:
        last = self.cooldowns.get(key)
        if last is None:
            return True
        try:
            last_dt = datetime.fromisoformat(last)
        except ValueError:
            return True
        return now - last_dt >= self.cooldown

    def _fire(
        self, rule: AlertRule, key: str, message: str, now: datetime,
        application_id: str | None = None,
    ) -> Alert | None:
        if not self._should_fire(key, now):
            return None
        self.cooldowns[key] = now.isoformat()
        return Alert(
            alert_id=f"AL-{key}-{len(self.cooldowns)}",
            rule=rule.rule,
            severity=rule.severity,
            message=message,
            application_id=application_id,
            fired_at=now.isoformat(),
        )

    def evaluate(
        self,
        rules: list[AlertRule],
        *,
        applications: list[Application],
        assessments: dict[str, ApplicationAssessment],
        decisions: dict[str, CreditDecision],
        fairness: FairnessReport,
        high_risk_threshold: int = 70,
    ) -> list[Alert]:
        now = datetime.now(timezone.utc)
        fired: list[Alert] = []
        scored = [
            a for a in assessments.values()
            if a.risk is not None and not a.risk.insufficient_data
        ]
        abstained = len(applications) - len(scored)
        for rule in rules:
            if rule.rule == "high_risk_concentration":
                if not scored:
                    continue
                high = sum(
                    1 for a in scored
                    if a.risk is not None and a.risk.score is not None
                    and a.risk.score >= high_risk_threshold
                )
                share = high / len(scored)
                if share >= rule.threshold:
                    alert = self._fire(
                        rule, "high_risk_concentration",
                        f"High-risk concentration {share:.0%} "
                        f"({high}/{len(scored)} scored applications at/above "
                        f"{high_risk_threshold})",
                        now,
                    )
                    if alert:
                        fired.append(alert)
            elif rule.rule == "fairness_disparity":
                if fairness.disparity_found:
                    bad = [g.group for g in fairness.groups if g.status == "disparity"]
                    alert = self._fire(
                        rule, "fairness_disparity",
                        "Fairness disparity: group(s) "
                        + ", ".join(sorted(bad))
                        + " below 80% of the highest approval rate",
                        now,
                    )
                    if alert:
                        fired.append(alert)
            elif rule.rule == "referral_backlog":
                backlog = sum(
                    1 for d in decisions.values()
                    if d.recommended_outcome == "refer"
                    and d.status == "pending_approval"
                )
                if backlog >= rule.threshold:
                    alert = self._fire(
                        rule, "referral_backlog",
                        f"Referral backlog of {backlog} decisions awaiting a "
                        "named approver",
                        now,
                    )
                    if alert:
                        fired.append(alert)
            elif rule.rule == "insufficient_data_share":
                if not applications:
                    continue
                share = abstained / len(applications)
                if share >= rule.threshold:
                    alert = self._fire(
                        rule, "insufficient_data_share",
                        f"Insufficient-data share {share:.0%} "
                        f"({abstained}/{len(applications)} abstained)",
                        now,
                    )
                    if alert:
                        fired.append(alert)
            elif rule.rule == "per_application_high_risk":
                for app_id, assessment in sorted(assessments.items()):
                    risk = assessment.risk
                    if (
                        risk is not None and risk.score is not None
                        and risk.score >= rule.threshold
                    ):
                        alert = self._fire(
                            rule, f"per_application_high_risk:{app_id}",
                            f"Application {app_id} scored high risk "
                            f"({risk.score})",
                            now,
                            application_id=app_id,
                        )
                        if alert:
                            fired.append(alert)
        return fired
