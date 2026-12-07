"""CLI: ingest / score / decide / approve / decline / show / alerts /
fairness / serve / demo / eval.
"""

from __future__ import annotations

import argparse
import json
import sys

from .api import serve
from .config import Config
from .demo import run_demo
from .engine import Engine


def _engine(args: argparse.Namespace) -> Engine:
    return Engine(Config.from_env(data_dir=args.data_dir))


def _print_report(report: dict) -> None:
    stats = report["stats"]
    print(f"Applications: {stats['applications']}")
    print(f"Recommended decisions: {stats['decisions']}")
    print(f"Abstained (insufficient data): {stats['abstained']}")
    print(f"High risk (>= 70): {stats['high_risk']}")
    print(f"Decisions staged: {stats['decisions_staged']} "
          f"(approved {stats['decisions_approved']}, "
          f"declined {stats['decisions_declined']})")
    print(f"Fairness disparity found: {stats['fairness_disparity']}")
    print(f"Alerts fired: {stats['alerts_fired']}")
    print(report.get("summary", ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="creditriskagent",
        description="Lending credit-risk platform (fictional demo data).",
    )
    parser.add_argument("--data-dir", required=True,
                        help="explicit data directory (no implicit default)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_ingest = sub.add_parser("ingest", help="ingest an applications file")
    p_ingest.add_argument("path")

    sub.add_parser("score", help="score, check affordability, stage decisions")

    p_decide = sub.add_parser("decide", help="show the staged decision for an application")
    p_decide.add_argument("application_id")

    p_approve = sub.add_parser("approve", help="approve a staged decision")
    p_approve.add_argument("decision_id")
    p_approve.add_argument("--approver", required=True)

    p_decline = sub.add_parser("decline", help="decline a staged decision")
    p_decline.add_argument("decision_id")
    p_decline.add_argument("--approver", required=True)
    p_decline.add_argument("--reason", default="")

    p_show = sub.add_parser("show", help="show one application's assessment")
    p_show.add_argument("application_id")

    sub.add_parser("alerts", help="list alerts from the last run")
    sub.add_parser("fairness", help="show the fairness (4/5ths rule) report")
    sub.add_parser("serve", help="serve the REST API + admin console")
    sub.add_parser("demo", help="load the fictional Fernwood demo book and run it")
    sub.add_parser("eval", help="run the golden eval")

    args = parser.parse_args(argv)

    if args.command == "eval":
        from eval.golden_eval import main as eval_main

        return eval_main()

    engine = _engine(args)

    if args.command == "ingest":
        book = engine.ingest_file(args.path)
        print(f"Ingested {len(book.applications)} application(s) from {args.path}")
        return 0

    if args.command == "score":
        _print_report(engine.run_pipeline())
        return 0

    if args.command == "decide":
        assessment = engine.get_assessment(args.application_id)
        decision_id = assessment.decision_id
        if decision_id is None:
            risk = assessment.risk
            missing = risk.missing_signals if risk else []
            print(f"{args.application_id}: no decision — insufficient data "
                  f"(missing: {', '.join(missing)})")
            return 1
        decision = engine.get_decision(decision_id)
        print(f"{args.application_id}: recommends {decision.recommended_outcome} "
              f"({decision.status})")
        for reason in decision.reasons:
            print(f"  - [{reason.code}] {reason.plain_language}")
        return 0

    if args.command == "approve":
        decision = engine.approve_decision(args.decision_id, args.approver)
        print(f"{decision.decision_id} approved by {decision.approved_by}: "
              f"effective outcome {decision.effective_outcome}")
        return 0

    if args.command == "decline":
        decision = engine.decline_decision(
            args.decision_id, args.approver, args.reason
        )
        print(f"{decision.decision_id} declined by {decision.approved_by}")
        return 0

    if args.command == "show":
        assessment = engine.get_assessment(args.application_id)
        print(json.dumps(assessment.to_dict(), indent=2))
        return 0

    if args.command == "alerts":
        alerts = engine.list_alerts()
        if not alerts:
            print("No alerts fired in the last run.")
            return 0
        for alert in alerts:
            print(f"[{alert['severity']}] {alert['rule']}: {alert['message']}")
        return 0

    if args.command == "fairness":
        fairness = engine.get_fairness()
        for group in fairness.groups:
            rate = (
                f"{group.approval_rate:.1%}"
                if group.approval_rate is not None
                else "—"
            )
            ratio = (
                f"{group.ratio_to_best:.2f}"
                if group.ratio_to_best is not None
                else "—"
            )
            print(f"{group.group}: n={group.applications} approved={group.approved} "
                  f"rate={rate} ratio={ratio} {group.status}")
        print(f"Disparity found: {fairness.disparity_found}")
        return 0

    if args.command == "serve":
        serve(engine.config)
        return 0

    if args.command == "demo":
        _print_report(run_demo(engine, args.data_dir))
        return 0

    parser.error(f"unknown command {args.command!r}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
