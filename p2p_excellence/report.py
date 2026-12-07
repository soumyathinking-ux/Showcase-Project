"""Generate the consulting-style executive summary (Markdown) from the analysis."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import lean_six_sigma as lss
from . import mining
from .value_case import opportunities


def inr(v: float) -> str:
    if abs(v) >= 1e7:
        return f"₹{v / 1e7:.2f} Cr"
    if abs(v) >= 1e5:
        return f"₹{v / 1e5:.1f} L"
    return f"₹{v:,.0f}"


def pct(v: float, d: int = 0) -> str:
    return f"{v * 100:.{d}f}%"


def build_report(log: pd.DataFrame) -> str:
    cases = mining.build_case_table(log)
    k = lss.kpis(cases)
    dfg = mining.directly_follows(log)
    bn = mining.bottlenecks(dfg, top=3)
    plants = lss.plant_comparison(cases, log)
    defects = lss.defect_costs(cases)
    hv = lss.high_exception_vendors(cases)
    conf = mining.conformance(cases)
    cc = lss.control_chart(cases)
    opps = opportunities(cases, log)
    var = mining.variants(cases, top=5)
    total_value = opps["annual_value_inr"].sum()
    worst, best = plants.iloc[0], plants.iloc[-1]
    ooc = cc.loc[cc["out_of_control"] & (cc["value"] > cc["center"]), "week"].tolist()
    period = f"{cases['start'].min():%b %Y} – {cases['start'].max():%b %Y}"

    lines = [
        "# Procure-to-Pay Process Excellence Diagnostic: Executive Summary",
        "",
        f"**Client:** Kestrel Components Pvt. Ltd. (fictional) · **Scope:** {k['cases']:,} purchase orders, "
        f"{inr(k['spend_inr'])} spend, 5 plants, {period} · **Method:** process mining + Lean Six Sigma",
        "",
        "> All figures are generated from a synthetic event log by `python run_pipeline.py`; re-running reproduces them exactly.",
        "",
        "## The answer first",
        "",
        f"P2P at Kestrel works, but it is slow, manual and leaking cash. Only **{pct(k['touchless_rate'])}** of POs "
        f"flow through without human intervention, the process runs at **{k['sigma_level']:.1f}σ** "
        f"({k['dpmo']:,.0f} DPMO), and only **{pct(k['happy_path_rate'])}** of cases follow the designed process. "
        f"We identified **seven initiatives worth {inr(total_value)} a year** "
        f"({pct(total_value / k['spend_inr'], 2)} of spend). The two quick wins below can be live within 30 days "
        f"and deliver most of that value.",
        "",
        "## Baseline",
        "",
        "| KPI | Baseline | Indicative target |",
        "|---|---|---|",
        f"| Median cycle time (requisition → ready to pay) | {k['median_cycle_days']:.1f} days (P90 {k['p90_cycle_days']:.1f}) | < 10 days |",
        f"| Touchless rate | {pct(k['touchless_rate'])} | > 60% |",
        f"| First-pass yield | {pct(k['first_pass_yield'])} | > 85% |",
        f"| Three-way-match exception rate | {pct(k['match_exception_rate'], 1)} | < 5% |",
        f"| Maverick buying (PO after invoice) | {pct(k['maverick_rate'], 1)} | < 2% |",
        f"| On-time payment | {pct(k['on_time_payment_rate'], 1)} | > 98% |",
        f"| 2/10 discount capture | {pct(k['discount_capture_rate'])} | > 90% |",
        f"| Process cycle efficiency | {pct(k['process_cycle_efficiency'], 2)} | n/a (shows waiting dominates) |",
        f"| Sigma level | {k['sigma_level']:.2f}σ | 4σ+ |",
        "",
        "## Key findings",
        "",
        f"1. **The process has many versions.** The designed happy path covers only {pct(var['share'].iloc[0])} of cases; "
        f"the top 5 variants together cover {pct(var['cumulative_share'].iloc[-1])}, and the rest is a long tail of rework and workarounds.",
        f"2. **Approvals are the main internal bottleneck.** The longest internal waits are "
        + "; ".join(f"*{r.source} → {r.target}* ({r.total_wait_days:,.0f} days in total, median {r.median_wait_hours:.0f} h)" for r in bn.itertuples())
        + f". PO approval takes **{worst.median_po_approval_wait_days:.1f} days at {worst.plant}** vs "
        f"{best.median_po_approval_wait_days:.1f} days at {best.plant}, which points to approver capacity rather than policy.",
        f"3. **Most of the cost of poor quality comes from two defects.** {defects['label'].iloc[0]} and "
        f"{defects['label'].iloc[1].lower()} make up {pct(defects['cumulative_share'].iloc[1])} of the "
        f"{inr(defects['total_cost_inr'].sum())} annual cost of poor quality. Duplicate payments are rare "
        f"({int(defects.set_index('defect').loc['duplicate_payment', 'occurrences'])} cases) but expensive.",
        f"4. **A handful of vendors drive a disproportionate share of rework.** {len(hv)} vendors ({', '.join(hv['vendor'])}) have exception "
        f"rates of {pct(hv['exception_rate'].min())}–{pct(hv['exception_rate'].max())} against a {pct(k['match_exception_rate'], 1)} average "
        f"({hv['rate_vs_average'].min():.1f}–{hv['rate_vs_average'].max():.1f}×). They generate {pct(hv['share_of_exceptions'].sum())} of all "
        "exceptions, which points to price-master and contract hygiene, not AP performance.",
        f"5. **Cash is left on the table.** Only {pct(k['discount_capture_rate'])} of invoices on 2/10 terms are paid "
        f"inside the discount window, which costs {inr(lss.missed_discounts(cases))} a year.",
        "6. **Control gaps.** "
        + "; ".join(f"{r.rule}: {r.violations:,} violations" for r in conf[conf["violations"] > 0].itertuples())
        + ".",
        f"7. **Special-cause variation.** The I-MR control chart flags weeks {', '.join(map(str, ooc))} above the upper control "
        "limit, matching the ERP upgrade window. That is a change-management lesson for the roll-out of the improvements below.",
        "",
        "## Recommended initiatives",
        "",
        "| # | Initiative | What changes | Owner | Effort (1–5) | Priority | Wave | Annual value |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for i, r in enumerate(opps.itertuples(), 1):
        lines.append(f"| {i} | {r.initiative} | {r.description} | {r.owner} | {r.effort} | {r.quadrant} | {r.wave} | {inr(r.annual_value_inr)} |")
    lines += [f"| | **Total** | | | | | | **{inr(total_value)}** |", "", "## 90-day roadmap", ""]
    for wave in ["0-30 days", "31-60 days", "61-90 days"]:
        w = opps[opps["wave"] == wave]
        lines.append(f"- **{wave}** ({inr(w['annual_value_inr'].sum())}/yr): " + "; ".join(w["initiative"]))
    lines += [
        "",
        "## Governance & sustainment",
        "",
        "- **Control plan:** weekly I-MR chart on cycle time and a p-chart on match-exception rate, reviewed in the P2P "
        "operations review; out-of-control signals trigger a root-cause (5-Whys / fishbone) huddle.",
        "- **KPI ownership:** touchless rate (GBS lead), discount capture and on-time payment (AP lead), maverick rate "
        "(Category managers), PO approval SLA (Plant heads).",
        "- **Process mining as a service:** refresh the event log monthly so the variant and conformance views become "
        "an always-on control tower, not a one-off study.",
        "",
        "## Method & assumptions",
        "",
        "Process discovery (directly-follows graph, variant analysis), rule-based conformance checking, Lean waiting-time "
        "decomposition and process cycle efficiency, Six Sigma DPMO / sigma level (six defect opportunities per case, "
        "1.5σ shift), I-MR control chart, Pareto analysis, and value/effort prioritisation. Cost assumptions are in "
        "`p2p_excellence/lean_six_sigma.py` (`ASSUMPTIONS`) and capture rates in `p2p_excellence/value_case.py`.",
        "",
    ]
    return "\n".join(lines)


def write_report(log: pd.DataFrame, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_report(log), encoding="utf-8")
    return out
