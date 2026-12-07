"""Improvement business case: size, prioritise and sequence the opportunities.

Each lever is described by its *addressable base* (staff minutes and direct INR
that the lever can remove) and a *capture rate* (the share the initiative is
expected to remove). The dashboard's what-if simulator uses exactly the same
bases and formula, so its numbers match this module at the default settings.
"""

from __future__ import annotations

import pandas as pd

from .lean_six_sigma import ASSUMPTIONS, defect_costs, high_exception_vendors, missed_discounts

APPROVAL_SLA_DAYS = 2  # default; the simulator allows 1-5 days
SLA_OPTIONS = (1, 2, 3, 4, 5)
CHASE_MINUTES_PER_DAY = 15  # follow-up effort for each day a PO approval runs over SLA


def lever_bases(cases: pd.DataFrame, log: pd.DataFrame, assumptions: dict = ASSUMPTIONS) -> list[dict]:
    """Addressable base and default capture rate for each improvement lever.

    value = capture × (minutes × hourly_cost / 60 + direct_inr)
    `defect` / `defect_count` say which Six Sigma defects the lever removes (for the
    before/after sigma projection).
    """
    hm = assumptions["handling_minutes"]
    costs = defect_costs(cases, assumptions).set_index("defect")

    def cost(defect: str, col: str) -> float:
        return float(costs.loc[defect, col]) if defect in costs.index else 0.0

    hourly = assumptions["hourly_cost_inr"]

    problem_vendors = high_exception_vendors(cases)
    exc = cases[cases["match_exception"] & cases["vendor"].isin(problem_vendors["vendor"])]
    exc_late_fees = float((exc["po_value_inr"] * exc["days_late"] / 30 * assumptions["late_fee_per_month"]).sum())
    exc_lost_discount = float(exc.loc[exc["discount_eligible"] & ~exc["discount_captured"], "po_value_inr"].sum()
                              * assumptions["early_payment_discount"])

    po = log[log.activity == "Create Purchase Order"].groupby("case_id")["timestamp"].min()
    ap = log[log.activity == "Approve Purchase Order"].groupby("case_id")["timestamp"].min()
    wait_days = (ap - po).dropna().dt.total_seconds() / 86400
    sla = {
        str(d): {
            "minutes": float((wait_days - d).clip(lower=0).sum() * CHASE_MINUTES_PER_DAY),
            "days_saved": float((wait_days - d).clip(lower=0).mean()) if len(wait_days) else 0.0,
        }
        for d in SLA_OPTIONS
    }

    return [
        {"key": "discount", "initiative": "Fast-track 2/10 discount invoices",
         "description": "Prioritise touchless invoices on discount terms in the daily payment run",
         "effort": 2, "owner": "Finance / AP", "capture": 0.8,
         "minutes": 0.0, "direct_inr": missed_discounts(cases, assumptions), "defect": None, "defect_count": 0},
        {"key": "vendor", "initiative": "Fix high-exception vendors",
         "description": f"Sync price master and contracts for the {len(problem_vendors)} vendors with ≥2× "
                        "average exception rate; vendor scorecards",
         "effort": 3, "owner": "Procurement", "capture": 0.6,
         "minutes": float(len(exc) * hm["match_exception"]), "direct_inr": exc_late_fees + exc_lost_discount,
         "defect": "match_exception", "defect_count": int(len(exc))},
        {"key": "maverick", "initiative": "Guided buying & 'No PO, No Pay'",
         "description": "Catalogues for MRO / IT, policy enforcement, buyer coaching",
         "effort": 4, "owner": "Procurement", "capture": 0.7,
         "minutes": cost("maverick", "handling_cost_inr") / hourly * 60, "direct_inr": cost("maverick", "direct_cost_inr"),
         "defect": "maverick", "defect_count": int(cases["maverick"].sum())},
        {"key": "approval", "initiative": "PO approval redesign",
         "description": "Delegation of authority, approval SLA, mobile approvals",
         "effort": 3, "owner": "Operations", "capture": 1.0,
         "minutes": sla[str(APPROVAL_SLA_DAYS)]["minutes"], "direct_inr": 0.0, "sla": sla,
         "defect": None, "defect_count": 0},
        {"key": "rpa", "initiative": "RPA for PO changes & rework",
         "description": "Bot syncs ERP price changes and resubmits corrected requisitions",
         "effort": 2, "owner": "GBS / Automation", "capture": 0.6,
         "minutes": float(cases["po_change"].sum() * hm["po_change"] + cases["pr_rework"].sum() * hm["pr_rework"]),
         "direct_inr": 0.0, "defect": None, "defect_count": 0},
        {"key": "duplicate", "initiative": "Duplicate-payment control",
         "description": "Pre-payment duplicate check (vendor + amount + invoice no.)",
         "effort": 1, "owner": "Finance / AP", "capture": 1.0,
         "minutes": cost("duplicate_payment", "handling_cost_inr") / hourly * 60,
         "direct_inr": cost("duplicate_payment", "direct_cost_inr"),
         "defect": "duplicate_payment", "defect_count": int(cases["duplicate_payment"].sum())},
        {"key": "late", "initiative": "Payment control tower",
         "description": "Due-date alerts and exception ageing dashboard for AP leads",
         "effort": 2, "owner": "Finance / AP", "capture": 0.7,
         "minutes": cost("late_payment", "handling_cost_inr") / hourly * 60,
         "direct_inr": cost("late_payment", "direct_cost_inr"),
         "defect": "late_payment", "defect_count": int(cases["late_payment"].sum())},
    ]


def lever_value(lever: dict, capture: float | None = None, hourly_cost: float = ASSUMPTIONS["hourly_cost_inr"]) -> float:
    c = lever["capture"] if capture is None else capture
    return c * (lever["minutes"] * hourly_cost / 60 + lever["direct_inr"])


def wave_for(effort: int) -> str:
    return "0-30 days" if effort <= 2 else ("31-60 days" if effort == 3 else "61-90 days")


def opportunities(cases: pd.DataFrame, log: pd.DataFrame, assumptions: dict = ASSUMPTIONS) -> pd.DataFrame:
    """Each improvement lever with annual value (INR), effort (1-5) and a priority quadrant.

    Values are annualised: the event log covers one year of activity.
    """
    rows = []
    for lv in lever_bases(cases, log, assumptions):
        desc = lv["description"]
        if lv["key"] == "approval":
            saved = lv["sla"][str(APPROVAL_SLA_DAYS)]["days_saved"]
            desc = (f"Delegation of authority, {APPROVAL_SLA_DAYS}-day SLA, mobile approvals "
                    f"(≈{saved:.1f} days saved per approved PO)")
        rows.append((lv["initiative"], desc, lever_value(lv, hourly_cost=assumptions["hourly_cost_inr"]),
                     lv["effort"], lv["owner"]))
    out = pd.DataFrame(rows, columns=["initiative", "description", "annual_value_inr", "effort", "owner"])
    value_cut = out["annual_value_inr"].median()
    out["quadrant"] = [
        ("Quick win" if e <= 2 else "Strategic bet") if v >= value_cut else ("Fill-in" if e <= 2 else "Plan later")
        for v, e in zip(out["annual_value_inr"], out["effort"])
    ]
    out["wave"] = out["effort"].map(wave_for)
    return out.sort_values("annual_value_inr", ascending=False).reset_index(drop=True)
