"""Process mining on a P2P event log: cases, variants, process map, conformance."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .generate import INVOICE_APPROVAL_THRESHOLD, PAYMENT_TERMS, PO_APPROVAL_THRESHOLD

CASE_ATTRIBUTES = ["plant", "category", "vendor", "po_value_inr", "payment_terms"]

# Reference ("happy path") model, used for conformance checking.
HAPPY_PATH = (
    "Create Purchase Requisition",
    "Approve Purchase Requisition",
    "Create Purchase Order",
    "Send Purchase Order",
    "Receive Goods",
    "Receive Invoice",
    "Three-Way Match OK",
    "Pay Invoice",
)

# Standard touch (hands-on) minutes per activity, from a time-and-motion baseline.
# Used for process cycle efficiency (value-adding time vs. total lead time).
TOUCH_MINUTES = {
    "Create Purchase Requisition": 15,
    "Reject Purchase Requisition": 10,
    "Approve Purchase Requisition": 5,
    "Create Purchase Order": 20,
    "Approve Purchase Order": 10,
    "Send Purchase Order": 5,
    "Change PO Price": 25,
    "Change PO Quantity": 20,
    "Receive Goods": 30,
    "Receive Invoice": 10,
    "Three-Way Match OK": 0,
    "Match Exception": 0,
    "Resolve Match Exception": 60,
    "Approve Invoice": 10,
    "Pay Invoice": 5,
    "Reverse Payment": 120,
}


def load_event_log(path: str | Path) -> pd.DataFrame:
    log = pd.read_csv(path, parse_dates=["timestamp"])
    return log.sort_values(["case_id", "timestamp"], kind="stable").reset_index(drop=True)


def build_case_table(log: pd.DataFrame) -> pd.DataFrame:
    """One row per case with cycle time, variant and defect flags."""
    g = log.groupby("case_id", sort=False)
    cases = g[CASE_ATTRIBUTES].first()
    cases["start"] = g["timestamp"].min()
    cases["end"] = g["timestamp"].max()
    cases["n_events"] = g.size()
    cases["variant"] = g["activity"].agg(" → ".join)

    def ts_of(activity: str) -> pd.Series:
        return log[log.activity == activity].groupby("case_id")["timestamp"].min()

    def count_of(activity: str) -> pd.Series:
        return log[log.activity == activity].groupby("case_id").size().reindex(cases.index, fill_value=0)

    invoice_ts = ts_of("Receive Invoice")
    pay_ts = ts_of("Pay Invoice")
    po_ts = ts_of("Create Purchase Order")
    pr_ts = ts_of("Create Purchase Requisition")
    gr_ts = ts_of("Receive Goods")

    ready_ts = (
        log[log.activity.isin(["Three-Way Match OK", "Resolve Match Exception", "Approve Invoice"])]
        .groupby("case_id")["timestamp"].max()
    )

    cases["invoice_received"] = invoice_ts
    cases["ready_to_pay"] = ready_ts
    cases["first_payment"] = pay_ts
    # Controllable cycle time: first event until the invoice is cleared for payment.
    # (The wait from "ready to pay" to payment is planned payment-term float, not waste.)
    cases["cycle_days"] = (cases["ready_to_pay"] - cases["start"]).dt.total_seconds() / 86400
    cases["end_to_end_days"] = (cases["first_payment"] - cases["start"]).dt.total_seconds() / 86400
    cases["invoice_to_pay_days"] = (cases["first_payment"] - cases["invoice_received"]).dt.total_seconds() / 86400

    term_days = cases["payment_terms"].map(PAYMENT_TERMS)
    cases["days_late"] = (cases["invoice_to_pay_days"] - term_days).clip(lower=0)

    # Defect / waste flags (each is one Six Sigma defect opportunity).
    cases["pr_rework"] = count_of("Reject Purchase Requisition") > 0
    cases["po_change"] = (count_of("Change PO Price") + count_of("Change PO Quantity")) > 0
    cases["maverick"] = po_ts.reindex(cases.index) > invoice_ts.reindex(cases.index)
    cases["no_requisition"] = pr_ts.reindex(cases.index).isna()
    cases["match_exception"] = count_of("Match Exception") > 0
    cases["late_payment"] = cases["days_late"] > 0
    cases["duplicate_payment"] = count_of("Pay Invoice") > 1
    cases["duplicate_reversed"] = count_of("Reverse Payment") > 0
    cases["manual_invoice_approval"] = count_of("Approve Invoice") > 0
    cases["po_approval"] = count_of("Approve Purchase Order") > 0
    cases["goods_before_po"] = gr_ts.reindex(cases.index) < po_ts.reindex(cases.index)
    price_ts = log[log.activity == "Change PO Price"].groupby("case_id")["timestamp"].max()
    cases["price_change_after_invoice"] = (price_ts.reindex(cases.index) > invoice_ts.reindex(cases.index)).fillna(False)

    cases["discount_eligible"] = cases["payment_terms"].str.startswith("2/10")
    cases["discount_captured"] = cases["discount_eligible"] & (cases["invoice_to_pay_days"] <= 10)

    defect_cols = list(DEFECT_TYPES)
    cases["n_defects"] = cases[defect_cols].sum(axis=1)
    cases["first_pass"] = cases["n_defects"] == 0
    cases["touchless"] = cases["first_pass"] & ~cases["manual_invoice_approval"] & ~cases["po_approval"]
    cases["happy_path"] = cases["variant"] == " → ".join(HAPPY_PATH)

    touch = log["activity"].map(TOUCH_MINUTES).fillna(0).groupby(log["case_id"]).sum()
    cases["touch_hours"] = touch.reindex(cases.index) / 60
    cases["week"] = cases["start"].dt.isocalendar().week.astype(int)
    cases["month"] = cases["start"].dt.to_period("M").astype(str)
    return cases


# Defect opportunities per case (used for DPMO / sigma level).
DEFECT_TYPES = {
    "pr_rework": "Requisition rejected & resubmitted",
    "po_change": "PO changed after sending",
    "maverick": "Maverick buying (PO after invoice)",
    "match_exception": "Three-way-match exception",
    "late_payment": "Invoice paid late",
    "duplicate_payment": "Duplicate payment",
}


def variants(cases: pd.DataFrame, top: int = 10) -> pd.DataFrame:
    """Most frequent process variants with share and cycle time."""
    v = (
        cases.groupby("variant")
        .agg(cases=("variant", "size"), median_cycle_days=("cycle_days", "median"), happy_path=("happy_path", "first"))
        .sort_values("cases", ascending=False)
    )
    v["share"] = v["cases"] / len(cases)
    v["cumulative_share"] = v["share"].cumsum()
    v["steps"] = v.index.str.count("→") + 1
    return v.head(top).reset_index()


def directly_follows(log: pd.DataFrame) -> pd.DataFrame:
    """Directly-follows graph (process map) with frequency and waiting time per edge.

    Includes artificial ▶ start and ■ end nodes.
    """
    ordered = log[["case_id", "activity", "timestamp"]]
    nxt = ordered.groupby("case_id").shift(-1)
    edges = pd.DataFrame({
        "case_id": ordered["case_id"],
        "source": ordered["activity"],
        "target": nxt["activity"],
        "wait_hours": (nxt["timestamp"] - ordered["timestamp"]).dt.total_seconds() / 3600,
    }).dropna(subset=["target"])

    firsts = ordered.groupby("case_id").head(1)
    lasts = ordered.groupby("case_id").tail(1)
    start_edges = pd.DataFrame({"case_id": firsts["case_id"], "source": "▶ Start", "target": firsts["activity"], "wait_hours": np.nan})
    end_edges = pd.DataFrame({"case_id": lasts["case_id"], "source": lasts["activity"], "target": "■ End", "wait_hours": np.nan})
    all_edges = pd.concat([start_edges, edges, end_edges], ignore_index=True)

    dfg = (
        all_edges.groupby(["source", "target"])
        .agg(frequency=("case_id", "size"), cases=("case_id", "nunique"),
             median_wait_hours=("wait_hours", "median"), mean_wait_hours=("wait_hours", "mean"))
        .reset_index()
        .sort_values("frequency", ascending=False)
    )
    dfg["total_wait_days"] = dfg["mean_wait_hours"].fillna(0) * dfg["frequency"] / 24
    return dfg.reset_index(drop=True)


def activity_stats(log: pd.DataFrame) -> pd.DataFrame:
    stats = log.groupby("activity").agg(frequency=("case_id", "size"), cases=("case_id", "nunique"))
    return stats.sort_values("frequency", ascending=False).reset_index()


# Waits that are external (supplier lead time) or planned (payment-term float):
# shown on the process map, but not treated as internal bottlenecks.
EXTERNAL_TARGETS = {"Receive Goods", "Receive Invoice", "Pay Invoice", "■ End"}


def bottlenecks(dfg: pd.DataFrame, top: int = 8) -> pd.DataFrame:
    """Internal transitions that consume the most total waiting time across all cases."""
    real = dfg[~dfg["source"].str.startswith("▶") & ~dfg["target"].isin(EXTERNAL_TARGETS)]
    return real.sort_values("total_wait_days", ascending=False).head(top).reset_index(drop=True)


def conformance(cases: pd.DataFrame) -> pd.DataFrame:
    """Rule-based conformance check against P2P control requirements."""
    high_value_po = cases["po_value_inr"] > PO_APPROVAL_THRESHOLD
    high_value_inv = cases["po_value_inr"] > INVOICE_APPROVAL_THRESHOLD
    rules = {
        "PO raised before goods & invoice (no maverick buying)": ~cases["maverick"] & ~cases["goods_before_po"],
        "High-value PO (>₹2.5L) approved": ~high_value_po | cases["po_approval"],
        "PO price not edited after invoice receipt": ~cases["price_change_after_invoice"],
        "High-value invoice (>₹2L) approved": ~high_value_inv | cases["manual_invoice_approval"],
        "Invoice paid exactly once": ~cases["duplicate_payment"],
        "Paid within agreed terms": ~cases["late_payment"],
    }
    out = pd.DataFrame({
        "rule": list(rules),
        "violations": [int((~ok).sum()) for ok in rules.values()],
    })
    out["violation_rate"] = out["violations"] / len(cases) if len(cases) else 0.0
    out["fitness"] = 1 - out["violation_rate"]
    return out
