"""LLM providers for credit-risk summaries.

``LLMProvider`` is the protocol. ``FakeProvider`` is a deterministic offline
implementation used by tests, the demo and the default configuration — it
never calls the network and only restates numbers the rules already
computed. ``OpenAICompatibleProvider`` talks to an OpenAI-compatible
chat-completions endpoint using only the stdlib, configured via env vars;
it is never used by tests or the demo.

A provider may *suggest* (e.g. a risk reading); rules always decide. The
suggestion is recorded on the assessment but never overrides the rule
score or the recommended outcome.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Protocol


class LLMProvider(Protocol):
    def summarize(self, report: dict) -> str: ...

    def suggest_risk(self, application: dict, risk: dict | None) -> str: ...


class FakeProvider:
    """Deterministic offline provider: renders the numbers as prose."""

    def summarize(self, report: dict) -> str:
        stats = report.get("stats", {})
        lines = [
            f"Processed {stats.get('applications', 0)} applications."
        ]
        decisions = stats.get("decisions", {})
        if decisions:
            lines.append(
                "Recommended decisions: "
                + ", ".join(
                    f"{decision} {count}"
                    for decision, count in sorted(decisions.items())
                )
                + "."
            )
        lines.append(
            f"{stats.get('decisions_staged', 0)} decision(s) staged pending "
            f"approval; {stats.get('alerts_fired', 0)} alert(s) fired."
        )
        return " ".join(lines)

    def suggest_risk(self, application: dict, risk: dict | None) -> str:
        if risk is None or risk.get("score") is None:
            return (
                "Risk scoring abstained (insufficient data); "
                "a human reviewer should request the missing signals."
            )
        return (
            f"Application {application.get('application_id')} scored "
            f"{risk.get('score')} ({risk.get('band')}). "
            "Rule-based scoring applies; this is a suggestion only."
        )


class OpenAICompatibleProvider:
    """Minimal OpenAI-compatible chat-completions client (stdlib only).

    Configured via env: AI_CREDIT_RISK_AGENT_LLM_BASE_URL,
    AI_CREDIT_RISK_AGENT_LLM_API_KEY, AI_CREDIT_RISK_AGENT_LLM_MODEL.
    Never used by tests or the demo.
    """

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str | None,
        model: str,
        timeout: float = 30.0,
    ) -> None:
        if not base_url:
            raise ValueError("OpenAICompatibleProvider requires a base_url")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.timeout = timeout

    def _chat(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.2,
        }
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        if self.api_key:
            request.add_header("Authorization", f"Bearer {self.api_key}")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                body = json.loads(resp.read().decode())
        except urllib.error.URLError as exc:
            raise RuntimeError(f"LLM provider request failed: {exc}") from exc
        try:
            return body["choices"][0]["message"]["content"].strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise RuntimeError(f"Unexpected LLM provider response: {body!r}") from exc

    def summarize(self, report: dict) -> str:
        return self._chat(
            "You summarise credit-risk pipeline reports in 3-5 plain "
            "sentences for a lending manager. No invented numbers.",
            json.dumps(report)[:8000],
        )

    def suggest_risk(self, application: dict, risk: dict | None) -> str:
        return self._chat(
            "You suggest a risk reading for a credit application. State "
            "your reasoning briefly and note that rules decide, not you.",
            json.dumps({"application": application, "risk": risk})[:4000],
        )


def get_provider(
    name: str,
    *,
    base_url: str | None = None,
    api_key: str | None = None,
    model: str = "fake-credit-risk-summariser",
) -> LLMProvider:
    if name == "fake":
        return FakeProvider()
    if name == "openai-compatible":
        if not base_url:
            raise ValueError(
                "openai-compatible provider requires "
                "AI_CREDIT_RISK_AGENT_LLM_BASE_URL"
            )
        return OpenAICompatibleProvider(
            base_url=base_url, api_key=api_key, model=model
        )
    raise ValueError(f"Unknown LLM provider: {name!r}")
