"""Tests for the fictional Fernwood demo book."""

import tempfile
import unittest

from creditriskagent.config import Config
from creditriskagent.demo import DEMO_ROWS, build_demo_book, run_demo
from creditriskagent.engine import Engine


class TestDemoBook(unittest.TestCase):
    def test_36_applications(self):
        self.assertEqual(len(DEMO_ROWS), 36)
        self.assertEqual(len(build_demo_book().applications), 36)

    def test_unique_ids(self):
        ids = [row["application_id"] for row in DEMO_ROWS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_all_rows_validate(self):
        book = build_demo_book()
        self.assertTrue(all(a.application_id for a in book.applications))

    def test_demo_deterministic(self):
        with tempfile.TemporaryDirectory() as tmp1, \
                tempfile.TemporaryDirectory() as tmp2:
            report1 = run_demo(Engine(Config(data_dir=tmp1)), tmp1)
            report2 = run_demo(Engine(Config(data_dir=tmp2)), tmp2)
            self.assertEqual(report1["stats"], report2["stats"])

    def test_demo_aggregates(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run_demo(Engine(Config(data_dir=tmp)), tmp)
            stats = report["stats"]
            self.assertEqual(stats["applications"], 36)
            self.assertEqual(stats["decisions"],
                             {"approve": 18, "refer": 6, "decline": 8})
            self.assertEqual(stats["abstained"], 4)
            self.assertEqual(stats["high_risk"], 7)
            self.assertEqual(stats["decisions_staged"], 32)
            self.assertEqual(stats["alerts_fired"], 9)
            self.assertTrue(stats["fairness_disparity"])

    def test_demo_fairness_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run_demo(Engine(Config(data_dir=tmp)), tmp)
            groups = {g["group"]: g for g in report["fairness"]["groups"]}
            self.assertEqual(groups["hispanic"]["status"], "disparity")
            self.assertEqual(groups["other"]["status"], "inconclusive")
            self.assertEqual(groups["white"]["status"], "compliant")

    def test_demo_top_risk_is_declined(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = run_demo(Engine(Config(data_dir=tmp)), tmp)
            scored = [a for a in report["assessments"]
                      if a["risk"]["score"] is not None]
            top = max(scored, key=lambda a: a["risk"]["score"])
            self.assertEqual(top["risk"]["score"], 100)
            decision = next(d for d in report["decisions"]
                            if d["application_id"] == top["application_id"])
            self.assertEqual(decision["recommended_outcome"], "decline")


if __name__ == "__main__":
    unittest.main()
