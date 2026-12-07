"""Run the full diagnostic: data → process mining → Lean Six Sigma → value case → outputs.

Usage:
    python run_pipeline.py              # use data/p2p_event_log.csv.gz (generate if missing)
    python run_pipeline.py --regenerate # rebuild the synthetic event log first
    python run_pipeline.py --log my_erp_extract.csv   # analyse your own event log
"""

from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from p2p_excellence import lean_six_sigma as lss
from p2p_excellence import mining
from p2p_excellence.dashboard import build_payload, render
from p2p_excellence.generate import generate_event_log
from p2p_excellence.report import write_report
from p2p_excellence.value_case import opportunities

ROOT = Path(__file__).parent
DEFAULT_LOG = ROOT / "data" / "p2p_event_log.csv.gz"


def main() -> None:
    parser = argparse.ArgumentParser(description="P2P Process Excellence Diagnostic")
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG, help="event log CSV (case_id, activity, timestamp, ...)")
    parser.add_argument("--regenerate", action="store_true", help="regenerate the synthetic event log")
    args = parser.parse_args()

    if args.regenerate or not args.log.exists():
        args.log.parent.mkdir(parents=True, exist_ok=True)
        generate_event_log().to_csv(args.log, index=False)
        print(f"Generated synthetic event log → {args.log}")

    log = mining.load_event_log(args.log)
    cases = mining.build_case_table(log)
    dfg = mining.directly_follows(log)
    print(f"Loaded {len(log):,} events · {len(cases):,} cases")

    out = ROOT / "outputs"
    out.mkdir(exist_ok=True)
    tables = {
        "kpis.csv": pd.DataFrame([lss.kpis(cases)]),
        "variants.csv": mining.variants(cases, top=25),
        "process_map_edges.csv": dfg,
        "bottlenecks.csv": mining.bottlenecks(dfg, top=15),
        "conformance.csv": mining.conformance(cases),
        "cost_of_poor_quality.csv": lss.defect_costs(cases),
        "vendor_exceptions.csv": lss.vendor_pareto(cases, top=25),
        "control_chart.csv": lss.control_chart(cases),
        "plant_comparison.csv": lss.plant_comparison(cases, log),
        "value_case.csv": opportunities(cases, log),
    }
    for name, df in tables.items():
        df.to_csv(out / name, index=False)
    print(f"Wrote {len(tables)} analysis tables → {out}/")

    dash = render(build_payload(log), ROOT / "docs" / "index.html")
    print(f"Wrote interactive dashboard → {dash}")
    rep = write_report(log, ROOT / "reports" / "executive_summary.md")
    print(f"Wrote executive summary → {rep}")

    k = lss.kpis(cases)
    print(f"\nTouchless {k['touchless_rate']:.0%} · sigma {k['sigma_level']:.2f} · "
          f"median cycle {k['median_cycle_days']:.1f} d · value case ₹{tables['value_case.csv']['annual_value_inr'].sum() / 1e7:.2f} Cr/yr")


if __name__ == "__main__":
    main()
