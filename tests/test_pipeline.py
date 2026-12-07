import json
import math

import pandas as pd
import pytest

from p2p_excellence import lean_six_sigma as lss
from p2p_excellence import mining
from p2p_excellence.dashboard import build_payload, render
from p2p_excellence.generate import generate_event_log
from p2p_excellence.report import build_report
from p2p_excellence.value_case import opportunities

ATTRS = {"plant": "Pune", "category": "MRO", "vendor": "V1", "po_value_inr": 100_000.0, "payment_terms": "Net 30"}


def make_log(cases: dict[str, list[tuple[str, str]]], **overrides) -> pd.DataFrame:
    rows = []
    for cid, events in cases.items():
        for activity, ts in events:
            rows.append({"case_id": cid, "activity": activity, "timestamp": pd.Timestamp(ts), "resource": "r",
                         **ATTRS, **overrides.get(cid, {})})
    return pd.DataFrame(rows).sort_values(["case_id", "timestamp"], kind="stable").reset_index(drop=True)


HAPPY = [
    ("Create Purchase Requisition", "2025-01-01 09:00"),
    ("Approve Purchase Requisition", "2025-01-02 09:00"),
    ("Create Purchase Order", "2025-01-03 09:00"),
    ("Send Purchase Order", "2025-01-03 10:00"),
    ("Receive Goods", "2025-01-10 09:00"),
    ("Receive Invoice", "2025-01-11 09:00"),
    ("Three-Way Match OK", "2025-01-11 11:00"),
    ("Pay Invoice", "2025-02-05 09:00"),
]
MAVERICK = [
    ("Receive Goods", "2025-01-01 09:00"),
    ("Receive Invoice", "2025-01-02 09:00"),
    ("Create Purchase Order", "2025-01-05 09:00"),
    ("Match Exception", "2025-01-05 12:00"),
    ("Resolve Match Exception", "2025-01-12 12:00"),
    ("Approve Invoice", "2025-01-13 12:00"),
    ("Pay Invoice", "2025-02-20 09:00"),  # 49 days after invoice on Net 30 -> late
    ("Pay Invoice", "2025-02-24 09:00"),  # duplicate
]


@pytest.fixture(scope="module")
def tiny():
    log = make_log({"A": HAPPY, "B": MAVERICK})
    return log, mining.build_case_table(log)


@pytest.fixture(scope="module")
def synthetic():
    log = generate_event_log(n_cases=600, seed=7)
    return log, mining.build_case_table(log)


# ---------- generator ----------
def test_generator_is_reproducible_and_well_formed():
    a = generate_event_log(n_cases=200, seed=1)
    b = generate_event_log(n_cases=200, seed=1)
    pd.testing.assert_frame_equal(a, b)
    assert a["case_id"].nunique() == 200
    assert {"case_id", "activity", "timestamp", "resource", "plant", "vendor"} <= set(a.columns)
    # timestamps are non-decreasing within each case
    assert (a.groupby("case_id")["timestamp"].diff().dropna() >= pd.Timedelta(0)).all()
    # every case ends up paid
    assert set(a[a.activity == "Pay Invoice"]["case_id"]) == set(a["case_id"])


# ---------- mining ----------
def test_case_table_flags(tiny):
    _, c = tiny
    a, b = c.loc["A"], c.loc["B"]
    assert a["happy_path"] and a["first_pass"] and a["touchless"]
    assert not a["maverick"] and not a["late_payment"]
    assert b["maverick"] and b["match_exception"] and b["duplicate_payment"] and b["late_payment"]
    assert b["n_defects"] == 4
    # cycle time runs to "ready to pay" (3-way match OK), not to payment
    assert a["cycle_days"] == pytest.approx(10 + 2 / 24)
    assert b["days_late"] == pytest.approx(49 - 30)


def test_directly_follows_counts(tiny):
    log, _ = tiny
    dfg = mining.directly_follows(log).set_index(["source", "target"])
    assert dfg.loc[("▶ Start", "Create Purchase Requisition"), "frequency"] == 1
    assert dfg.loc[("▶ Start", "Receive Goods"), "frequency"] == 1
    assert dfg.loc[("Pay Invoice", "Pay Invoice"), "frequency"] == 1
    assert dfg.loc[("Receive Goods", "Receive Invoice"), "frequency"] == 2
    assert dfg.loc[("Send Purchase Order", "Receive Goods"), "median_wait_hours"] == pytest.approx(167)
    # every event has exactly one outgoing edge (to the next event or to End)
    assert dfg["frequency"].sum() == len(log) + log["case_id"].nunique()


def test_bottlenecks_exclude_external_and_planned_waits(synthetic):
    log, _ = synthetic
    bn = mining.bottlenecks(mining.directly_follows(log), top=20)
    assert not bn["target"].isin(mining.EXTERNAL_TARGETS).any()
    assert bn["total_wait_days"].is_monotonic_decreasing


def test_variants(tiny):
    _, c = tiny
    v = mining.variants(c)
    assert v["cases"].sum() == 2
    assert v["share"].sum() == pytest.approx(1)


def test_conformance(tiny):
    _, c = tiny
    conf = mining.conformance(c).set_index("rule")
    assert conf.loc["PO raised before goods & invoice (no maverick buying)", "violations"] == 1
    assert conf.loc["Invoice paid exactly once", "violations"] == 1
    assert conf.loc["Paid within agreed terms", "violations"] == 1


# ---------- lean six sigma ----------
@pytest.mark.parametrize("dpmo, sigma", [(3.4, 6.0), (233, 5.0), (6210, 4.0), (66807, 3.0), (308538, 2.0)])
def test_sigma_level_matches_standard_table(dpmo, sigma):
    assert lss.sigma_level(dpmo) == pytest.approx(sigma, abs=0.01)


