"""Build the interactive, self-contained HTML dashboard.

Every Plant x Category filter combination is pre-computed with the same tested
analysis functions, then embedded as JSON in a single HTML file (no server,
no CDN), so it can be opened locally or hosted on GitHub Pages.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from . import lean_six_sigma as lss
from . import mining
from .value_case import opportunities

TEMPLATE = Path(__file__).parent / "templates" / "dashboard.html"
ALL = "All"


def _clean(obj):
    """Round floats and replace NaN so the payload is compact, valid JSON."""
    if isinstance(obj, float):
        return None if math.isnan(obj) or math.isinf(obj) else round(obj, 4)
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if hasattr(obj, "item"):  # numpy scalar
        return _clean(obj.item())
    return obj


def _records(df: pd.DataFrame) -> list[dict]:
    return _clean(df.to_dict(orient="records"))


def slice_payload(log: pd.DataFrame, cases: pd.DataFrame) -> dict:
    dfg = mining.directly_follows(log)
    acts = mining.activity_stats(log)
    v = mining.variants(cases, top=8)
    v["path"] = v["variant"].str.split(" → ")
    return {
        "kpis": _clean(lss.kpis(cases)),
        "activities": _records(acts),
        "edges": _records(dfg[["source", "target", "frequency", "cases", "median_wait_hours"]]),
        "variants": _records(v[["path", "cases", "share", "median_cycle_days", "happy_path"]]),
        "bottlenecks": _records(mining.bottlenecks(dfg, top=8)[["source", "target", "frequency", "median_wait_hours", "total_wait_days"]]),
        "conformance": _records(mining.conformance(cases)),
        "defects": _records(lss.defect_costs(cases)),
        "vendors": _records(lss.vendor_pareto(cases, top=8)),
        "problem_vendors": _records(lss.high_exception_vendors(cases)),
        "control": _records(lss.control_chart(cases)),
        "plants": _records(lss.plant_comparison(cases, log)),
        "waste": _clean(lss.lean_waste(dfg)),
        "missed_discounts_inr": _clean(lss.missed_discounts(cases)),
        "opportunities": _records(opportunities(cases, log)),
    }


def build_payload(log: pd.DataFrame) -> dict:
    cases = mining.build_case_table(log)
    plants = sorted(cases["plant"].unique())
    categories = sorted(cases["category"].unique())
    slices = {}
    for plant in [ALL, *plants]:
        for cat in [ALL, *categories]:
            sel = cases
            if plant != ALL:
                sel = sel[sel["plant"] == plant]
            if cat != ALL:
                sel = sel[sel["category"] == cat]
            sub_log = log[log["case_id"].isin(sel.index)]
            slices[f"{plant}|{cat}"] = slice_payload(sub_log, sel)
    return {
        "meta": {
            "company": "Kestrel Components Pvt. Ltd. (fictional)",
            "period": f"{cases['start'].min():%d %b %Y} – {cases['start'].max():%d %b %Y}",
            "plants": plants,
            "categories": categories,
            "assumptions": _clean(lss.ASSUMPTIONS),
        },
        "slices": slices,
    }


def render(payload: dict, out: Path) -> Path:
    html = TEMPLATE.read_text(encoding="utf-8")
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    html = html.replace("/*__DATA__*/null", data)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out
