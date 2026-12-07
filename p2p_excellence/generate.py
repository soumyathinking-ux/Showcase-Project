"""Synthetic Procure-to-Pay event log generator.

Creates a realistic, reproducible P2P event log for a fictional Indian
manufacturer ("Kestrel Components Pvt. Ltd.") with known process problems
deliberately built in, so the diagnostic has real signal to find:

* Purchase-order approval bottleneck at one plant (Pune)
* Maverick buying (goods and invoice arrive before the PO exists), mostly in
  MRO and IT & Services
* PO price/quantity changes after the PO is sent (rework)
* Three-way-match exceptions, concentrated in a handful of "problem" vendors
* Late payments and missed 2/10 early-payment discounts
* A small number of duplicate payments
* A temporary process shift (ERP upgrade, weeks 40-43) for control charts

The output follows the standard event-log layout (case id, activity, timestamp)
used by process-mining tools such as Celonis, Signavio and pm4py.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

SEED = 42
N_CASES = 6000
YEAR_START = datetime(2025, 1, 1)

PLANTS = {  # plant: (share of cases, PO-approval wait multiplier)
    "Pune": (0.30, 4.0),
    "Chennai": (0.25, 1.0),
    "Vadodara": (0.20, 1.2),
    "Gurugram": (0.15, 0.9),
    "Kolkata": (0.10, 1.5),
}

CATEGORIES = {  # category: (share, median PO value INR, maverick prob, price-change prob)
    "Raw Materials": (0.35, 650_000, 0.02, 0.18),
    "Packaging": (0.15, 180_000, 0.03, 0.10),
    "MRO": (0.20, 45_000, 0.20, 0.05),
    "IT & Services": (0.12, 220_000, 0.16, 0.06),
    "Logistics": (0.18, 120_000, 0.05, 0.08),
}

PAYMENT_TERMS = {"Net 30": 30, "Net 45": 45, "Net 60": 60, "2/10 Net 45": 45}

PO_APPROVAL_THRESHOLD = 250_000  # INR: POs above this need manager approval
INVOICE_APPROVAL_THRESHOLD = 200_000  # INR: invoices above this need manual sign-off
ERP_UPGRADE_WEEKS = range(40, 44)  # ISO weeks with degraded performance

ACTIVITIES = [
    "Create Purchase Requisition",
    "Reject Purchase Requisition",
    "Approve Purchase Requisition",
    "Create Purchase Order",
    "Approve Purchase Order",
    "Send Purchase Order",
    "Change PO Price",
    "Change PO Quantity",
    "Receive Goods",
    "Receive Invoice",
    "Three-Way Match OK",
    "Match Exception",
    "Resolve Match Exception",
    "Approve Invoice",
    "Pay Invoice",
    "Reverse Payment",
]


@dataclass
class Vendor:
    name: str
    category: str
    terms: str
    exception_rate: float


def _make_vendors(rng: np.random.Generator) -> list[Vendor]:
    prefixes = [
        "Apex", "Bharat", "Crescent", "Delta", "Everest", "Falcon", "Ganga",
        "Horizon", "Indus", "Jupiter", "Kaveri", "Lotus", "Meridian", "Nova",
        "Orion", "Pinnacle", "Quantum", "Rajdhani", "Sahyadri", "Trident",
        "Unity", "Vertex", "Western", "Zenith",
    ]
    suffixes = {
        "Raw Materials": ["Metals", "Alloys", "Polymers", "Castings"],
        "Packaging": ["Packaging", "Cartons"],
        "MRO": ["Industrial Supplies", "Tools"],
        "IT & Services": ["Infotech", "Consulting"],
        "Logistics": ["Logistics", "Freight"],
    }
    vendors: list[Vendor] = []
    idx = 0
    per_category = {"Raw Materials": 12, "Packaging": 6, "MRO": 8, "IT & Services": 6, "Logistics": 8}
    for cat, n in per_category.items():
        for i in range(n):
            name = f"{prefixes[idx % len(prefixes)]} {suffixes[cat][i % len(suffixes[cat])]}"
            if any(v.name == name for v in vendors):
                name += f" {i + 1}"
            idx += 1
            terms = rng.choice(list(PAYMENT_TERMS), p=[0.30, 0.30, 0.15, 0.25])
            # A few vendors with poor master data / pricing discipline drive most exceptions.
            exception_rate = float(rng.choice([0.06, 0.08, 0.10, 0.40], p=[0.35, 0.30, 0.20, 0.15]))
            vendors.append(Vendor(name, cat, str(terms), exception_rate))
    return vendors


def _hours(rng: np.random.Generator, median_hours: float, sigma: float = 0.6) -> float:
    """Lognormal waiting time with the given median (hours)."""
    return float(median_hours * np.exp(rng.normal(0.0, sigma)))


def generate_event_log(n_cases: int = N_CASES, seed: int = SEED) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    vendors = _make_vendors(rng)
    vendors_by_cat: dict[str, list[Vendor]] = {}
    for v in vendors:
        vendors_by_cat.setdefault(v.category, []).append(v)

    plant_names = list(PLANTS)
    plant_p = [PLANTS[p][0] for p in plant_names]
    cat_names = list(CATEGORIES)
    cat_p = [CATEGORIES[c][0] for c in cat_names]

    rows: list[tuple] = []
    for n in range(n_cases):
        case_id = f"P2P-{n + 1:05d}"
        plant = str(rng.choice(plant_names, p=plant_p))
        category = str(rng.choice(cat_names, p=cat_p))
        _, median_value, p_maverick, p_price_change = CATEGORIES[category]
        pool = vendors_by_cat[category]
        # Larger vendors get more volume (Zipf-like weights).
        weights = 1.0 / np.arange(1, len(pool) + 1)
        vendor = pool[int(rng.choice(len(pool), p=weights / weights.sum()))]
        po_value = round(float(median_value * np.exp(rng.normal(0.0, 0.8))), -2)

        start = YEAR_START + timedelta(
            days=int(rng.integers(0, 350)), hours=int(rng.integers(9, 18)), minutes=int(rng.integers(0, 60))
        )
        shift = 2.6 if start.isocalendar().week in ERP_UPGRADE_WEEKS else 1.0
        approval_mult = PLANTS[plant][1]

        t = start
        events: list[tuple[str, datetime, str]] = []

        def add(activity: str, wait_hours: float, resource: str) -> None:
            nonlocal t
            t = t + timedelta(hours=wait_hours)
            events.append((activity, t, resource))

        buyer = f"Buyer_{plant[:3].upper()}_{int(rng.integers(1, 5)):02d}"
        ap_clerk = f"AP_Clerk_{int(rng.integers(1, 9)):02d}"
        maverick = rng.random() < p_maverick

        if maverick:
            # Goods ordered informally; PO raised after the invoice arrives.
            add("Receive Goods", 0, f"Stores_{plant[:3].upper()}")
            add("Receive Invoice", _hours(rng, 30), ap_clerk)
            add("Create Purchase Order", _hours(rng, 70, 0.7), buyer)
            if po_value > PO_APPROVAL_THRESHOLD:
                add("Approve Purchase Order", _hours(rng, 20 * approval_mult, 0.7) * shift, f"Manager_{plant[:3].upper()}")
        else:
            add("Create Purchase Requisition", 0, f"Requester_{plant[:3].upper()}")
            if rng.random() < 0.07:
                add("Reject Purchase Requisition", _hours(rng, 18), f"Manager_{plant[:3].upper()}")
                add("Create Purchase Requisition", _hours(rng, 30), f"Requester_{plant[:3].upper()}")
            add("Approve Purchase Requisition", _hours(rng, 16) * shift, f"Manager_{plant[:3].upper()}")
            add("Create Purchase Order", _hours(rng, 20) * shift, buyer)
            # ~3% of high-value POs bypass approval (control breach for conformance checking).
            if po_value > PO_APPROVAL_THRESHOLD and rng.random() > 0.03:
                add("Approve Purchase Order", _hours(rng, 20 * approval_mult, 0.7) * shift, f"Manager_{plant[:3].upper()}")
            add("Send Purchase Order", _hours(rng, 4), buyer)
            price_changed = rng.random() < p_price_change
            if price_changed:
                add("Change PO Price", _hours(rng, 60), buyer)
            if rng.random() < 0.05:
                add("Change PO Quantity", _hours(rng, 48), buyer)
            lead_time = _hours(rng, 24 * 9, 0.5)
            if rng.random() < 0.15:  # invoice arrives before goods (allowed)
                add("Receive Invoice", lead_time * 0.8, ap_clerk)
                add("Receive Goods", _hours(rng, 40), f"Stores_{plant[:3].upper()}")
            else:
                add("Receive Goods", lead_time, f"Stores_{plant[:3].upper()}")
                add("Receive Invoice", _hours(rng, 36), ap_clerk)

        invoice_time = next(ts for a, ts, _ in events if a == "Receive Invoice")
        price_changed = any(a == "Change PO Price" for a, _, _ in events)
        p_exception = vendor.exception_rate + (0.15 if price_changed else 0.0) + (0.10 if maverick else 0.0)
        exception = rng.random() < min(p_exception, 0.9)

        # Matching happens once both goods and invoice are in.
        if exception:
            add("Match Exception", _hours(rng, 6), "Match_Engine")
            if rng.random() < 0.25:
                # PO price edited to match the invoice: a classic control risk.
                add("Change PO Price", _hours(rng, 30), buyer)
            add("Resolve Match Exception", _hours(rng, 24 * 6, 0.7) * shift, ap_clerk)
            add("Approve Invoice", _hours(rng, 20), f"AP_Supervisor_{int(rng.integers(1, 3)):02d}")
        else:
            add("Three-Way Match OK", _hours(rng, 2, 0.4), "Match_Engine")
            if po_value > INVOICE_APPROVAL_THRESHOLD:
                add("Approve Invoice", _hours(rng, 16), f"AP_Supervisor_{int(rng.integers(1, 3)):02d}")

        # Payment run: pay near the due date; discount invoices paid early only when the
        # invoice clears quickly (touchless) and AP prioritises it.
        term_days = PAYMENT_TERMS[vendor.terms]
        due = invoice_time + timedelta(days=term_days)
        if vendor.terms == "2/10 Net 45" and not exception and rng.random() < 0.45:
            target = invoice_time + timedelta(days=float(rng.uniform(5, 9.5)))
        else:
            target = due - timedelta(days=float(rng.uniform(0, 6)))
        # Payment runs slip: exceptions often miss the run they were scheduled for.
        if rng.random() < (0.35 if exception else 0.04):
            target = due + timedelta(days=float(rng.uniform(2, 20)))
        pay_time = max(target, t + timedelta(hours=_hours(rng, 30)))
        add("Pay Invoice", (pay_time - t).total_seconds() / 3600, "Payment_Run")

        if rng.random() < 0.004:
            add("Pay Invoice", _hours(rng, 24 * 4), "Payment_Run")
            if rng.random() < 0.6:
                add("Reverse Payment", _hours(rng, 24 * 12), ap_clerk)

        for activity, ts, resource in events:
            rows.append((case_id, activity, ts, resource, plant, category, vendor.name, po_value, vendor.terms))

    log = pd.DataFrame(
        rows,
        columns=[
            "case_id", "activity", "timestamp", "resource", "plant",
            "category", "vendor", "po_value_inr", "payment_terms",
        ],
    )
    log["timestamp"] = log["timestamp"].dt.floor("min")
    return log.sort_values(["case_id", "timestamp"], kind="stable").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cases", type=int, default=N_CASES)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--out", type=Path, default=Path("data/p2p_event_log.csv.gz"))
    args = parser.parse_args()
    log = generate_event_log(args.cases, args.seed)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    log.to_csv(args.out, index=False)
    print(f"Wrote {len(log):,} events for {log.case_id.nunique():,} cases to {args.out}")


if __name__ == "__main__":
    main()
