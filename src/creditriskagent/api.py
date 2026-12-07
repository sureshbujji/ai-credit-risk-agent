"""REST API (stdlib http.server) + light-theme HTML admin console."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from .config import Config
from .engine import Engine


def build_report_payload(engine: Engine) -> dict:
    state = engine.state_store.load(default={}) or {}
    report = state.get("last_report")
    if report is None:
        report = engine.run_pipeline()
    return report


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>Credit Risk Agent — Admin Console</title>
<style>
body{font-family:system-ui,sans-serif;background:#f7f7f5;color:#1c1c1c;max-width:960px;margin:0 auto;padding:24px}
h1{font-size:24px}h2{font-size:18px;border-bottom:1px solid #ddd;padding-bottom:4px}
.card{background:#fff;border:1px solid #e2e2e2;border-radius:8px;padding:16px;margin:12px 0}
table{border-collapse:collapse;width:100%}td,th{border:1px solid #e2e2e2;padding:6px 8px;text-align:left;font-size:14px}
th{background:#f0f0ee}.badge{display:inline-block;padding:2px 8px;border-radius:999px;font-size:12px}
.pending_approval{background:#fff3cd}.approved{background:#d4edda}.declined{background:#f8d7da}
.approve{background:#d4edda}.refer{background:#fff3cd}.decline{background:#f8d7da}
.disparity{background:#f8d7da}.compliant{background:#d4edda}.inconclusive{background:#e2e3e5}
button{padding:6px 12px;border:1px solid #ccc;border-radius:6px;background:#fff;cursor:pointer}
pre{white-space:pre-wrap;font-size:13px}
</style></head><body>
<h1>Credit Risk Agent — Admin Console</h1>
<p>Demo data is fictional (Fernwood Credit Union). Every decision is staged pending approval; a named approver makes it effective. Nothing is auto-approved or auto-denied.</p>
<div id="app">Loading…</div>
<script>
async function load(){const r=await fetch('/api/report');const d=await r.json();
const s=d.stats;
let h='';
h+='<div class="card"><h2>Overview</h2><p>'+s.applications+' applications</p><p>'+(d.summary||'')+'</p></div>';
h+='<div class="card"><h2>Recommended decisions</h2><table><tr><th>Outcome</th><th>Applications</th></tr>'+Object.entries(s.decisions).map(([k,v])=>'<tr><td>'+k+'</td><td>'+v+'</td></tr>').join('')+'</table><p>Staged: '+s.decisions_staged+' · Approved: '+s.decisions_approved+' · Declined: '+s.decisions_declined+' · Abstained: '+s.abstained+'</p></div>';
h+='<div class="card"><h2>Assessments</h2><table><tr><th>Application</th><th>Risk</th><th>DTI</th><th>Recommended</th><th>Status</th></tr>'+d.assessments.map(a=>{const dec=d.decisions.find(x=>x.application_id===a.application_id);return '<tr><td>'+a.application_id+'</td><td>'+(a.risk&&a.risk.score!=null?a.risk.score:'abstained')+'</td><td>'+(a.affordability?a.affordability.dti:'—')+'</td><td><span class="badge '+(dec?dec.recommended_outcome:'')+'">'+(dec?dec.recommended_outcome:'—')+'</span></td><td>'+(dec?dec.status:'—')+'</td></tr>'}).join('')+'</table></div>';
h+='<div class="card"><h2>Fairness (4/5ths rule)</h2><table><tr><th>Group</th><th>Applications</th><th>Approval rate</th><th>Ratio to best</th><th>Status</th></tr>'+d.fairness.groups.map(g=>'<tr><td>'+g.group+'</td><td>'+g.applications+'</td><td>'+(g.approval_rate!=null?g.approval_rate:'—')+'</td><td>'+(g.ratio_to_best!=null?g.ratio_to_best:'—')+'</td><td><span class="badge '+g.status+'">'+g.status+'</span></td></tr>').join('')+'</table></div>';
h+='<div class="card"><h2>Decisions</h2>'+d.decisions.map(x=>'<p><span class="badge '+x.status+'">'+x.status+'</span> <b>'+x.decision_id+'</b> — recommends <b>'+x.recommended_outcome+'</b>'+(x.effective_outcome?' (effective: '+x.effective_outcome+')':'')+(x.approved_by?' by '+x.approved_by:'')+' — '+(x.reasons.map(r=>r.code).join(', ')||'no adverse reasons')+'</p>').join('')+'</div>';
h+='<div class="card"><h2>Alerts</h2>'+(d.alerts.length?d.alerts.map(a=>'<p>['+a.severity+'] '+a.message+'</p>').join(''):'<p>No alerts fired.</p>')+'</div>';
document.getElementById('app').innerHTML=h;}
load();
</script></body></html>
"""


def make_handler(engine: Engine):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep stdout clean
            pass

        def _json(self, payload, status=200):
            body = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = urlparse(self.path).path
            try:
                if path == "/":
                    body = PAGE.encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif path == "/api/report":
                    self._json(build_report_payload(engine))
                elif path == "/api/applications":
                    book = engine.load_book()
                    self._json([a.to_dict() for a in book.applications])
                elif path.startswith("/api/applications/"):
                    app_id = path.rsplit("/", 1)[-1]
                    self._json(engine.get_assessment(app_id).to_dict())
                elif path == "/api/decisions":
                    self._json([d.to_dict() for d in engine.list_decisions()])
                elif path == "/api/fairness":
                    self._json(engine.get_fairness().to_dict())
                elif path == "/api/alerts":
                    self._json(engine.list_alerts())
                elif path == "/api/audit":
                    self._json(engine.audit.read_all())
                else:
                    self._json({"error": "not found"}, status=404)
            except KeyError as exc:
                self._json({"error": str(exc)}, status=404)
            except Exception as exc:  # noqa: BLE001 - surface as JSON error
                self._json({"error": str(exc)}, status=500)

        def do_POST(self):
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                body = json.loads(raw.decode() or "{}")
            except json.JSONDecodeError:
                self._json({"error": "invalid JSON body"}, status=400)
                return
            try:
                if path == "/api/decisions/approve":
                    rec = engine.approve_decision(
                        body["decision_id"], body["approver"]
                    )
                    self._json(rec.to_dict())
                elif path == "/api/decisions/decline":
                    rec = engine.decline_decision(
                        body["decision_id"],
                        body["approver"],
                        body.get("reason", ""),
                    )
                    self._json(rec.to_dict())
                elif path == "/api/analyze":
                    report = engine.run_pipeline()
                    self._json(report)
                else:
                    self._json({"error": "not found"}, status=404)
            except (KeyError, ValueError) as exc:
                self._json({"error": str(exc)}, status=400)
            except Exception as exc:  # noqa: BLE001
                self._json({"error": str(exc)}, status=500)

    return Handler


def serve(config: Config) -> None:
    engine = Engine(config)
    server = ThreadingHTTPServer(
        (config.api_host, config.api_port), make_handler(engine)
    )
    print(
        f"Credit Risk Agent console at "
        f"http://{config.api_host}:{config.api_port}/"
    )
    server.serve_forever()
