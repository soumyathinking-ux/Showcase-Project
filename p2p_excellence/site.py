"""Build the case-study website (GitHub Pages) from the analysis results.

    docs/index.html      case-study home page
    docs/dashboard.html  interactive analyst dashboard
    docs/report.html     executive summary as a web page

Every number on the site is computed here from the event log, so the site can
never drift from the analysis.
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pandas as pd

from . import lean_six_sigma as lss
from . import mining
from .dashboard import build_payload, render
from .report import build_report, inr, pct
from .value_case import opportunities

TEMPLATES = Path(__file__).parent / "templates"
REPO_URL = "https://github.com/soumyathinking-ux/Showcase-Project"
LINKEDIN_URL = "https://www.linkedin.com/in/soumyadeep-sarkar-b6a784b6/"
AUTHOR = "Soumyadeep Sarkar"
SITE_URL = "https://soumyathinking-ux.github.io/Showcase-Project/"


def _wait(hours: float) -> str:
    return f"{hours:.0f} h" if hours < 48 else f"{hours / 24:.1f} d"


def _fill(template: str, values: dict[str, str]) -> str:
    for key, val in values.items():
        template = template.replace("{{" + key + "}}", val)
    leftover = re.findall(r"\{\{[A-Z_]+\}\}", template)
    if leftover:
        raise ValueError(f"unfilled placeholders: {leftover}")
    return template


def _bars(rows: list[tuple[str, float, str, bool]]) -> str:
    """HTML bar rows: (label, value, value text, highlight)."""
    top = max((r[1] for r in rows), default=1) or 1
    out = []
    for label, value, text, hot in rows:
        out.append(
            f'<div class="bar{" hot" if hot else ""}"><span class="bl">{html.escape(label)}</span>'
            f'<span class="bt"><i style="width:{value / top * 100:.1f}%"></i></span>'
            f'<span class="bv">{html.escape(text)}</span></div>'
        )
    return "".join(out)


def _spark(cc: pd.DataFrame) -> str:
    """Small static control chart (SVG, scales with its box)."""
    W, H, pad = 520, 150, 8
    lo = min(cc["value"].min(), cc["lcl"].iloc[0]) - 0.5
    hi = max(cc["value"].max(), cc["ucl"].iloc[0]) + 0.5
    w0, w1 = cc["week"].min(), cc["week"].max()
    X = lambda w: pad + (w - w0) / (w1 - w0) * (W - 2 * pad)  # noqa: E731
    Y = lambda v: pad + (1 - (v - lo) / (hi - lo)) * (H - 2 * pad - 14)  # noqa: E731
    pts = " ".join(f"{X(r.week):.1f},{Y(r.value):.1f}" for r in cc.itertuples())
    ucl, cl = cc["ucl"].iloc[0], cc["center"].iloc[0]
    hot = "".join(
        f'<circle cx="{X(r.week):.1f}" cy="{Y(r.value):.1f}" r="4" class="hotdot"/>'
        for r in cc.itertuples() if r.out_of_control and r.value > r.center
    )
    return (
        f'<svg class="spark" viewBox="0 0 {W} {H}" role="img" aria-label="Weekly median cycle time with control limits">'
        f'<rect x="{X(39.5):.1f}" y="{pad}" width="{X(43.5) - X(39.5):.1f}" height="{H - 2 * pad - 14}" class="band"/>'
        f'<line x1="{pad}" x2="{W - pad}" y1="{Y(ucl):.1f}" y2="{Y(ucl):.1f}" class="lim"/>'
        f'<line x1="{pad}" x2="{W - pad}" y1="{Y(cl):.1f}" y2="{Y(cl):.1f}" class="cl"/>'
        f'<polyline points="{pts}" class="ln"/>{hot}'
        f'<text x="{pad}" y="{Y(ucl) - 5:.1f}">upper control limit {ucl:.1f} d</text>'
        f'<text x="{X(41.5):.1f}" y="{H - 2}" text-anchor="middle">ERP upgrade</text>'
        f'<text x="{pad}" y="{H - 2}">week {w0}</text><text x="{W - pad}" y="{H - 2}" text-anchor="end">week {w1}</text>'
        "</svg>"
    )


def landing_values(log: pd.DataFrame) -> dict[str, str]:
    cases = mining.build_case_table(log)
    k = lss.kpis(cases)
    dfg = mining.directly_follows(log).set_index(["source", "target"])
    plants = lss.plant_comparison(cases, log)
    defects = lss.defect_costs(cases)
    hv = lss.high_exception_vendors(cases)
    var = mining.variants(cases, top=5)
    cc = lss.control_chart(cases)
    opps = opportunities(cases, log)
    total = float(opps["annual_value_inr"].sum())
    missed = lss.missed_discounts(cases)
    worst, best = plants.iloc[0], plants.iloc[-1]
    gap = worst.median_po_approval_wait_days / best.median_po_approval_wait_days

    def w(a: str, b: str) -> float:
        return float(dfg.loc[(a, b), "median_wait_hours"])

    # Hero "process line": stations of the designed path and the median wait between them.
    line = {
        "stations": ["Requisition", "Approval", "Purchase order", "PO approval", "Sent to vendor",
                     "Goods received", "Invoice", "3-way match", "Paid"],
        "waits": [
            _wait(w("Create Purchase Requisition", "Approve Purchase Requisition")),
            _wait(w("Approve Purchase Requisition", "Create Purchase Order")),
            _wait(w("Create Purchase Order", "Approve Purchase Order")),
            _wait(w("Approve Purchase Order", "Send Purchase Order")),
            _wait(w("Send Purchase Order", "Receive Goods")),
            _wait(w("Receive Goods", "Receive Invoice")),
            _wait(w("Receive Invoice", "Three-Way Match OK")),
            _wait(w("Three-Way Match OK", "Pay Invoice")),
        ],
        "kinds": ["", "", "hot", "", "ext", "", "", "ext"],
        "hot_note": f"{worst.plant}: {worst.median_po_approval_wait_days:.1f} d",
        "loops": [
            {"from": 1, "to": 0, "side": "up", "text": f"Rejected & resubmitted · {pct(cases['pr_rework'].mean())}"},
            {"from": 4, "to": 5, "side": "up", "text": f"PO changed after sending · {pct(cases['po_change'].mean())}"},
            {"from": 6, "to": 7, "side": "down",
             "text": f"Match exception · {pct(k['match_exception_rate'])} · +{_wait(w('Match Exception', 'Resolve Match Exception'))}"},
            {"from": 5, "to": 2, "side": "down", "text": f"Maverick: PO raised after the invoice · {pct(k['maverick_rate'])}"},
        ],
    }

    findings = [
        (f"{gap:.1f}×", "Approvals are the main internal bottleneck",
         f"PO approval takes {worst.median_po_approval_wait_days:.1f} days at {worst.plant} against "
         f"{best.median_po_approval_wait_days:.1f} at {best.plant}. Volumes and rules are similar, so the gap is approver capacity, not policy.",
         _bars([(r.plant, r.median_po_approval_wait_days, f"{r.median_po_approval_wait_days:.1f} d", i == 0)
                for i, r in enumerate(plants.itertuples())])),
        (inr(missed), "Early-payment discounts are being missed",
         f"Only {pct(k['discount_capture_rate'])} of invoices on 2/10 terms are paid inside the 10-day window, because they wait "
         "for the normal payment run. Fast-tracking clean invoices on discount terms is the single biggest lever.",
         _bars([("Captured today", k["discount_capture_rate"], pct(k["discount_capture_rate"]), True),
                ("Achievable", 0.9, "90%", False)])),
        (pct(defects["cumulative_share"].iloc[1]), "Two defects cause most of the cost of poor quality",
         f"{defects['label'].iloc[0]} and {defects['label'].iloc[1].lower()} make up "
         f"{pct(defects['cumulative_share'].iloc[1])} of the {inr(defects['total_cost_inr'].sum())} annual cost of poor quality. "
         "Ranking by cost, not by count, changes the priority order.",
         _bars([(r.label, r.total_cost_inr, inr(r.total_cost_inr), i < 2) for i, r in enumerate(defects.itertuples())])),
        (str(len(hv)), "A handful of vendors drive the rework",
         f"{len(hv)} vendors have three-way-match exception rates of {pct(hv['exception_rate'].min())}–"
         f"{pct(hv['exception_rate'].max())}, against a {pct(k['match_exception_rate'], 1)} average. "
         "The cause is price-master and contract hygiene, not accounts-payable performance.",
         _bars([(r.vendor, r.exception_rate, pct(r.exception_rate), True) for r in hv.itertuples()]
               + [("Average vendor", k["match_exception_rate"], pct(k["match_exception_rate"], 1), False)])),
        (pct(k["happy_path_rate"]), "Most orders leave the designed process",
         f"Only {pct(k['happy_path_rate'])} of orders follow the designed path end to end. The top five variants cover "
         f"{pct(var['cumulative_share'].iloc[-1])}; the rest is a long tail of rework loops and workarounds.",
         _bars([(f"Variant {i + 1}" + (" · designed path" if r.happy_path else ""), r.share, pct(r.share, 1), bool(r.happy_path))
                for i, r in enumerate(var.itertuples())])),
        ("wk 40–43", "Cycle time went out of statistical control",
         "The I-MR control chart flags four consecutive weeks above the upper limit, during the ERP upgrade. "
         "That is special-cause variation, and a warning to manage change carefully when the fixes roll out.",
         _spark(cc)),
    ]
    findings_html = "".join(
        f'<article class="finding"><div class="num">{html.escape(n)}</div><div class="fbody"><h3>{html.escape(h)}</h3>'
        f'<p>{html.escape(p)}</p><div class="viz">{viz}</div></div></article>'
        for n, h, p, viz in findings
    )

    roadmap_rows = "".join(
        f"<tr><td class=\"wave\">{r.wave.replace('-', '–')}</td><td><b>{html.escape(r.initiative)}</b>"
        f"<span class=\"desc\">{html.escape(r.description)}</span></td><td>{html.escape(r.owner)}</td>"
        f"<td class=\"eff\" aria-label=\"effort {r.effort} of 5\">{'●' * r.effort}<span>{'●' * (5 - r.effort)}</span></td>"
        f"<td class=\"r\">{inr(r.annual_value_inr)}</td></tr>"
        for r in opps.sort_values(["wave", "annual_value_inr"], ascending=[True, False]).itertuples()
    )
    quick = float(opps.loc[opps["wave"] == "0-30 days", "annual_value_inr"].sum())

    return {
        "TOTAL_VALUE": inr(total),
        "TOTAL_VALUE_WORDS": inr(total).replace("Cr", "crore").replace(" L", " lakh"),
        "QUICK_VALUE": inr(quick),
        "QUICK_SHARE": pct(quick / total),
        "SPEND": inr(k["spend_inr"]),
        "CASES": f"{k['cases']:,}",
        "EVENTS": f"{len(log):,}",
        "TOUCHLESS": pct(k["touchless_rate"]),
        "SIGMA": f"{k['sigma_level']:.2f}σ",
        "DPMO": f"{k['dpmo']:,.0f}",
        "CYCLE": f"{k['median_cycle_days']:.1f} d",
        "P90": f"{k['p90_cycle_days']:.1f} d",
        "DISCOUNT": pct(k["discount_capture_rate"]),
        "MISSED": inr(missed),
        "FPY": pct(k["first_pass_yield"]),
        "FINDINGS": findings_html,
        "ROADMAP": roadmap_rows,
        "LINE_DATA": json.dumps(line, ensure_ascii=False).replace("</", "<\\/"),
        "REPO_URL": REPO_URL,
        "LINKEDIN_URL": LINKEDIN_URL,
        "AUTHOR": AUTHOR,
        "SITE_URL": SITE_URL,
    }


# ---------- Markdown → HTML (just the subset the report uses) ----------
def _inline(text: str) -> str:
    t = html.escape(text, quote=False)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![*\w])\*([^*]+)\*(?!\w)", r"<em>\1</em>", t)
    return t


def markdown_to_html(md: str) -> str:
    out: list[str] = []
    lines = md.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("# "):
            out.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.startswith("## "):
            out.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("> "):
            out.append(f"<blockquote>{_inline(line[2:])}</blockquote>")
        elif line.startswith("|"):
            block = []
            while i < len(lines) and lines[i].startswith("|"):
                block.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            head, body = block[0], [r for r in block[2:]]
            num = [all(re.match(r"^[\d₹.,%σ<>+ –CrL*/()a-z-]*$", r[j]) and re.search(r"\d", r[j]) for r in body if j < len(r))
                   for j in range(len(head))]
            cls = lambda j: ' class="r"' if num[j] else ""  # noqa: E731
            out.append('<div class="scroll"><table><thead><tr>' + "".join(f"<th{cls(j)}>{_inline(h)}</th>" for j, h in enumerate(head))
                       + "</tr></thead><tbody>"
                       + "".join("<tr>" + "".join(f"<td{cls(j)}>{_inline(c)}</td>" for j, c in enumerate(r)) + "</tr>" for r in body)
                       + "</tbody></table></div>")
            continue
        elif re.match(r"^(- |\d+\. )", line):
            ordered = bool(re.match(r"^\d+\. ", line))
            items = []
            while i < len(lines) and re.match(r"^(- |\d+\. )", lines[i]):
                items.append(re.sub(r"^(- |\d+\. )", "", lines[i]))
                i += 1
            tag = "ol" if ordered else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + f"</{tag}>")
            continue
        else:
            out.append(f"<p>{_inline(line)}</p>")
        i += 1
    return "\n".join(out)


def build_site(log: pd.DataFrame, docs: Path) -> list[Path]:
    docs.mkdir(parents=True, exist_ok=True)
    values = landing_values(log)
    index = docs / "index.html"
    index.write_text(_fill((TEMPLATES / "landing.html").read_text(encoding="utf-8"), values), encoding="utf-8")

    report_body = markdown_to_html(build_report(log))
    report = docs / "report.html"
    report.write_text(_fill((TEMPLATES / "report.html").read_text(encoding="utf-8"),
                            {"BODY": report_body, "REPO_URL": REPO_URL, "SITE_URL": SITE_URL, "LINKEDIN_URL": LINKEDIN_URL, "AUTHOR": AUTHOR}), encoding="utf-8")

    dash = render(build_payload(log), docs / "dashboard.html")
    (docs / "site.css").write_text((TEMPLATES / "site.css").read_text(encoding="utf-8"), encoding="utf-8")
    (docs / ".nojekyll").write_text("", encoding="utf-8")
    return [index, report, dash]
