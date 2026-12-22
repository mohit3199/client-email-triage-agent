"""Shared HTML shell for the static dashboards (Chart.js from jsDelivr)."""
import json

CSS = """
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d2330;--mut:#6b7280;--line:#e5e7eb;--accent:#1f4e79;--bad:#c0392b;--ok:#1e8449;--warn:#d68910}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--bg);color:var(--ink)}
header{background:var(--accent);color:#fff;padding:18px 28px}header h1{margin:0;font-size:22px}header p{margin:4px 0 0;opacity:.85;font-size:13px}
main{padding:20px 28px;max-width:1400px;margin:auto}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin-bottom:16px}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px 16px}
.kpi .l{font-size:12px;color:var(--mut);text-transform:uppercase;letter-spacing:.4px}.kpi .v{font-size:26px;font-weight:700;margin-top:4px}
.kpi .s{font-size:12px;color:var(--mut);margin-top:2px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(520px,1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px}
.card h2{font-size:15px;margin:0 0 2px}.card .sub{font-size:12px;color:var(--mut);margin:0 0 10px}
.chart{position:relative;height:280px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line)}
th{color:var(--mut);font-weight:600;font-size:12px}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.pill{display:inline-block;padding:2px 8px;border-radius:99px;font-size:11px;font-weight:600;color:#fff}
.High,.P1{background:var(--bad)}.Medium,.P2{background:var(--warn)}.Low,.P3{background:var(--ok)}
.wide{grid-column:1/-1}footer{color:var(--mut);font-size:12px;padding:10px 28px 30px;max-width:1400px;margin:auto}
@media(max-width:600px){.grid{grid-template-columns:1fr}main{padding:12px}}
"""

JS_HELPERS = """
Chart.defaults.font.family='system-ui,-apple-system,Segoe UI,Roboto,sans-serif';Chart.defaults.color='#4b5563';
Chart.defaults.plugins.legend.labels.boxWidth=12;Chart.defaults.maintainAspectRatio=false;Chart.defaults.animation=false;
const C=['#1f4e79','#c0392b','#d68910','#1e8449','#7d3c98','#2e86c1','#a04000','#5d6d7e'];
const usd=v=>'$'+Math.round(v).toLocaleString('en-US');const pct=v=>(v*100).toFixed(1)+'%';
const kfmt=v=>Math.abs(v)>=1e6?'$'+(v/1e6).toFixed(2)+'M':Math.abs(v)>=1e3?'$'+(v/1e3).toFixed(0)+'K':'$'+v.toFixed(0);
function mk(id,cfg){new Chart(document.getElementById(id),cfg)}
"""


def render(title, subtitle, body_html, data, script, footer):
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
<style>{CSS}</style></head><body>
<header><h1>{title}</h1><p>{subtitle}</p></header>
<main>{body_html}</main>
<footer>{footer}</footer>
<script>const D={json.dumps(data, default=str)};{JS_HELPERS}{script}</script>
</body></html>"""
