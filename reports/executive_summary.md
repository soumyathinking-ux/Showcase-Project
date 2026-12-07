# Procure-to-Pay Process Excellence Diagnostic: Executive Summary

**Client:** Kestrel Components Pvt. Ltd. (fictional) · **Scope:** 6,000 purchase orders, ₹254.08 Cr spend, 5 plants, Jan 2025 – Dec 2025 · **Method:** process mining + Lean Six Sigma

> All figures are generated from a synthetic event log by `python run_pipeline.py`; re-running reproduces them exactly.

## The answer first

P2P at Kestrel works, but it is slow, manual and leaking cash. Only **31%** of POs flow through without human intervention, the process runs at **2.9σ** (87,583 DPMO), and only **27%** of cases follow the designed process. We identified **seven initiatives worth ₹2.37 Cr a year** (0.93% of spend). The two quick wins below can be live within 30 days and deliver most of that value.

## Baseline

| KPI | Baseline | Indicative target |
|---|---|---|
| Median cycle time (requisition → ready to pay) | 15.1 days (P90 26.8) | < 10 days |
| Touchless rate | 31% | > 60% |
| First-pass yield | 62% | > 85% |
| Three-way-match exception rate | 12.7% | < 5% |
| Maverick buying (PO after invoice) | 7.8% | < 2% |
| On-time payment | 91.7% | > 98% |
| 2/10 discount capture | 38% | > 90% |
| Process cycle efficiency | 0.47% | n/a (shows waiting dominates) |
| Sigma level | 2.86σ | 4σ+ |

## Key findings

1. **The process has many versions.** The designed happy path covers only 27% of cases; the top 5 variants together cover 64%, and the rest is a long tail of rework and workarounds.
2. **Approvals are the main internal bottleneck.** The longest internal waits are *Approve Purchase Requisition → Create Purchase Order* (6,187 days in total, median 21 h); *Create Purchase Order → Approve Purchase Order* (6,186 days in total, median 32 h); *Match Exception → Resolve Match Exception* (5,024 days in total, median 150 h). PO approval takes **3.5 days at Pune** vs 0.8 days at Gurugram, which points to approver capacity rather than policy.
3. **Most of the cost of poor quality comes from two defects.** Maverick buying (PO after invoice) and duplicate payment make up 76% of the ₹1.13 Cr annual cost of poor quality. Duplicate payments are rare (24 cases) but expensive.
4. **A handful of vendors drive a disproportionate share of rework.** 4 vendors (Crescent Polymers, Pinnacle Cartons, Falcon Alloys, Lotus Castings) have exception rates of 32%–52% against a 12.7% average (2.6–4.1×). They generate 27% of all exceptions, which points to price-master and contract hygiene, not AP performance.
5. **Cash is left on the table.** Only 38% of invoices on 2/10 terms are paid inside the discount window, which costs ₹1.77 Cr a year.
6. **Control gaps.** PO raised before goods & invoice (no maverick buying): 467 violations; High-value PO (>₹2.5L) approved: 70 violations; PO price not edited after invoice receipt: 187 violations; Invoice paid exactly once: 24 violations; Paid within agreed terms: 500 violations.
7. **Special-cause variation.** The I-MR control chart flags weeks 40, 41, 42, 43 above the upper control limit, matching the ERP upgrade window. That is a change-management lesson for the roll-out of the improvements below.

## Recommended initiatives

| # | Initiative | What changes | Owner | Effort (1–5) | Priority | Wave | Annual value |
|---|---|---|---|---|---|---|---|
| 1 | Fast-track 2/10 discount invoices | Prioritise touchless invoices on discount terms in the daily payment run | Finance / AP | 2 | Quick win | 0-30 days | ₹1.42 Cr |
| 2 | Duplicate-payment control | Pre-payment duplicate check (vendor + amount + invoice no.) | Finance / AP | 1 | Quick win | 0-30 days | ₹35.9 L |
| 3 | Guided buying & 'No PO, No Pay' | Catalogues for MRO / IT, policy enforcement, buyer coaching | Procurement | 4 | Strategic bet | 61-90 days | ₹34.5 L |
| 4 | Payment control tower | Due-date alerts and exception ageing dashboard for AP leads | Finance / AP | 2 | Quick win | 0-30 days | ₹9.9 L |
| 5 | PO approval redesign | Delegation of authority, 2-day SLA, mobile approvals (≈1.0 days saved per approved PO) | Operations | 3 | Plan later | 31-60 days | ₹6.1 L |
| 6 | Fix high-exception vendors | Sync price master and contracts for the 4 vendors with ≥2× average exception rate; vendor scorecards | Procurement | 3 | Plan later | 31-60 days | ₹5.5 L |
| 7 | RPA for PO changes & rework | Bot syncs ERP price changes and resubmits corrected requisitions | GBS / Automation | 2 | Fill-in | 0-30 days | ₹3.0 L |
| | **Total** | | | | | | **₹2.37 Cr** |

## 90-day roadmap

- **0-30 days** (₹1.91 Cr/yr): Fast-track 2/10 discount invoices; Duplicate-payment control; Payment control tower; RPA for PO changes & rework
- **31-60 days** (₹11.7 L/yr): PO approval redesign; Fix high-exception vendors
- **61-90 days** (₹34.5 L/yr): Guided buying & 'No PO, No Pay'

## Governance & sustainment

- **Control plan:** weekly I-MR chart on cycle time and a p-chart on match-exception rate, reviewed in the P2P operations review; out-of-control signals trigger a root-cause (5-Whys / fishbone) huddle.
- **KPI ownership:** touchless rate (GBS lead), discount capture and on-time payment (AP lead), maverick rate (Category managers), PO approval SLA (Plant heads).
- **Process mining as a service:** refresh the event log monthly so the variant and conformance views become an always-on control tower, not a one-off study.

## Method & assumptions

Process discovery (directly-follows graph, variant analysis), rule-based conformance checking, Lean waiting-time decomposition and process cycle efficiency, Six Sigma DPMO / sigma level (six defect opportunities per case, 1.5σ shift), I-MR control chart, Pareto analysis, and value/effort prioritisation. Cost assumptions are in `p2p_excellence/lean_six_sigma.py` (`ASSUMPTIONS`) and capture rates in `p2p_excellence/value_case.py`.
