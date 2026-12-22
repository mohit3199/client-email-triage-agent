#!/usr/bin/env python3
"""
Build the web triage-queue dashboard (docs/index.html) from triage_agent.py outputs.
The page is static and is published with GitHub Pages.

Usage:
  python build_dashboard.py --output output --emails data/sample_emails.json --out docs/index.html
"""
import argparse
import csv
import html
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from dashboard_template import render


def setup_logging(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("build_dashboard")
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(log_file, encoding="utf-8")):
        h.setFormatter(fmt)
        logger.addHandler(h)
    return logger


def main():
    ap = argparse.ArgumentParser(description="Build the static triage dashboard.")
    ap.add_argument("--output", default="output")
    ap.add_argument("--emails", default="data/sample_emails.json")
    ap.add_argument("--out", default="docs/index.html")
    args = ap.parse_args()
    log = setup_logging(Path("logs") / "build_dashboard.log")

    rows = list(csv.DictReader(open(Path(args.output) / "triage_results.csv", encoding="utf-8")))
    emails = {e["id"]: e for e in json.loads(Path(args.emails).read_text(encoding="utf-8"))}
    order = {"P1": 0, "P2": 1, "P3": 2}
    queue = []
    for r in sorted(rows, key=lambda r: (order[r["priority"]], r["respond_by"])):
        draft = (Path(args.output) / "drafts" / f"{r['email_id']}.md").read_text(encoding="utf-8").split("\n\n", 1)[-1]
        e = emails[r["email_id"]]
        queue.append({**{k: r[k] for k in ["email_id", "client", "subject", "category", "priority", "team",
                                           "escalate", "respond_by", "tools_used"]},
                      "body": html.escape(e["body"]), "draft": html.escape(draft.strip())})

    data = {
        "n": len(rows),
        "pri": Counter(r["priority"] for r in rows),
        "cat": Counter(r["category"] for r in rows).most_common(),
        "team": Counter(r["team"] for r in rows).most_common(),
        "esc": sum(r["escalate"] == "True" for r in rows),
        "tools": sum(1 for r in rows if "get_pipeline_status" in r["tools_used"] or "get_faq" in r["tools_used"]),
        "q": queue,
    }

    body = """
<div class="kpis">
 <div class="kpi"><div class="l">Emails triaged</div><div class="v" id="k1"></div><div class="s">3 clients, 3 days</div></div>
 <div class="kpi"><div class="l">P1 urgent</div><div class="v" id="k2" style="color:var(--bad)"></div><div class="s">1-hour SLA</div></div>
 <div class="kpi"><div class="l">Escalated</div><div class="v" id="k3"></div><div class="s">P1 or angry client</div></div>
 <div class="kpi"><div class="l">Grounded replies</div><div class="v" id="k4"></div><div class="s">checked live status or FAQ first</div></div>
</div>
<div class="grid">
 <div class="card"><h2>Priority mix</h2><p class="sub">Urgent items are pulled to the top of the queue</p><div class="chart"><canvas id="c1"></canvas></div></div>
 <div class="card"><h2>Routed to team</h2><p class="sub">Each email goes to the team that owns its category</p><div class="chart"><canvas id="c2"></canvas></div></div>
 <div class="card wide"><h2>Categories</h2><p class="sub">What clients are writing about</p><div class="chart" style="height:220px"><canvas id="c3"></canvas></div></div>
 <div class="card wide"><h2>Triage queue</h2><p class="sub">Sorted by priority, then deadline. Click a row to see the email and the agent's draft reply</p><table id="t1"></table></div>
</div>"""

    script = """
k1.textContent=D.n;k2.textContent=D.pri.P1||0;k3.textContent=D.esc;k4.textContent=D.tools;
mk('c1',{type:'doughnut',data:{labels:['P1','P2','P3'],datasets:[{data:['P1','P2','P3'].map(p=>D.pri[p]||0),backgroundColor:['#c0392b','#d68910','#1e8449']}]},options:{cutout:'60%'}});
mk('c2',{type:'bar',data:{labels:D.team.map(t=>t[0]),datasets:[{data:D.team.map(t=>t[1]),backgroundColor:C[0]}]},options:{indexAxis:'y',plugins:{legend:{display:false}},scales:{x:{ticks:{stepSize:1}}}}});
mk('c3',{type:'bar',data:{labels:D.cat.map(c=>c[0].replaceAll('_',' ')),datasets:[{data:D.cat.map(c=>c[1]),backgroundColor:C[5]}]},options:{plugins:{legend:{display:false}},scales:{y:{ticks:{stepSize:1}}}}});
t1.innerHTML='<tr><th>Pri</th><th>ID</th><th>Client</th><th>Subject</th><th>Category</th><th>Team</th><th>Respond by</th><th>Esc.</th></tr>'+
 D.q.map((r,i)=>`<tr style="cursor:pointer" onclick="document.getElementById('d${i}').hidden^=1"><td><span class="pill ${r.priority}">${r.priority}</span></td><td>${r.email_id}</td><td>${r.client}</td><td>${r.subject}</td><td>${r.category.replaceAll('_',' ')}</td><td>${r.team}</td><td>${r.respond_by.replace('T',' ')}</td><td>${r.escalate=='True'?'⚠️':''}</td></tr>
 <tr id="d${i}" hidden><td colspan=8 style="background:#f9fafb"><div style="display:grid;grid-template-columns:1fr 1fr;gap:16px;font-size:13px"><div><b>Client email</b><p>${r.body}</p></div><div><b>Agent draft</b> <span style="color:#6b7280">(tools: ${r.tools_used})</span><pre style="white-space:pre-wrap;font-family:inherit">${r.draft}</pre></div></div></td></tr>`).join('');
"""
    page = render("Client Email Triage Agent",
                  "AI agent that prioritises client emails, checks live system status with tools, routes them and drafts replies · fictional sample emails",
                  body, data, script,
                  'Emails and clients are fictional. Source: '
                  '<a href="https://github.com/mohit3199/client-email-triage-agent">github.com/mohit3199/client-email-triage-agent</a>')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    log.info("Dashboard written to %s (%d KB)", out.resolve(), out.stat().st_size // 1024)


if __name__ == "__main__":
    main()
