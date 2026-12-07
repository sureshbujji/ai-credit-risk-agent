# ai-credit-risk-agent

A production-grade lending credit-risk platform for a fictional demo
lender, **Fernwood Credit Union**. Given loan applications, it validates
intake, aggregates bureau-style signals, scores risk from named factors,
checks affordability (debt-to-income, payment-to-income, loan-size caps),
attaches adverse-action reason codes to every decline and referral,
monitors approval-rate parity across self-reported groups with the
4/5ths rule, and stages every credit decision behind an explicit
named-approver gate — nothing is ever auto-approved or auto-denied.

**All demo data is fictional.** The demo lender "Fernwood Credit Union"
is invented; applicants, scores and amounts are synthetic. This is a
demo with synthetic data, not real lending advice — never point it at
real credit records without checking your data-handling obligations
first.

Stdlib-only Python 3.12 — no third-party dependencies.

## What it does

- **Intake** applications (JSONL or JSON) with strict validation. A file
  is wholesale-rejected on any invalid record, and the error names the
  bad line and field. Duplicate application ids are rejected (within a
  file and against the existing book). Completeness is scored 0.0–1.0
  over the signals relevant to the application.
- **Bureau-style signal aggregation**: credit-score band, payment
  history, revolving utilisation, inquiries, delinquencies, public
  records, employment tenure, and income-verification status. Verified
  income is used when verification is "verified", stated income when
  "stated"; "unverified" income is unusable, so the application
  abstains rather than being scored on untrusted income.
- **Risk scoring**: a 0–100 score from named factors — credit score,
  payment history, utilisation, inquiries, delinquencies, public
  records, employment tenure, income verification — with a low /
  moderate / elevated / high band. When a required signal is missing
  the assessment honestly abstains (`insufficient_data`): a missing
  signal never silently counts as zero risk, and no decision or
  affordability figure is computed for an abstained application.
- **Affordability**: amortised monthly payment at the APR implied by
  the risk band, debt-to-income ratio (existing debts + new payment /
  monthly income), payment-to-income ratio, and loan amount as a
  multiple of annual income.
- **Decisions**: rules recommend `approve`, `refer` or `decline`.
  Declines fire on score ≥ 80, DTI > 0.50, ≥ 3 delinquencies, ≥ 2
  public records, credit score < 550, or PTI > 0.35. Referrals fire on
  score ≥ 60, DTI > 0.43, PTI > 0.25, loan > 3× income, credit score
  < 620, stated (unverified) income, utilisation ≥ 75%, ≥ 5 inquiries,
  or a public record.
- **Adverse-action reason codes**: every decline and referral carries
  named codes in plain language — insufficient credit history,
  delinquent past obligations, excessive obligations, insufficient
  income for the amount, high revolving utilisation, too many recent
  inquiries, public records present, income not verified, elevated
  risk score (fallback, so a decision never goes out reason-less),
  insufficient data (abstentions).
- **Fairness monitoring**: approval-rate parity across self-reported
  groups with the 4/5ths rule. A group is flagged when its approval
  rate is below 80% of the highest group's rate. Groups with fewer
  than 5 decided applications are reported `inconclusive` — a small
  sample is never called compliant and never called a disparity.
- **Approval gate**: every credit decision is staged
  `pending_approval` and becomes effective only when a named approver
  explicitly approves it (the recommended outcome takes effect) or
  declines it (the effective outcome becomes "decline"). There is no
  auto-approve or auto-deny path anywhere in the code. Every approval
  and decline is recorded in the decision history and the audit log.
- **Alerts** on threshold breaches (high-risk concentration, fairness
  disparity, referral backlog, insufficient-data share, per-application
  high risk score) with severity and persisted cooldowns, so a second
  identical run fires 0 alerts.
- **Providers**: a deterministic offline FakeLLM plus an
  OpenAI-compatible provider stub. Rules decide; the LLM only suggests
  — its suggestion is recorded on the assessment but never overrides
  the rule score or the recommended outcome.
- **Persistence**: atomic JSON store + append-only JSONL audit log.
- **Serve** a stdlib REST API + light-theme HTML admin console
  (applications, assessments, decisions, fairness table, alerts,
  audit trail).

## Architecture

