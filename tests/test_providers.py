"""Tests for LLM providers (rules decide; the LLM only suggests)."""

import unittest

from creditriskagent.providers import (
    FakeProvider,
    OpenAICompatibleProvider,
    get_provider,
)


class TestFakeProvider(unittest.TestCase):
    def test_summarize_counts(self):
        provider = FakeProvider()
        report = {"stats": {"applications": 36,
                            "decisions": {"approve": 18, "refer": 6,
                                          "decline": 8},
                            "decisions_staged": 32, "alerts_fired": 9}}
        text = provider.summarize(report)
        self.assertIn("36", text)
        self.assertIn("approve 18", text)
        self.assertIn("32 decision(s) staged", text)

    def test_suggest_risk_states_suggestion_only(self):
        provider = FakeProvider()
        text = provider.suggest_risk(
            {"application_id": "A1"}, {"score": 42, "band": "moderate"}
        )
        self.assertIn("42", text)
        self.assertIn("suggestion only", text)

    def test_suggest_risk_abstention(self):
        provider = FakeProvider()
        text = provider.suggest_risk({"application_id": "A1"}, {"score": None})
        self.assertIn("abstained", text)

    def test_suggest_risk_none_risk(self):
        provider = FakeProvider()
        text = provider.suggest_risk({"application_id": "A1"}, None)
        self.assertIn("abstained", text)


class TestOpenAICompatibleProvider(unittest.TestCase):
    def test_requires_base_url(self):
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider(base_url="", api_key=None, model="m")

    def test_stores_config(self):
        provider = OpenAICompatibleProvider(
            base_url="https://example.invalid/v1/", api_key="k", model="m"
        )
        self.assertEqual(provider.base_url, "https://example.invalid/v1")
        self.assertEqual(provider.model, "m")

    def test_request_failure_raises_runtime_error(self):
        provider = OpenAICompatibleProvider(
            base_url="https://127.0.0.1:1", api_key=None, model="m",
            timeout=1.0,
        )
        with self.assertRaises(RuntimeError):
            provider.summarize({"stats": {}})


class TestGetProvider(unittest.TestCase):
    def test_fake(self):
        self.assertIsInstance(get_provider("fake"), FakeProvider)

    def test_openai_compatible_needs_url(self):
        with self.assertRaises(ValueError):
            get_provider("openai-compatible")

    def test_openai_compatible_with_url(self):
        provider = get_provider("openai-compatible",
                                base_url="https://example.invalid/v1")
        self.assertIsInstance(provider, OpenAICompatibleProvider)

    def test_unknown_provider(self):
        with self.assertRaises(ValueError):
            get_provider("nope")


if __name__ == "__main__":
    unittest.main()
