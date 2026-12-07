"""Fairness monitoring: approval-rate parity across self-reported groups.

Uses the 4/5ths rule: a group is flagged when its approval rate is below
80% of the highest group's approval rate. Groups with fewer applications
than ``fairness_min_group_n`` are reported as ``inconclusive`` — a small
sample is never called compliant, and never called a disparity either.
Approval rates use the rules' *recommended* approve outcomes among
decided (non-abstained) applications.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from .config import Config
from .models import (
    Application,
    CreditDecision,
    FairnessGroupReport,
    FairnessReport,
)

FOUR_FIFTHS = 0.8


def compute_fairness(
    applications: list[Application],
    decisions: dict[str, CreditDecision],
    config: Config,
) -> FairnessReport:
    """Compute per-group approval rates and 4/5ths-rule flags."""
    counts: Counter[str] = Counter()
    approved: Counter[str] = Counter()
    for app in applications:
        group = app.self_reported_group
        if group is None:
            continue
        decision = decisions.get(app.application_id)
        if decision is None:
            # Abstained: no decision exists, so it is not counted.
            continue
        counts[group] += 1
        if decision.recommended_outcome == "approve":
            approved[group] += 1

    rates: dict[str, float | None] = {}
    for group, total in counts.items():
        if total < config.fairness_min_group_n:
            rates[group] = None
        else:
            rates[group] = approved[group] / total

    judged = [r for r in rates.values() if r is not None]
    best = max(judged) if judged else None

    groups: list[FairnessGroupReport] = []
    disparity_found = False
    for group in sorted(counts):
        rate = rates[group]
        if rate is None:
            groups.append(
                FairnessGroupReport(
                    group=group,
                    applications=counts[group],
                    approved=approved[group],
                    approval_rate=None,
                    ratio_to_best=None,
                    status="inconclusive",
                )
            )
            continue
        ratio = rate / best if best else None
        # Round before comparing: a group exactly at the 80% boundary
        # (ratio 0.8) is compliant, not a disparity — float noise
        # (e.g. 0.64/0.8 == 0.7999999999999999) must not flip the verdict.
        ratio = round(ratio, 4) if ratio is not None else None
        if ratio is not None and ratio < FOUR_FIFTHS:
            status = "disparity"
            disparity_found = True
        else:
            status = "compliant"
        groups.append(
            FairnessGroupReport(
                group=group,
                applications=counts[group],
                approved=approved[group],
                approval_rate=round(rate, 4),
                ratio_to_best=round(ratio, 4) if ratio is not None else None,
                status=status,
            )
        )
    return FairnessReport(
        groups=groups,
        best_approval_rate=round(best, 4) if best is not None else None,
        disparity_found=disparity_found,
    )