def test_kpis(tiny):
    _, c = tiny
    k = lss.kpis(c)
    assert k["cases"] == 2
    assert k["defects"] == 4
    assert k["dpmo"] == pytest.approx(4 / 12 * 1e6)
    assert k["touchless_rate"] == 0.5
    assert 0 < k["process_cycle_efficiency"] < 1


def test_defect_costs_pareto(synthetic):
    _, c = synthetic
    d = lss.defect_costs(c)
    assert d["total_cost_inr"].is_monotonic_decreasing
    assert d["cumulative_share"].iloc[-1] == pytest.approx(1)
    assert set(d["defect"]) == set(mining.DEFECT_TYPES)


def test_control_chart_limits():
    cases = pd.DataFrame({"week": [1, 2, 3, 4], "cycle_days": [10.0, 12.0, 10.0, 12.0]})
    cc = lss.control_chart(cases)
    assert cc["center"].iloc[0] == pytest.approx(11)
    assert cc["ucl"].iloc[0] == pytest.approx(11 + 3 * 2 / 1.128)
    assert not cc["out_of_control"].any()


def test_high_exception_vendors(synthetic):
    _, c = synthetic
    hv = lss.high_exception_vendors(c, min_cases=10)
    assert (hv["exception_rate"] >= 2 * c["match_exception"].mean()).all()


def test_injected_problems_are_detected():
    """The diagnostic should recover the problems deliberately built into the data."""
    log = generate_event_log(n_cases=3000, seed=11)
    c = mining.build_case_table(log)
    plants = lss.plant_comparison(c, log)
    assert plants.iloc[0]["plant"] == "Pune"  # approval bottleneck
    cc = lss.control_chart(c)
    flagged = set(cc.loc[cc["out_of_control"] & (cc["value"] > cc["center"]), "week"])
    assert len(flagged & {40, 41, 42, 43}) >= 2  # ERP-upgrade special cause
    mav = c.groupby("category")["maverick"].mean()
    assert mav.idxmax() in {"MRO", "IT & Services"}


# ---------- value case, dashboard, report ----------
def test_value_case(synthetic):
    log, c = synthetic
    o = opportunities(c, log)
    assert len(o) == 7
    assert (o["annual_value_inr"] >= 0).all()
    assert set(o["quadrant"]) <= {"Quick win", "Strategic bet", "Fill-in", "Plan later"}
    assert o["effort"].between(1, 5).all()


def test_dashboard_payload_and_render(synthetic, tmp_path):
    log, c = synthetic
    payload = build_payload(log)
    n_plants, n_cats = c["plant"].nunique(), c["category"].nunique()
    assert len(payload["slices"]) == (n_plants + 1) * (n_cats + 1)
    assert payload["slices"]["All|All"]["kpis"]["cases"] == len(c)
    out = render(payload, tmp_path / "index.html")
    html = out.read_text(encoding="utf-8")
    assert "/*__DATA__*/null" not in html
    blob = html.split("const DATA = ", 1)[1].split(";\nconst $", 1)[0]
    data = json.loads(blob)
    assert not any(isinstance(v, float) and math.isnan(v) for v in data["slices"]["All|All"]["kpis"].values())


def test_report_mentions_key_sections(synthetic):
    log, _ = synthetic
    md = build_report(log)
    for heading in ["## The answer first", "## Key findings", "## Recommended initiatives", "## 90-day roadmap"]:
        assert heading in md


# ---------- website ----------
def test_markdown_to_html_subset():
    from p2p_excellence.site import markdown_to_html
    out = markdown_to_html("# T\n\nSome **bold** and `code`.\n\n| A | B |\n|---|---|\n| x | 12% |\n\n- one\n- two\n\n1. first\n")
    assert "<h1>T</h1>" in out and "<strong>bold</strong>" in out and "<code>code</code>" in out
    assert '<td class="r">12%</td>' in out
    assert out.count("<li>") == 3 and "<ol>" in out and "<ul>" in out


def test_build_site(synthetic, tmp_path):
    from p2p_excellence.site import build_site
    log, _ = synthetic
    pages = build_site(log, tmp_path)
    assert {p.name for p in pages} == {"index.html", "report.html", "dashboard.html"}
    assert (tmp_path / "site.css").exists() and (tmp_path / ".nojekyll").exists()
    for page in pages:
        text = page.read_text(encoding="utf-8")
        assert "{{" not in text, page.name
        for link in ("dashboard.html", "report.html"):
            assert link in text, (page.name, link)
    home = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "og:image" in home and "What the data shows" in home


def test_lever_bases_reproduce_value_case(synthetic):
    """The dashboard simulator uses lever bases + capture rates; at defaults it must equal the value case."""
    from p2p_excellence.value_case import APPROVAL_SLA_DAYS, lever_bases, lever_value
    log, c = synthetic
    levers = lever_bases(c, log)
    o = opportunities(c, log).set_index("initiative")["annual_value_inr"]
    for lv in levers:
        assert lever_value(lv) == pytest.approx(o[lv["initiative"]])
    approval = next(lv for lv in levers if lv["key"] == "approval")
    mins = [approval["sla"][str(d)]["minutes"] for d in (1, 2, 3, 4, 5)]
    assert mins == sorted(mins, reverse=True)  # a tighter SLA removes more chasing effort
    assert approval["minutes"] == approval["sla"][str(APPROVAL_SLA_DAYS)]["minutes"]
    payload_levers = build_payload(log)["slices"]["All|All"]["levers"]
    assert [lv["key"] for lv in payload_levers] == [lv["key"] for lv in levers]
