"""Tests for the REST API + admin console."""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from creditriskagent.api import make_handler
from creditriskagent.config import Config
from creditriskagent.demo import run_demo
from creditriskagent.engine import Engine


class ApiTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.engine = Engine(Config(data_dir=self.tmp.name))
        run_demo(self.engine, self.tmp.name)
        self.server = ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler(self.engine)
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever,
                                       daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def _get(self, path):
        with urllib.request.urlopen(
                f"http://127.0.0.1:{self.port}{path}", timeout=5) as resp:
            return resp.status, resp.read()

    def _post(self, path, body):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_console_page(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Credit Risk Agent", body)
        self.assertIn(b"Fernwood", body)

    def test_report(self):
        status, body = self._get("/api/report")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["stats"]["applications"], 36)
        self.assertIn("fairness", data)

    def test_applications(self):
        status, body = self._get("/api/applications")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)), 36)

    def test_one_application(self):
        status, body = self._get("/api/applications/APP-0001")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["application_id"], "APP-0001")

    def test_unknown_application_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/applications/ZZZ")
        self.assertEqual(ctx.exception.code, 404)

    def test_decisions(self):
        status, body = self._get("/api/decisions")
        self.assertEqual(status, 200)
        decisions = json.loads(body)
        self.assertEqual(len(decisions), 32)
        self.assertTrue(all(d["status"] == "pending_approval"
                            for d in decisions))

    def test_fairness(self):
        status, body = self._get("/api/fairness")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertTrue(data["disparity_found"])

    def test_alerts(self):
        status, body = self._get("/api/alerts")
        self.assertEqual(status, 200)
        self.assertEqual(len(json.loads(body)), 9)

    def test_audit(self):
        status, body = self._get("/api/audit")
        self.assertEqual(status, 200)
        self.assertTrue(len(json.loads(body)) >= 2)

    def test_approve_via_api(self):
        status, data = self._post("/api/decisions/approve", {
            "decision_id": "DEC-APP-0001", "approver": "Dana Approver",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "approved")
        self.assertEqual(data["effective_outcome"], "approve")

    def test_approve_without_approver_fails(self):
        status, data = self._post("/api/decisions/approve", {
            "decision_id": "DEC-APP-0002",
        })
        self.assertEqual(status, 400)

    def test_approve_twice_fails(self):
        self._post("/api/decisions/approve", {
            "decision_id": "DEC-APP-0001", "approver": "Dana Approver",
        })
        status, _ = self._post("/api/decisions/approve", {
            "decision_id": "DEC-APP-0001", "approver": "Dana Approver",
        })
        self.assertEqual(status, 400)

    def test_decline_via_api(self):
        status, data = self._post("/api/decisions/decline", {
            "decision_id": "DEC-APP-0002", "approver": "Dana Approver",
            "reason": "manual review",
        })
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "declined")

    def test_unknown_route_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._get("/api/nope")
        self.assertEqual(ctx.exception.code, 404)

    def test_analyze_endpoint(self):
        status, data = self._post("/api/analyze", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["stats"]["applications"], 36)


if __name__ == "__main__":
    unittest.main()
