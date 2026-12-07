"""Lean Six Sigma metrics: KPIs, DPMO / sigma level, Pareto, control charts."""

from __future__ import annotations

from statistics import NormalDist

import pandas as pd

from .mining import DEFECT_TYPES

# Cost assumptions (INR). Documented in the README; change here to re-run the case.
ASSUMPTIONS = {
    "hourly_cost_inr": 900,  # fully loaded cost of a P2P / AP staff hour
    "handling_minutes": {  # extra effort created by each defect
        "pr_rework": 20,
        "po_change": 25,
        "maverick": 45,
        "match_exception": 75,
        "late_payment": 15,
        "duplicate_payment": 120,
    },
    "late_fee_per_month": 0.015,  # late-payment interest charged by vendors
    "maverick_price_leakage": 0.04,  # off-contract price premium on maverick spend
    "early_payment_discount": 0.02,  # 2/10 Net 45 terms
}


def sigma_level(dpmo: float) -> float:
    """Short-term sigma level (with the conventional 1.5 sigma shift)."""
    yield_ = min(max(1 - dpmo / 1_000_000, 1e-9), 1 - 1e-9)
    return NormalDist().inv_cdf(yield_) + 1.5


def kpis(cases: pd.DataFrame) -> dict:
    n = len(cases)
    if n == 0:
        return {"cases": 0}
    opportunities = len(DEFECT_TYPES)
    defects = int(cases[list(DEFECT_TYPES)].sum().sum())
    dpmo = defects / (n * opportunities) * 1_000_000
    eligible = cases["discount_eligible"]
    lead_hours = (cases["cycle_days"] * 24).sum()
    return {
        "cases": n,
        "spend_inr": float(cases["po_value_inr"].sum()),
        "median_cycle_days": float(cases["cycle_days"].median()),
        "p90_cycle_days": float(cases["cycle_days"].quantile(0.9)),
        "median_invoice_to_pay_days": float(cases["invoice_to_pay_days"].median()),
        "touchless_rate": float(cases["touchless"].mean()),
        "first_pass_yield": float(cases["first_pass"].mean()),
        "happy_path_rate": float(cases["happy_path"].mean()),
        "on_time_payment_rate": float(1 - cases["late_payment"].mean()),
        "discount_capture_rate": float(cases.loc[eligible, "discount_captured"].mean()) if eligible.any() else 0.0,
        "match_exception_rate": float(cases["match_exception"].mean()),
        "maverick_rate": float(cases["maverick"].mean()),
        "defects": defects,
        "opportunities_per_case": opportunities,
        "dpmo": dpmo,
        "sigma_level": sigma_level(dpmo),
        "process_cycle_efficiency": float(cases["touch_hours"].sum() / lead_hours) if lead_hours else 0.0,
    }


def defect_costs(cases: pd.DataFrame, assumptions: dict = ASSUMPTIONS) -> pd.DataFrame:
    """Cost of poor quality per defect type, sorted for a Pareto chart."""
    rate = assumptions["hourly_cost_inr"] / 60
    rows = []
    for col, label in DEFECT_TYPES.items():
        flagged = cases[cases[col]]
        handling = len(flagged) * assumptions["handling_minutes"][col] * rate
        extra = 0.0
        if col == "late_payment":
            extra = float((flagged["po_value_inr"] * flagged["days_late"] / 30 * assumptions["late_fee_per_month"]).sum())
        elif col == "maverick":
            extra = float(flagged["po_value_inr"].sum() * assumptions["maverick_price_leakage"])
        elif col == "duplicate_payment":
            extra = float(flagged.loc[~flagged["duplicate_reversed"], "po_value_inr"].sum())
        rows.append({"defect": col, "label": label, "occurrences": len(flagged),
                     "handling_cost_inr": handling, "direct_cost_inr": extra,
                     "total_cost_inr": handling + extra})
    out = pd.DataFrame(rows).sort_values("total_cost_inr", ascending=False).reset_index(drop=True)
    total = out["total_cost_inr"].sum()
    out["cumulative_share"] = out["total_cost_inr"].cumsum() / total if total else 0.0
    return out


def missed_discounts(cases: pd.DataFrame, assumptions: dict = ASSUMPTIONS) -> float:
    missed = cases["discount_eligible"] & ~cases["discount_captured"]
    return float(cases.loc[missed, "po_value_inr"].sum() * assumptions["early_payment_discount"])