```
src/creditriskagent/
├── config.py          explicit kwargs > AI_CREDIT_RISK_AGENT_* env vars; explicit data_dir only
├── models.py          Application, CreditBook, RiskAssessment, Affordability,
│                      AdverseReason, CreditDecision, FairnessReport, Alert,
│                      ApplicationAssessment
├── intake.py          strict validation (wholesale-reject, names the bad field),
│                      duplicate detection, completeness scoring
├── bureau.py          bureau-style signal aggregation, credit-score bands,
│                      effective income, missing-signal detection
├── risk.py            rule-based 0-100 scoring with per-factor reasons + abstention
├── affordability.py   amortised payment, DTI, PTI, loan-to-income
├── adverse_action.py  named adverse-action reason codes in plain language
├── decisions.py       approve / refer / decline recommendations + the approval
│                      gate (staged → effective only via a named approver)
├── fairness.py        approval-rate parity, 4/5ths rule, inconclusive small samples
├── alerts.py          threshold rules, severity, persisted cooldowns
├── providers.py       LLMProvider protocol; deterministic offline FakeProvider;
│                      OpenAI-compatible adapter via env only (never used by tests/demo)
├── store.py           atomic JSON store + append-only JSONL audit log
├── engine.py          orchestrates intake → bureau → risk → affordability →
│                      decision staging → fairness → alerts; persists state + audit
├── demo.py            fictional Fernwood Credit Union book (36 applications)
├── api.py             stdlib http.server REST API + HTML admin console
└── cli.py             ingest / score / decide / approve / decline / show /
                       alerts / fairness / serve / demo / eval
eval/golden_eval.py    20 deterministic checks with hand-computed expectations
examples/              small fictional Fernwood sample (JSONL)
tests/                 unittest, one file per module
```

## How to run

```bash
# Demo (fictional Fernwood Credit Union book, 36 applications)
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-demo demo

# Your own applications file (JSONL, or a JSON list/book)
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data ingest examples/fernwood_sample.jsonl
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data score
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data show APP-EX-001
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data decide APP-EX-002
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data fairness
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data approve DEC-APP-EX-001 --approver "Your Name"
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data decline DEC-APP-EX-002 --approver "Your Name" --reason "manual review"
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data alerts

# Admin console (http://127.0.0.1:8082/)
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-data serve

# Golden eval
PYTHONPATH=src python3 -m creditriskagent --data-dir /tmp/cr-eval eval
```

Configuration is explicit kwargs > `AI_CREDIT_RISK_AGENT_*` env vars. The
data directory is explicit-only (`--data-dir` or
`AI_CREDIT_RISK_AGENT_DATA_DIR`); the code never writes to your home
directory or any implicit path.

## Test results

Run with `PYTHONPATH=src python3 -m unittest discover -s tests -t .`
(Python 3.12.3, stdlib unittest). All suites passing:

| Suite | Tests |
|---|---|
| test_config | 8 |
| test_models | 12 |
| test_store | 9 |
| test_intake | 24 |
| test_bureau | 12 |
| test_risk | 15 |
| test_affordability | 13 |
| test_adverse_action | 13 |
| test_fairness | 9 |
| test_decisions | 25 |
| test_alerts | 15 |
| test_providers | 11 |
| test_engine | 20 |
| test_demo | 7 |
| test_api | 15 |
| test_cli | 12 |
| **Total** | **220** |

Golden eval: **20/20 passed**
(`PYTHONPATH=src python3 eval/golden_eval.py` — checks include the score
math (6+5+4+3 = 18) and the score cap at 100, affordability
($375.48/mo, DTI 0.1594, PTI 0.0469, loan-to-income 0.125), the DTI
referral edge (0.4368) and decline edge (0.7148), the PTI referral edge
(0.2539), insufficient-data abstention (missing credit score, unverified
income), affordability on an abstained application raising instead of
inventing a figure, the decline's named adverse-action codes, the
approval gate holding then approving with a named approver (and refusing
a second approval), the decline path, strict intake naming the bad line
and field, duplicate-id rejection, completeness scoring, the fairness
4/5ths math (0.8 vs 0.5 → ratio 0.625 → disparity; n=3 →
inconclusive), credit-score band boundaries, the loan-to-income cap
(3.3333), and the demo aggregates with the alert cooldown suppressing a
re-fire.)

## Demo verification

`--data-dir /tmp/cr-demo demo` produces: 36 applications; recommended
decisions **approve 18, refer 6, decline 8**; **4 abstained**
(insufficient data); **7 high-risk (≥ 70)**; **32 decisions staged
pending approval** (0 approved, 0 declined — nothing is effective until
a named approver acts); **9 alerts fired** (1 high-risk concentration
at 22%, 1 fairness disparity, 7 per-application high-risk scores).
Fairness: **hispanic 40.0% approval (ratio 0.65) → disparity**;
**other n=1 → inconclusive**; asian 50.0%, black 60.0%, white 61.5% →
compliant. Top risk: **APP-0028, APP-0029 and APP-0031 at 100**,
declined with named adverse-action codes. The demo is seeded, so the
same output repeats across fresh data directories.

## License

MIT — see `LICENSE`.
