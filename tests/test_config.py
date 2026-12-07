"""Tests for configuration."""

import os
import unittest

from creditriskagent.config import Config


class TestConfig(unittest.TestCase):
    def test_data_dir_required(self):
        with self.assertRaises(ValueError):
            Config.from_env(data_dir=None)

    def test_defaults(self):
        cfg = Config(data_dir="/tmp/x")
        self.assertEqual(cfg.high_risk_threshold, 70)
        self.assertEqual(cfg.decline_score_threshold, 80)
        self.assertEqual(cfg.refer_score_threshold, 60)
        self.assertEqual(cfg.dti_limit, 0.43)
        self.assertEqual(cfg.dti_decline, 0.50)
        self.assertEqual(cfg.pti_limit, 0.25)
        self.assertEqual(cfg.pti_decline, 0.35)
        self.assertEqual(cfg.loan_income_cap, 3.0)
        self.assertEqual(cfg.low_credit_threshold, 620)
        self.assertEqual(cfg.decline_credit_threshold, 550)
        self.assertEqual(cfg.fairness_min_group_n, 5)
        self.assertEqual(cfg.api_port, 8082)
        self.assertEqual(cfg.llm_provider, "fake")

    def test_explicit_kwarg_wins(self):
        cfg = Config.from_env(data_dir="/tmp/x", dti_limit=0.5)
        self.assertEqual(cfg.dti_limit, 0.5)

    def test_env_var(self):
        os.environ["AI_CREDIT_RISK_AGENT_DTI_LIMIT"] = "0.40"
        try:
            cfg = Config.from_env(data_dir="/tmp/x")
            self.assertEqual(cfg.dti_limit, 0.40)
        finally:
            del os.environ["AI_CREDIT_RISK_AGENT_DTI_LIMIT"]

    def test_env_data_dir(self):
        os.environ["AI_CREDIT_RISK_AGENT_DATA_DIR"] = "/tmp/env-dir"
        try:
            cfg = Config.from_env()
            self.assertEqual(cfg.data_dir, "/tmp/env-dir")
        finally:
            del os.environ["AI_CREDIT_RISK_AGENT_DATA_DIR"]

    def test_invalid_env_float(self):
        os.environ["AI_CREDIT_RISK_AGENT_DTI_LIMIT"] = "not-a-number"
        try:
            with self.assertRaises(ValueError):
                Config.from_env(data_dir="/tmp/x")
        finally:
            del os.environ["AI_CREDIT_RISK_AGENT_DTI_LIMIT"]

    def test_invalid_env_int(self):
        os.environ["AI_CREDIT_RISK_AGENT_API_PORT"] = "abc"
        try:
            with self.assertRaises(ValueError):
                Config.from_env(data_dir="/tmp/x")
        finally:
            del os.environ["AI_CREDIT_RISK_AGENT_API_PORT"]

    def test_frozen(self):
        cfg = Config(data_dir="/tmp/x")
        with self.assertRaises(AttributeError):
            cfg.dti_limit = 0.9  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
