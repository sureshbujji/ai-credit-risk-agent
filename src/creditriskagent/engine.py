"""Engine: orchestrates intake -> bureau -> risk -> affordability ->
decision staging -> fairness -> alerts, and persists state + audit trail.

Pipeline order matters: risk is scored for the whole book first (alerts
and fairness need book-level aggregates), then affordability, then
decisions, then fairness, then alerts.

Nothing is ever auto-approved or auto-denied: every decision is staged
``pending_approval`` and only a named approver (via ``approve_decision``
/ ``decline_decision``) makes it effective.
"""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from .affordability import compute_affordability
from .alerts import AlertEngine, AlertRule, default_rules
from .config import Config
from .decisions import approve, decline, stage_decision
from .fairness import compute_fairness
from .intake import completeness_score, load_json, load_jsonl
from .models import (
    ApplicationAssessment,
    CreditBook,
    CreditDecision,
    FairnessReport,
)
from .providers import get_provider
from .risk import score_application
from .store import AuditLog, JsonStore


def _state_paths(data_dir: str | Path) -> dict[str, Path]:
    base = Path(data_dir)
    return {
        "book": base / "book.json",
        "state": base / "state.json",
        "audit": base / "audit.jsonl",
    }


class Engine:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.paths = _state_paths(config.data_dir)
        self.state_store = JsonStore(self.paths["state"])
        self.audit = AuditLog(self.paths["audit"])

    # -- ingestion ---------------------------------------------------------
    def ingest_file(self, path: str | Path) -> CreditBook:
        """Ingest an applications file (JSONL, or a JSON list/book)."""
        path = Path(path)
        book = self.load_book()
        if path.suffix.lower() == ".jsonl":
            applications = load_jsonl(path)
        else:
            applications = load_json(path)
        # Duplicate ids against the existing book are rejected too.
        existing = {a.application_id for a in book.applications}
        for app in applications:
            if app.application_id in existing:
                raise ValueError(
                    f"duplicate application_id {app.application_id!r} "
                    "already in the book"
                )
        book.applications.extend(applications)
        JsonStore(self.paths["book"]).save(book.to_dict())
        self.audit.append(
            {"action": "ingest", "source": str(path),
             "applications": len(applications)}
        )
        return book

    def load_book(self) -> CreditBook:
        data = JsonStore(self.paths["book"]).load()
        if data is None:
            return CreditBook()
        return CreditBook.from_dict(data)

    def save_book(self, book: CreditBook) -> None:
        JsonStore(self.paths["book"]).save(book.to_dict())

    # -- pipeline ----------------------------------------------------------
    def run_pipeline(self, book: CreditBook | None = None) -> dict:
        book = book or self.load_book()
        if not book.applications:
            raise ValueError(
                f"No applications found in {self.config.data_dir}; "
                "run 'ingest' first."
            )
        state = self.state_store.load(default={}) or {}
        stored_decisions: dict[str, dict] = {
            d["application_id"]: d for d in state.get("decisions", [])
        }

        provider = get_provider(
            self.config.llm_provider,
            base_url=self.config.llm_base_url,
            api_key=self.config.llm_api_key,
            model=self.config.llm_model,
        )

        assessments: dict[str, ApplicationAssessment] = {}
        decisions: dict[str, CreditDecision] = {}
        for app in book.applications:
            assessment = ApplicationAssessment(application_id=app.application_id)
            assessment.completeness = completeness_score(app)
            assessment.risk = score_application(app)
            assessment.provider_note = provider.suggest_risk(
                app.to_dict(), assessment.risk.to_dict()
            )
            affordability = None
            if not assessment.risk.insufficient_data:
                affordability = compute_affordability(app, assessment.risk)
                assessment.affordability = affordability
            if app.application_id in stored_decisions:
                decision = CreditDecision.from_dict(
                    stored_decisions[app.application_id]
                )
            else:
                decision = stage_decision(
                    app, assessment.risk, affordability, self.config
                )
                if decision is not None:
                    stored_decisions[app.application_id] = decision.to_dict()
            if decision is not None:
                decisions[app.application_id] = decision
                assessment.decision_id = decision.decision_id
            app.status = (
                "staged" if decision is not None else "scored"
            )
            assessments[app.application_id] = assessment

        fairness = compute_fairness(book.applications, decisions, self.config)

        # Alerts with persisted cooldowns.
        alert_engine = AlertEngine(
            cooldown_minutes=self.config.alert_cooldown_minutes,
            cooldowns=AlertEngine.cooldowns_from_dict(
                state.get("alert_cooldowns", {})
            ),
        )
        rules = [AlertRule.from_dict(r) for r in state.get("alert_rules", [])] or default_rules(
            self.config
        )
        alerts = alert_engine.evaluate(
            rules,
            applications=book.applications,
            assessments=assessments,
            decisions=decisions,
            fairness=fairness,
            high_risk_threshold=self.config.high_risk_threshold,
        )

        recommended = Counter(
            d.recommended_outcome for d in decisions.values()
        )
        staged = [d for d in decisions.values() if d.status == "pending_approval"]
        approved = [d for d in decisions.values() if d.status == "approved"]
        declined = [d for d in decisions.values() if d.status == "declined"]
        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "book_id": book.book_id,
            "stats": {
                "applications": len(book.applications),
                "decisions": dict(recommended),
                "abstained": sum(
                    1 for a in assessments.values()
                    if a.risk and a.risk.insufficient_data
                ),
                "high_risk": sum(
                    1 for a in assessments.values()
                    if a.risk and a.risk.score is not None
                    and a.risk.score >= self.config.high_risk_threshold
                ),
                "decisions_staged": len(staged),
                "decisions_approved": len(approved),
                "decisions_declined": len(declined),
                "alerts_fired": len(alerts),
                "fairness_disparity": fairness.disparity_found,
            },
            "assessments": [a.to_dict() for a in assessments.values()],
            "decisions": [d.to_dict() for d in decisions.values()],
            "fairness": fairness.to_dict(),
            "alerts": [a.to_dict() for a in alerts],
        }
        report["summary"] = provider.summarize(report)

        state["assessments"] = {
            a.application_id: a.to_dict() for a in assessments.values()
        }
        state["decisions"] = [d.to_dict() for d in decisions.values()]
        state["fairness"] = fairness.to_dict()
        state["alert_rules"] = [r.to_dict() for r in rules]
        state["alert_cooldowns"] = alert_engine.cooldowns_to_dict()
        state["last_report"] = report
        self.state_store.save(state)
        self.save_book(book)
        self.audit.append(
            {
                "action": "pipeline",
                "applications": len(book.applications),
                "decisions_staged": len(staged),
                "alerts_fired": len(alerts),
            }
        )
        return report

    # -- lookups -----------------------------------------------------------
    def get_assessment(self, application_id: str) -> ApplicationAssessment:
        state = self.state_store.load(default={}) or {}
        raw = (state.get("assessments") or {}).get(application_id)
        if raw is None:
            raise KeyError(
                f"No assessment for application {application_id!r}; run score first"
            )
        return ApplicationAssessment.from_dict(raw)

    def list_decisions(self) -> list[CreditDecision]:
        state = self.state_store.load(default={}) or {}
        return [CreditDecision.from_dict(d) for d in state.get("decisions", [])]

    def get_decision(self, decision_id: str) -> CreditDecision:
        for decision in self.list_decisions():
            if decision.decision_id == decision_id:
                return decision
        raise KeyError(f"No decision with id {decision_id!r}")

    def get_fairness(self) -> FairnessReport:
        state = self.state_store.load(default={}) or {}
        raw = state.get("fairness")
        if raw is None:
            raise KeyError("No fairness report yet; run score first")
        return FairnessReport.from_dict(raw)

    # -- approval gate -----------------------------------------------------
    def approve_decision(self, decision_id: str, approver: str) -> CreditDecision:
        state = self.state_store.load(default={}) or {}
        decisions = state.get("decisions", [])
        for raw in decisions:
            if raw["decision_id"] == decision_id:
                decision = CreditDecision.from_dict(raw)
                approve(decision, approver)
                raw.update(decision.to_dict())
                self.state_store.save(state)
                self.audit.append(
                    {
                        "action": "approve",
                        "decision_id": decision_id,
                        "approver": approver,
                        "effective_outcome": decision.effective_outcome,
                    }
                )
                book = self.load_book()
                app = book.application_by_id(decision.application_id)
                if app is not None:
                    app.status = "approved"
                    self.save_book(book)
                return decision
        raise KeyError(f"No decision with id {decision_id!r}")

    def decline_decision(
        self, decision_id: str, approver: str, reason: str = ""
    ) -> CreditDecision:
        state = self.state_store.load(default={}) or {}
        decisions = state.get("decisions", [])
        for raw in decisions:
            if raw["decision_id"] == decision_id:
                decision = CreditDecision.from_dict(raw)
                decline(decision, approver, reason)
                raw.update(decision.to_dict())
                self.state_store.save(state)
                self.audit.append(
                    {
                        "action": "decline",
                        "decision_id": decision_id,
                        "approver": approver,
                        "reason": reason,
                    }
                )
                book = self.load_book()
                app = book.application_by_id(decision.application_id)
                if app is not None:
                    app.status = "declined"
                    self.save_book(book)
                return decision
        raise KeyError(f"No decision with id {decision_id!r}")

    def list_alerts(self) -> list[dict]:
        state = self.state_store.load(default={}) or {}
        report = state.get("last_report") or {}
        return report.get("alerts", [])