def vendor_pareto(cases: pd.DataFrame, top: int = 10) -> pd.DataFrame:
    """Vendors ranked by number of three-way-match exceptions."""
    g = cases.groupby("vendor").agg(cases=("match_exception", "size"), exceptions=("match_exception", "sum"))
    g["exception_rate"] = g["exceptions"] / g["cases"]
    g = g.sort_values("exceptions", ascending=False)
    total = g["exceptions"].sum()
    g["cumulative_share"] = g["exceptions"].cumsum() / total if total else 0.0
    return g.head(top).reset_index()


def high_exception_vendors(cases: pd.DataFrame, factor: float = 2.0, min_cases: int = 30) -> pd.DataFrame:
    """Vendors whose match-exception rate is at least `factor` x the overall rate."""
    overall = cases["match_exception"].mean()
    g = cases.groupby("vendor").agg(cases=("match_exception", "size"), exceptions=("match_exception", "sum"))
    g["exception_rate"] = g["exceptions"] / g["cases"]
    g["rate_vs_average"] = g["exception_rate"] / overall if overall else 0.0
    g["share_of_exceptions"] = g["exceptions"] / cases["match_exception"].sum() if overall else 0.0
    sel = g[(g["cases"] >= min_cases) & (g["exception_rate"] >= factor * overall)]
    return sel.sort_values("exceptions", ascending=False).reset_index()


def control_chart(cases: pd.DataFrame, metric: str = "cycle_days") -> pd.DataFrame:
    """Individuals (I-MR) control chart of the weekly median of `metric`."""
    weekly = cases.groupby("week")[metric].median().sort_index()
    weekly = weekly[weekly.index <= 50]  # drop incomplete trailing weeks
    out = weekly.rename("value").reset_index()
    if len(out) < 2:
        out["center"] = out["value"]
        out["ucl"] = out["value"]
        out["lcl"] = out["value"]
        out["out_of_control"] = False
        return out
    # Classic I-MR limits: sigma estimated from the average moving range (MR-bar / d2).
    mr = out["value"].diff().abs()
    center = out["value"].mean()
    sigma = mr.mean() / 1.128
    out["center"] = center
    out["ucl"] = center + 3 * sigma
    out["lcl"] = max(center - 3 * sigma, 0.0)
    out["out_of_control"] = (out["value"] > out["ucl"]) | (out["value"] < out["lcl"])
    return out


def plant_comparison(cases: pd.DataFrame, log: pd.DataFrame) -> pd.DataFrame:
    """Per-plant cycle time and PO-approval waiting time."""
    po = log[log.activity == "Create Purchase Order"].groupby("case_id")["timestamp"].min()
    ap = log[log.activity == "Approve Purchase Order"].groupby("case_id")["timestamp"].min()
    wait = ((ap - po).dropna().dt.total_seconds() / 86400).rename("po_approval_wait_days")
    c = cases.join(wait)
    out = c.groupby("plant").agg(
        cases=("cycle_days", "size"),
        median_cycle_days=("cycle_days", "median"),
        median_po_approval_wait_days=("po_approval_wait_days", "median"),
        touchless_rate=("touchless", "mean"),
        exception_rate=("match_exception", "mean"),
    )
    return out.sort_values("median_po_approval_wait_days", ascending=False).reset_index()


def lean_waste(dfg: pd.DataFrame) -> dict:
    """Split total waiting time on the process map into Lean waste categories."""
    def wait(sources: set[str] | None = None, targets: set[str] | None = None) -> float:
        m = pd.Series(True, index=dfg.index)
        if sources:
            m &= dfg["source"].isin(sources)
        if targets:
            m &= dfg["target"].isin(targets)
        return float(dfg.loc[m, "total_wait_days"].sum())

    approvals = {"Approve Purchase Requisition", "Approve Purchase Order", "Approve Invoice"}
    rework = {"Reject Purchase Requisition", "Change PO Price", "Change PO Quantity",
              "Resolve Match Exception", "Reverse Payment"}
    return {
        "Waiting for approvals": wait(targets=approvals),
        "Rework & corrections": wait(targets=rework),
        "Supplier lead time": wait(targets={"Receive Goods"}),
        "Payment-term float": wait(targets={"Pay Invoice"}),
    }

