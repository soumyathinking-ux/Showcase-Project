"""Improvement business case: size, prioritise and sequence the opportunities."""

from __future__ import annotations

import pandas as pd

from .lean_six_sigma import ASSUMPTIONS, defect_costs, high_exception_vendors, missed_discounts

APPROVAL_SLA_DAYS = 2.0


def opportunities(cases: pd.DataFrame, log: pd.DataFrame, assumptions: dict = ASSUMPTIONS) -> pd.DataFrame:
    """Each improvement lever with annual value (INR), effort (1-5) and a priority quadrant.

    Values are annualised: the event log covers one year of activity.
    """
    rate = assumptions["hourly_cost_inr"] / 60
    hm = assumptions["handling_minutes"]
    costs = defect_costs(cases, assumptions).set_index("defect")

    # 1. Discount capture
    discount_value = missed_discounts(cases, assumptions) * 0.8

    # 2. Vendor master & price agreement clean-up for vendors with >= 2x average exception rate
    problem_vendors = high_exception_vendors(cases)
    exc = cases[cases["match_exception"] & cases["vendor"].isin(problem_vendors["vendor"])]
    exc_late_fees = float((exc["po_value_inr"] * exc["days_late"] / 30 * assumptions["late_fee_per_month"]).sum())
    exc_lost_discount = float(exc.loc[exc["discount_eligible"] & ~exc["discount_captured"], "po_value_inr"].sum()
                              * assumptions["early_payment_discount"])
    vendor_value = 0.6 * (len(exc) * hm["match_exception"] * rate + exc_late_fees + exc_lost_discount)

    # 3. Guided buying + "no PO, no pay" policy
    maverick_value = 0.7 * float(costs.loc["maverick", "total_cost_inr"]) if "maverick" in costs.index else 0.0

    # 4. PO approval redesign: delegation of authority, 48h SLA, mobile approvals
    po = log[log.activity == "Create Purchase Order"].groupby("case_id")["timestamp"].min()
    ap = log[log.activity == "Approve Purchase Order"].groupby("case_id")["timestamp"].min()
    wait_days = ((ap - po).dropna().dt.total_seconds() / 86400)
    excess_days = (wait_days - APPROVAL_SLA_DAYS).clip(lower=0)
    # Each day over SLA triggers ~15 minutes of chasing by buyers and requesters.
    approval_value = float(excess_days.sum() * 15 * rate)
    approval_days_saved = float(excess_days.mean()) if len(excess_days) else 0.0

    # 5. RPA for PO change and requisition-rework handling
    rpa_value = 0.6 * (cases["po_change"].sum() * hm["po_change"] + cases["pr_rework"].sum() * hm["pr_rework"]) * rate

    # 6. Pre-payment duplicate check in the payment run
    dup_value = float(costs.loc["duplicate_payment", "total_cost_inr"]) if "duplicate_payment" in costs.index else 0.0

    # 7. Payment-run control tower (due-date alerts, exception ageing)
    late_value = 0.7 * float(costs.loc["late_payment", "total_cost_inr"]) if "late_payment" in costs.index else 0.0

    rows = [
        ("Fast-track 2/10 discount invoices", "Prioritise touchless invoices on discount terms in the daily payment run",
         discount_value, 2, "Finance / AP"),
        ("Fix high-exception vendors", f"Sync price master and contracts for the {len(problem_vendors)} vendors with ≥2× "
         "average exception rate; vendor scorecards", 
         vendor_value, 3, "Procurement"),
        ("Guided buying & 'No PO, No Pay'", "Catalogues for MRO / IT, policy enforcement, buyer coaching",
         maverick_value, 4, "Procurement"),
        ("PO approval redesign", f"Delegation of authority, {APPROVAL_SLA_DAYS:.0f}-day SLA, mobile approvals "
         f"(≈{approval_days_saved:.1f} days saved per approved PO)", approval_value, 3, "Operations"),
        ("RPA for PO changes & rework", "Bot syncs ERP price changes and resubmits corrected requisitions",
         rpa_value, 2, "GBS / Automation"),
        ("Duplicate-payment control", "Pre-payment duplicate check (vendor + amount + invoice no.)",
         dup_value, 1, "Finance / AP"),
        ("Payment control tower", "Due-date alerts and exception ageing dashboard for AP leads",
         late_value, 2, "Finance / AP"),
    ]
    out = pd.DataFrame(rows, columns=["initiative", "description", "annual_value_inr", "effort", "owner"])
    value_cut = out["annual_value_inr"].median()
    out["quadrant"] = [
        ("Quick win" if e <= 2 else "Strategic bet") if v >= value_cut else ("Fill-in" if e <= 2 else "Plan later")
        for v, e in zip(out["annual_value_inr"], out["effort"])
    ]
    out["wave"] = out["effort"].map(lambda e: "0-30 days" if e <= 2 else ("31-60 days" if e == 3 else "61-90 days"))
    return out.sort_values("annual_value_inr", ascending=False).reset_index(drop=True)
