# Procure-to-Pay Process Excellence Diagnostic

**Process mining + Lean Six Sigma + a value case, end to end, on a year of Procure-to-Pay data.**

### 🔗 [View the live case study →](https://soumyathinking-ux.github.io/Showcase-Project/)
[Case study](https://soumyathinking-ux.github.io/Showcase-Project/) · [Interactive dashboard](https://soumyathinking-ux.github.io/Showcase-Project/dashboard.html) · [Executive summary](https://soumyathinking-ux.github.io/Showcase-Project/report.html)

**Author:** Soumyadeep Sarkar · [LinkedIn](https://www.linkedin.com/in/soumyadeep-sarkar-b6a784b6/) · Idea and design by me, code written with [Claude Code](https://claude.com/claude-code)

This project re-creates the kind of diagnostic a Process Excellence team runs in the first weeks of a P2P
transformation:
1. Mine the event log to see how the process *really* runs.
2. Measure waste and defects with Lean Six Sigma.
3. Find the root causes.
4. Turn the findings into a prioritised, costed improvement roadmap.

![Dashboard overview](docs/img/overview.png)

| | |
|---|---|
| **Client (fictional)** | Kestrel Components Pvt. Ltd.: Indian manufacturer, 5 plants, 5 spend categories |
| **Scope** | 6,000 purchase orders · 55,000 events · ₹254 Cr spend · Jan–Dec 2025 |
| **Deliverables** | [Case-study website](https://soumyathinking-ux.github.io/Showcase-Project/) · [Interactive dashboard](https://soumyathinking-ux.github.io/Showcase-Project/dashboard.html) · [Executive summary](reports/executive_summary.md) · [Analysis tables](outputs/) |
| **Stack** | Python (pandas, numpy) · static website and HTML/SVG dashboard (no JS libraries) · pytest · GitHub Actions · GitHub Pages |

---

## The answer first

P2P at Kestrel works, but it is **slow, manual and leaking cash**:

| KPI | Baseline | Indicative target |
|---|---|---|
| Touchless rate | **31%** | > 60% |
| First-pass yield | **62%** | > 85% |
| Sigma level | **2.86σ** (87,583 DPMO) | 4σ+ |
| Median cycle time (requisition → ready to pay) | **15.1 days** | < 10 days |
| 2/10 early-payment discount capture | **38%** | > 90% |
| Three-way-match exception rate | **12.7%** | < 5% |

**Seven initiatives worth ₹2.37 Cr a year** were identified. The 0–30-day quick wins deliver ₹1.91 Cr of that.

### What the data shows

1. **The process has many versions.** Only 27% of cases follow the designed happy path.
2. **Approvals are the main internal bottleneck.** PO approval takes **3.5 days at Pune vs 0.8 days at Gurugram**
   (4.4×), which points to approver capacity rather than policy.
3. **Cash is left on the table.** ₹1.77 Cr of 2/10 discounts are missed each year because invoices on discount terms
   are paid on the normal payment run.
4. **Most of the cost of poor quality comes from two defects.** Maverick buying and duplicate payments make up 76% of
   the ₹1.13 Cr cost of poor quality.
5. **Four vendors drive a disproportionate share of rework.** Their match-exception rates are 2.6–4.1× the average,
   which points to price-master hygiene, not AP performance.
6. **Control gaps.** 70 high-value POs bypassed approval, and 187 PO prices were edited *after* the invoice
   arrived (a fraud-risk pattern).
7. **Special-cause variation.** The control chart flags weeks 40–43 (an ERP upgrade) as out of control, which is a
   change-management lesson for rolling out the fixes.

The full consulting write-up is in **[reports/executive_summary.md](reports/executive_summary.md)**.

---

## The dashboard

[Open it live](https://soumyathinking-ux.github.io/Showcase-Project/dashboard.html), or open `docs/dashboard.html` in
any browser: it's one offline file with no server. Filter every view by **plant** and **spend category** with the
buttons (or click a plant's bar), hover any mark for details, click a process variant to trace it on the map, and
build your own scenario in the simulator.

### 1 · Process discovery
A directly-follows process map mined from the log, with edge thickness for frequency and colour for median wait,
plus a variant explorer. Click a variant to trace it on the map.

![Process discovery](docs/img/process-discovery.png)

### 2 · Lean: where time is lost
Internal bottlenecks ranked by total waiting time, PO approval wait by plant, an I-MR control chart on weekly cycle
time, and waiting time split into Lean waste categories with process cycle efficiency.

![Lean analysis](docs/img/lean.png)

### 3 · Six Sigma: quality and compliance
Cost-of-poor-quality Pareto, vendor exception Pareto and rule-based conformance checking against P2P controls.

![Six Sigma analysis](docs/img/six-sigma.png)

### 4 · Business case, what-if simulator and roadmap
A **what-if simulator**: drag a lever (discount capture, vendor fixes, maverick reduction, approval SLA,
automation, staff cost) or pick a Conservative / Base / Ambitious preset. The value case, prioritisation matrix,
90-day roadmap and the before → after sigma level all recalculate live for the plant and category in view.
The simulator uses the same formula as `value_case.py` (a test keeps them in step), and the URL keeps the
filters and scenario, so any view can be shared as a link.

![Business case](docs/img/business-case.png)

---

## Methods used

| Area | Technique | Where |
|---|---|---|
| Process mining | Event-log preparation, directly-follows graph, variant analysis, conformance checking | `p2p_excellence/mining.py` |
| Lean | Waiting-time / bottleneck analysis, waste categorisation, process cycle efficiency (touch time ÷ lead time) | `mining.py`, `lean_six_sigma.py` |
| Six Sigma | Defect opportunities, DPMO, sigma level (1.5σ shift), first-pass yield, Pareto analysis | `lean_six_sigma.py` |
| Statistical process control | Individuals / moving-range (I-MR) control chart with ±3σ limits | `lean_six_sigma.py` |
| Root cause | Plant, vendor and category comparisons that separate capacity, master-data and policy causes | `lean_six_sigma.py` |
| Value case | Cost of poor quality, opportunity sizing, value/effort prioritisation, roadmap waves | `value_case.py` |
| Storytelling | Answer-first executive summary, KPI baseline vs. target, governance and control plan | `report.py` |

---

## Run it

```bash
pip install -r requirements.txt
python run_pipeline.py            # analysis → outputs/, website in docs/, reports/executive_summary.md
pytest -q                         # 22 tests
```

**Use your own data:** any event log with `case_id, activity, timestamp` (plus `plant, category, vendor,
po_value_inr, payment_terms`) works, for example an SAP or Oracle P2P extract or a Celonis or Signavio export:

```bash
python run_pipeline.py --log path/to/your_event_log.csv
```

**Change the assumptions:** costs and rates are in one place, `ASSUMPTIONS` in
[`p2p_excellence/lean_six_sigma.py`](p2p_excellence/lean_six_sigma.py). Re-run the pipeline to update the whole case.

## Project structure

```
├── run_pipeline.py                 # one command: data → analysis → website → report
├── p2p_excellence/
│   ├── generate.py                 # synthetic P2P event-log generator (seeded, reproducible)
│   ├── mining.py                   # case table, variants, process map, bottlenecks, conformance
│   ├── lean_six_sigma.py           # KPIs, DPMO/sigma, Pareto, control chart, plant/vendor analysis
│   ├── value_case.py               # opportunity sizing, prioritisation, roadmap waves
│   ├── report.py                   # executive summary (Markdown)
│   ├── dashboard.py                # pre-computes every filter combination → JSON
│   ├── site.py                     # builds the case-study website (home, dashboard, report)
│   └── templates/                  # site and dashboard templates (vanilla HTML/CSS/JS + SVG)
├── data/p2p_event_log.csv.gz       # 55k-event synthetic log
├── docs/                           # generated website, served by GitHub Pages
├── reports/executive_summary.md    # generated consulting write-up
├── outputs/*.csv                   # generated analysis tables
└── tests/                          # unit tests + "does the diagnostic find the planted problems" tests
```

## About the data

The event log is **synthetic** and generated by [`generate.py`](p2p_excellence/generate.py) with a fixed seed, so
every number above can be reproduced. Realistic P2P problems are built in: an approval bottleneck at one plant,
maverick buying concentrated in MRO and IT, vendors with poor price-master data, PO changes after sending,
payment-run slippage, duplicate payments, approval bypasses and an ERP-upgrade disruption. The tests check that the
diagnostic **finds these problems without being told where they are**, which is how you validate an analytics
method before using it on client data.

Cost assumptions (loaded staff cost, handling minutes per defect, late-payment interest, maverick price leakage) are
illustrative and listed on the dashboard and in the code.

## Next steps (how this would scale on a real engagement)

- Connect to an ERP extract (SAP tables EBAN/EKKO/EKPO/EKBE/RBKP/BSAK, or the equivalent) and refresh monthly,
  turning the one-off study into a P2P control tower.
- Add root-cause ML (e.g. a decision tree on exception drivers) and a simulation of the to-be process.
- Track the improvement wave with before/after control charts and a benefits-realisation tracker.

## How I built this

I came up with this diagnostic and designed how it works. [Claude Code](https://claude.com/claude-code), Anthropic's AI coding agent, wrote the code from my instructions.

- **My part:** the idea, the consulting approach (mine the process, measure it with Lean Six Sigma, find the root causes, cost the fixes), the KPIs and targets, and how the findings are told to an executive audience.
- **Claude Code's part:** the Python pipeline, the 22 automated tests, the CI workflow, the website and the interactive dashboard, built to that design.

**What this shows:** process excellence and Lean Six Sigma thinking, process mining, KPI design and business-case building, and taking an idea all the way to a tested, published product by directing an AI agent.

This is how I like to work: turn an idea into a clear specification, then steer an AI agent through each iteration until the result does what I need. It is the same approach I bring to enterprise automation.

## Author

**Soumyadeep Sarkar**: [Connect on LinkedIn](https://www.linkedin.com/in/soumyadeep-sarkar-b6a784b6/)

Built as a showcase of process excellence work: process mining, Lean Six Sigma and turning analysis into a costed
improvement roadmap.
