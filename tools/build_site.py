#!/usr/bin/env python
"""build_site.py - write the HTML pages and sitemap.xml from the data files. Nothing on the pages is typed by hand
except prose; every number is read from data/*.csv at build time.

    python -I -B -X utf8 tools/build_site.py

Run tools/check.py first: it writes data/reconciliation.csv, which the pages show.
"""
import csv, html, json, pathlib, re
from collections import OrderedDict

ROOT = pathlib.Path(__file__).resolve().parent.parent
D = ROOT / "data"
BASE = "https://pon00050.github.io/ma-diagnosis-audit-ledger/"
REPO = "https://github.com/pon00050/ma-diagnosis-audit-ledger"
PUBLISHED = "2026-12-22"
_lc = json.loads((D / "last_checked.json").read_text(encoding="utf-8")) if (D / "last_checked.json").exists() else {}
CHECKED = _lc.get("date", PUBLISHED)              # last run of tools/monitor.py against OIG's sources
CHANGED = _lc.get("content_changed", PUBLISHED)   # last date the published content changed (sitemap lastmod)
E = html.escape


def rows(n):
    with open(D / n, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


audits, groups, gmap = rows("audits.csv"), rows("groups.csv"), rows("group_map.csv")
recon, related = rows("reconciliation.csv"), rows("related.csv")
norm = {m["group_as_written"].strip().lower(): m["normalized_group"] for m in gmap}
for g in groups:
    g["norm"] = norm[g["group_as_written"].strip().lower()]


def fmt(n):
    return f"{int(n):,}"


def pct(u, s):
    return f"{100 * int(u) / int(s):.1f}%"


def pdf_page(a, page):
    return f'<a href="{E(a["pdf_url"])}#page={E(str(page))}">p.{E(str(page))}</a>' if page else ""


CSS = """
:root{--bg:#fbfaf7;--fg:#1d1d1b;--muted:#5c5b57;--line:#dedbd2;--accent:#1f5f8b;--tint:#f1eee6;--ok:#2e6b3a;--warn:#8a4b0f;color-scheme:light dark}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#161615;--fg:#ecebe6;--muted:#a9a79f;--line:#3a3935;--accent:#7fb6de;--tint:#22211f;--ok:#8fcf9b;--warn:#e3a66a}}
:root[data-theme="dark"]{--bg:#161615;--fg:#ecebe6;--muted:#a9a79f;--line:#3a3935;--accent:#7fb6de;--tint:#22211f;--ok:#8fcf9b;--warn:#e3a66a;color-scheme:dark}
:root[data-theme="light"]{color-scheme:light}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.55 Georgia,"Iowan Old Style","Times New Roman",serif}
main{max-width:1100px;margin:0 auto;padding:24px 16px 64px}
nav{font:14px/1.4 system-ui,sans-serif;display:flex;gap:16px;flex-wrap:wrap;align-items:baseline;padding:12px 16px;border-bottom:1px solid var(--line);max-width:1100px;margin:0 auto}
nav a{color:var(--accent);text-decoration:none} nav a[aria-current]{color:var(--fg);font-weight:600} nav a.brand{color:var(--fg);font-weight:700;margin-right:8px}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
h1{font-size:1.9rem;line-height:1.2;margin:.6em 0 .2em} h2{font-size:1.3rem;margin:2em 0 .5em;border-bottom:1px solid var(--line);padding-bottom:.2em}
h3{font-size:1.05rem;margin:1.4em 0 .4em}
p,li{max-width:72ch} a{color:var(--accent)}
.lede{font-size:1.05rem}
.sub{color:var(--muted);font-size:.95rem}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:20px 0}
.stat{background:var(--tint);border:1px solid var(--line);padding:12px 14px}
.stat b{display:block;font:600 1.5rem/1.2 system-ui,sans-serif} .stat span{font:13px/1.4 system-ui,sans-serif;color:var(--muted)}
.box{border-left:4px solid var(--accent);background:var(--tint);padding:10px 14px;margin:16px 0}
.example{border-left:4px solid var(--muted);padding:6px 14px;margin:16px 0}
.scroll{overflow-x:auto;-webkit-overflow-scrolling:touch;border:1px solid var(--line)}
.scroll.tall{max-height:80vh;overflow:auto}
table{border-collapse:collapse;width:100%;font:13.5px/1.4 system-ui,sans-serif}
caption{text-align:left;font:600 13px/1.4 system-ui,sans-serif;color:var(--muted);padding:6px 8px}
th,td{padding:6px 8px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
thead th{background:var(--tint);position:sticky;top:0;z-index:1;white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
th button{all:inherit;cursor:pointer} th button::after{content:" \\2195";color:var(--muted)}
th[aria-sort=ascending] button::after{content:" \\25B2";color:var(--fg)} th[aria-sort=descending] button::after{content:" \\25BC";color:var(--fg)}
td a{display:inline-block;padding:2px 0;min-height:24px}
.ok{color:var(--ok);font-weight:600} .warn{color:var(--warn);font-weight:600}
details{margin:2px 0} summary{cursor:pointer;color:var(--accent)}
.q{color:var(--muted);font-style:italic}
.bar{display:inline-block;width:64px;height:.55em;margin-right:6px;vertical-align:middle;background:linear-gradient(90deg,var(--accent) var(--w),var(--line) 0)}
tbody.audit tr.sum td,tbody.audit tr.sum th{border-bottom:0}
table.audits thead th{white-space:normal;vertical-align:bottom} td.money{min-width:220px} td.money a{min-height:0;padding:0}
tr.detail td{padding-top:0}
.detail ul{margin:4px 0 8px;padding-left:20px} .mix{columns:2 220px;column-gap:24px}
.filters{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:end;margin:12px 0;font:13px/1.4 system-ui,sans-serif}
.filters label{display:flex;flex-direction:column;gap:2px;color:var(--muted)}
.filters input,.filters select,.filters button{font:14px system-ui,sans-serif;padding:5px 7px;border:1px solid var(--line);background:var(--bg);color:var(--fg);border-radius:3px;min-height:32px}
.filters button{cursor:pointer;color:var(--accent)}
#count{font:600 13px system-ui,sans-serif;color:var(--fg);margin-left:auto}
code{font-size:.9em} footer{max-width:1100px;margin:0 auto;padding:16px;color:var(--muted);font:13px/1.5 system-ui,sans-serif;border-top:1px solid var(--line)}
@media (max-width:640px){
 .scroll.tall{max-height:none;overflow:visible;border:0}
 table.audits,table.audits tbody,table.audits tr,table.audits td,table.audits th{display:block;width:100%}
 table.audits thead{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
 table.audits caption{display:block}
 tbody.audit{border:1px solid var(--line);margin:0 0 12px;padding:4px 0}
 tbody.audit[hidden]{display:none}
 tbody.audit tr.sum td,tbody.audit tr.sum th{text-align:left;white-space:normal;padding:3px 10px}
 tbody.audit [data-label]::before{content:attr(data-label);display:block;font-weight:600;color:var(--muted);font-size:12px}
}
"""

SORT_JS = """
<script>
document.querySelectorAll('table.sortable').forEach(function(t){
  var ths=t.tHead.rows[0].cells;
  Array.prototype.forEach.call(ths,function(th,i){
    var b=th.querySelector('button'); if(!b) return;
    b.addEventListener('click',function(){
      var asc=th.getAttribute('aria-sort')!=='ascending';
      Array.prototype.forEach.call(ths,function(x){x.removeAttribute('aria-sort')});
      th.setAttribute('aria-sort',asc?'ascending':'descending');
      var bodies=t.classList.contains('audits')?Array.from(t.tBodies):null;
      var items=bodies||Array.from(t.tBodies[0].rows);
      var key=function(it){var c=(bodies?it.rows[0]:it).cells[i];return c.dataset.v||c.textContent.trim()};
      var num=/^-?\\d+(\\.\\d+)?$/;
      items.sort(function(a,c){var x=key(a),y=key(c);var k=(num.test(x)&&num.test(y))?x-y:x.localeCompare(y);return asc?k:-k});
      var parent=bodies?t:t.tBodies[0]; items.forEach(function(x){parent.appendChild(x)});
    });
  });
});
</script>"""

FILTER_JS = """
<script>
(function(){
  var f=document.getElementById('filters'); if(!f) return;
  var bodies=Array.from(document.querySelectorAll('tbody.audit')),out=document.getElementById('count');
  function run(){
    var q=f.q.value.trim().toLowerCase(),g=f.g.value,y=f.y.value,r=f.r.value,s=f.s.value,ty=f.ty.value,n=0;
    bodies.forEach(function(b){var d=b.dataset;
      var ok=(!q||d.text.indexOf(q)>=0)&&(!g||d.groups.split('|').indexOf(g)>=0)&&(!y||d.year===y)&&(!r||d.resp===r)&&(!s||d.status===s)&&(!ty||d.type===ty);
      b.hidden=!ok; if(ok) n++;});
    out.textContent=n+' of '+bodies.length+' audits shown';
  }
  f.addEventListener('input',run); f.addEventListener('change',run);
  f.addEventListener('reset',function(){setTimeout(run,0)}); f.addEventListener('submit',function(e){e.preventDefault()});
  run();
})();
</script>"""

GOAT = '<script data-goatcounter="https://pon00050.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>'
PAGES = [("index.html", "Tables"), ("method.html", "Method"), ("corrections.html", "Corrections"), ("about.html", "About & disclosure")]


def page(fname, title, desc, body):
    nav = '<a class=brand href="index.html">MA diagnosis-audit ledger</a>'
    nav += "".join(f'<a href="{f}"{" aria-current=page" if f == fname else ""}>{n}</a>' for f, n in PAGES)
    nav += f'<a href="{REPO}" rel="external">Data &amp; code ↗</a>'
    out = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{E(title)}</title><meta name="description" content="{E(desc)}">
<link rel="canonical" href="{BASE}{'' if fname == 'index.html' else fname}">
<style>{CSS}</style>
{GOAT}
</head><body>
<nav aria-label="Site">{nav}</nav>
<div id=stale class=box role=status hidden style="border-left-color:var(--warn);max-width:1100px;margin:12px auto"></div>
<script>
(function(){{ // the page is static: if the weekly check has stopped, say so instead of looking current
  var c="{CHECKED}", d=(Date.now()-Date.parse(c+"T00:00:00Z"))/864e5, el=document.getElementById("stale");
  if (d>21) {{ el.textContent="Not re-checked against OIG's sources since "+c+" ("+Math.floor(d)+" days ago). The weekly check may have stopped; recommendation statuses and new reports may be out of date."; el.hidden=false; }}
}})();
</script>
<main>
{body}
</main>
<footer>Last checked against OIG's sources {CHECKED}; re-checked weekly by an automated job. Built from OIG's public reports. Every figure links to the PDF page it came from. Check it yourself:
<code>python -I -B -X utf8 tools/check.py</code> in the <a href="{REPO}">repository</a>. Not affiliated with HHS-OIG, CMS or any plan.</footer>
{SORT_JS if 'sortable' in body else ''}{FILTER_JS if 'id=filters' in body else ''}
</body></html>
"""
    (ROOT / fname).write_text(out, encoding="utf-8", newline="\n")


def excerpt(q):
    """Mark a quote that starts or stops mid-sentence, so it reads as an excerpt."""
    q = q.strip()
    if not q:
        return ""
    pre = "" if (q[0].isupper() or q[0].isdigit() or q[0] in "$(“\"") else "…"
    post = "" if q.endswith((".", "”", '"', ")", ";", ":")) else "…"
    return pre + q + post


# ------------------------------------------------------------------------------------------------- numbers
N = len(audits)
single = [a for a in audits if a["audit_type"] == "single-plan"]
nat = [a for a in audits if a["audit_type"] == "national"]
first, last = min(a["issued"] for a in audits), max(a["issued"] for a in audits)
tot_s, tot_u = sum(int(a["sampled_total"]) for a in audits), sum(int(a["unsupported_total"]) for a in audits)
auto = sum(a["extract_method"] == "auto" for a in audits)
ra = {(r["filter"], r["toolkit_group"]): r for r in recon}
tot_a, tot_b = ra[("a", "TOTAL (8 groups)")], ra[("b", "TOTAL (8 groups)")]
all_a = ra[("a", "ALL GROUPS vs 'approximately 70 percent'")]
all_b = ra[("b", "ALL GROUPS vs 'approximately 70 percent'")]
exact_a = sum(1 for r in recon if r["filter"] == "a" and r["result"] == "exact match" and not r["toolkit_group"].startswith(("TOTAL", "ALL")))


def pyears(a):
    return [int(y) for y in re.findall(r"\d{4}", a["payment_years"])]


late_n = sum(1 for a in audits if a["issued"] > "2023-11-30" and pyears(a) and max(pyears(a)) <= 2019)


def status_of(a):
    st = a["rec_status"]
    if not st:
        return "none"
    parts = st.split("; ")
    return "open" if all(p.startswith("Open") for p in parts) else ("closed" if all(p.startswith("Closed") for p in parts) else "mixed")


open_all = sum(status_of(a) == "open" for a in audits)
closed_all = sum(status_of(a) == "closed" for a in audits)
blank_status = sum(status_of(a) == "none" for a in audits)
rates = sorted(100 * int(a["unsupported_total"]) / int(a["sampled_total"]) for a in audits)
med = (rates[N // 2] + rates[(N - 1) // 2]) / 2

# by group
bg = OrderedDict()
for g in groups:
    d = bg.setdefault(g["norm"], {"s": 0, "u": 0, "r": set()})
    d["s"] += int(g["sampled"]); d["u"] += int(g["unsupported"]); d["r"].add(g["report_no"])
tk_of = {m["normalized_group"]: m["toolkit_group"] for m in gmap}
NU = {r["report_no"]: r.get("next_update", "") for r in rows("rec_status.csv")}
nu_dates = sorted(v for v in NU.values() if v)
nu_first, nu_last = (nu_dates[0], nu_dates[-1]) if nu_dates else ("—", "—")
n_311 = sum(1 for a in audits if "422.311" in (ROOT / "sources" / f"{re.sub(r'[^A-Za-z0-9-]', '_', a['report_no'])}.txt").read_text(encoding="utf-8", errors="replace"))
stk = ra[("s", "Acute stroke (OIG national audit, p.8)")]

# why the acute-stroke codes were unsupported (data/error_types.csv, written by tools/error_types.py)
ET = rows("error_types.csv")
ET_BY = {}
for r in ET:
    ET_BY.setdefault(r["report_no"], []).append(r)
ET_TOT = {}
for r in ET:
    ET_TOT[r["category"]] = ET_TOT.get(r["category"], 0) + int(r["count"])
ET_N = sum(ET_TOT.values())
ET_ORDER = ["past condition coded as current", "not supported by the records", "records not located", "a different HCC was supported",
            "record not from an acceptable source", "other (wording not matched)", "reason not stated"]
_shares = sorted(100 * sum(int(r["count"]) for r in v if r["category"] == "past condition coded as current") / sum(int(r["count"]) for r in v)
                 for v in ET_BY.values())
ET_MIN, ET_MAX = _shares[0], _shares[-1]
ET_MED = (_shares[len(_shares) // 2] + _shares[(len(_shares) - 1) // 2]) / 2
ET_FULL = sum(1 for v in ET_BY.values() if not any(r["category"] == "reason not stated" for r in v))
_sp = {a["report_no"] for a in audits if a["audit_type"] == "single-plan"}
ET_SP_PAST = sum(int(r["count"]) for r in ET if r["report_no"] in _sp and r["category"] == "past condition coded as current")
ET_SP_N = sum(int(r["count"]) for r in ET if r["report_no"] in _sp)
CHECK_FIRST = rows("check_log.csv")[0]["date"] if (D / "check_log.csv").exists() else CHECKED


def selection_page(no):
    """First page after the front matter where the report describes choosing codes by data mining."""
    pg = (ROOT / "sources" / f"{re.sub(r'[^A-Za-z0-9-]', '_', no)}.txt").read_text(encoding="utf-8", errors="replace").split("\f")
    return next((i for i, t in enumerate(pg, 1) if i > 3 and "....." not in t and re.search(r"data mining", t, re.I)), "")


SEL = {a["report_no"]: selection_page(a["report_no"]) for a in audits}
RAW = "https://raw.githubusercontent.com/pon00050/ma-diagnosis-audit-ledger/main/"
DATA_FILES = [("data/audits.csv", "one row per audit: counts, money as stated with page and quote, plan response, scope reason"),
              ("data/groups.csv", "one row per audit and high-risk group: sampled, unsupported, PDF page"),
              ("data/error_types.csv", "acute stroke: why codes were unsupported, per audit, with quote and page"),
              ("data/recommendations.csv", "every OIG recommendation by its own ID: kind, status, expected update or closing date"),
              ("data/recommendation_history.csv", "a dated row whenever a recommendation is first seen or changes"),
              ("data/check_log.csv", "every weekly check, so an absent change means 'unchanged at each listed check'"),
              ("data/reconciliation.csv", "the ledger against OIG's two cross-audit figures")]

# the plain-language example on the front page quotes OIG; refuse to build if the quote is not on the cited page
EX_NO, EX_PAGE = "A-02-23-01020", 8
EX_QUOTE = "a diagnosis of history of stroke (which does not map to an HCC) typically should have been used"
_ex_text = (ROOT / "sources" / f"{EX_NO}.txt").read_text(encoding="utf-8", errors="replace").split("\f")[EX_PAGE - 1]
assert EX_QUOTE in re.sub(r"\s+", " ", _ex_text.replace("’", "'")), f"example quote not found on {EX_NO} p.{EX_PAGE}"
ex_pdf = next(a["pdf_url"] for a in audits if a["report_no"] == EX_NO)
group_rows = sorted(bg.items(), key=lambda kv: -kv[1]["s"])

# ------------------------------------------------------------------------------------------------- index
mix = {}
for g in groups:
    mix.setdefault(g["report_no"], []).append(g)


def audit_body(a):
    gs = mix.get(a["report_no"], [])
    gm = "".join(f"<li>{E(g['norm'])}: {g['unsupported']} of {g['sampled']}</li>" for g in gs)
    org = E(a["organization"] or "")
    ctr = E(a["contracts"].replace(";", ", "))
    money = []
    if a["sample_overpayment"]:
        money.append(f"Sample: {E(a['sample_overpayment'])} ({pdf_page(a, a['sample_overpayment_page'])})")
    if a["estimated_overpayment"]:
        money.append(f"Estimate: {E(a['estimated_overpayment'])}, {E(a['estimate_kind'])} ({pdf_page(a, a['estimate_page'])})")
    if a["refund_recommended"]:
        money.append(f"Refund recommended: {E(a['refund_recommended'])} ({pdf_page(a, a['refund_page'])})")
    quotes = [f"<li>{lab} ({pdf_page(a, p)}): <span class=q>“{E(excerpt(q))}”</span></li>"
              for lab, q, p in (("Headline", a["headline_quote"], a["verified_by"]),
                                ("Sample overpayment", a["sample_overpayment_quote"], a["sample_overpayment_page"]),
                                ("Estimate", a["estimate_quote"], a["estimate_page"]), ("Refund", a["refund_quote"], a["refund_page"])) if q]
    notes = [x for x in (a["lookback_note"], a["partial_credit_note"], a["notes"]) if x]
    rate = 100 * int(a["unsupported_total"]) / int(a["sampled_total"])
    text = " ".join([a["organization"], a["report_no"], a["contracts"].replace(";", " ")]).lower()
    return f"""<tbody class=audit data-year="{a['issued'][:4]}" data-groups="{E('|'.join(g['norm'] for g in gs))}" data-resp="{E(a['plan_response'])}"
 data-status="{status_of(a)}" data-type="{E(a['audit_type'])}" data-text="{E(text)}">
<tr class=sum>
<td data-label="Issued" data-v="{a['issued']}">{a['issued']}</td>
<th scope=row data-label="Organization" data-v="{org.lower()}">{org}<br><span class=sub><a href="{E(a['page_url'])}">{E(a['report_no'])}</a>{' · ' + ctr if ctr else ''} · {E(a['audit_type'])}</span></th>
<td data-label="Payment years">{E(a['payment_years'].replace(';', ', '))}</td>
<td class=n data-label="Unsupported of sampled">{fmt(a['unsupported_total'])} of {fmt(a['sampled_total'])} {E(a['unit'])}s<br><span class=sub>{rate:.1f}% · {pdf_page(a, a['verified_by'])}{('<br>' + E(a['sample_note'])) if a.get('sample_note') else ''}</span></td>
<td class=money data-label="Money, as stated">{'<br>'.join(money) or '—'}</td>
<td data-label="Plan's response"><b>{E(a['plan_response'])}</b> ({pdf_page(a, a['plan_response_page'])})</td>
<td data-label="Recommendation status">{E(a['rec_status'] or 'not shown')}{('<br><span class=sub>OIG tracker: next update ' + ('was due ' if NU[a['report_no']] < CHECKED else 'expected by ') + NU[a['report_no']] + '</span>') if NU.get(a['report_no']) else ''}</td>
</tr>
<tr class=detail><td colspan=7><details><summary>Group mix ({len(gs)} groups), quotes and notes</summary>
<ul class=mix>{gm}</ul>
<p><b>Response ({pdf_page(a, a['plan_response_page'])}):</b> <span class=q>“{E(excerpt(a['plan_response_quote']))}”</span></p>
<ul>{''.join(quotes)}</ul>
{('<p><b>Acute stroke, why unsupported:</b> ' + '; '.join(E(r['category']) + ' ' + r['count'] + ((' (' + pdf_page(a, r['page']) + ')') if r['page'] else '') for r in ET_BY.get(a['report_no'], [])) + '</p>') if ET_BY.get(a['report_no']) else ''}
{('<p class=sub>How OIG chose the codes it tested: ' + pdf_page(a, SEL[a['report_no']]) + '.</p>') if SEL.get(a['report_no']) else ''}
<p class=sub>Extracted: {E(a['extract_method'])}{'. ' + E('; '.join(notes)) if notes else ''}</p>
</details></td></tr>
</tbody>"""


recon_rows = "".join(
    f"<tr><th scope=row>{E(r['toolkit_group'])}</th><td class=n>{fmt(r['toolkit_unsupported'])} of {fmt(r['toolkit_sampled'])}</td>"
    f"<td class=n>{fmt(r['ledger_unsupported'])} of {fmt(r['ledger_sampled'])}</td>"
    f"<td class='{'ok' if r['result'] == 'exact match' else 'warn'}'>{E(r['result'])}</td></tr>"
    for r in recon if r["filter"] == "a" and not r["toolkit_group"].startswith("ALL"))

grp_html = "".join(
    f"<tr><th scope=row>{E(k)}</th><td class=n>{len(v['r'])}</td><td class=n data-v='{v['s']}'>{fmt(v['s'])}</td><td class=n data-v='{v['u']}'>{fmt(v['u'])}</td>"
    f"<td class=n data-v='{100 * v['u'] / v['s']:.2f}'><span class=bar aria-hidden=true style='--w:{100 * v['u'] / v['s']:.1f}%'></span>{pct(v['u'], v['s'])}</td>"
    f"<td>{'yes' if tk_of.get(k) else 'no'}</td></tr>"
    for k, v in group_rows)


def opts(values, labels=None):
    return "".join(f'<option value="{E(v)}">{E((labels or {}).get(v, v))}</option>' for v in values)


g_opts = opts(sorted(bg))
y_opts = opts(sorted({a["issued"][:4] for a in audits}))
r_opts = opts(sorted({a["plan_response"] for a in audits}))
s_opts = opts([s for s in ("open", "mixed", "closed", "none") if any(status_of(a) == s for a in audits)],
              {"open": "all open", "mixed": "some open", "closed": "all closed", "none": "not shown"})
t_opts = opts(sorted({a["audit_type"] for a in audits}))


def sth(label, cls="", sort=True):
    c = f" class={cls}" if cls else ""
    return f"<th scope=col{c}>{'<button type=button>' + label + '</button>' if sort else label}</th>"


body = f"""
<h1>Medicare Advantage diagnosis-audit ledger</h1>
<p class=lede>A verified, quote-linked table of every HHS-OIG audit that tested Medicare Advantage organizations' high-risk
diagnosis codes against medical records. It reproduces both of OIG's own cross-audit figures exactly and links every number to
the PDF page it came from. It records what OIG's tracker shows about each recommendation since, so a reporter, compliance auditor
or policy analyst can cite any figure here and check it.</p>

<div class=example><b>What an unsupported code looks like.</b> For example, a patient's records show a stroke in the past, but the
plan submits a code for an <i>acute</i> (current) stroke. An acute-stroke code raises Medicare's risk-adjusted payment for that patient;
a code for a past stroke does not. OIG's audits target this pattern: an acute-stroke code on a doctor's record with no hospital stay
for a stroke, where, in OIG's words, "{EX_QUOTE}" (<a href="{E(ex_pdf)}#page={EX_PAGE}">{EX_NO}, p.{EX_PAGE}</a>). A finding means
the medical record did not support the code; it says nothing about intent.</div>

<div class=box><b>Reconciled with both of OIG's own cross-audit figures.</b>
<p style="margin:.4em 0"><b>1. Acute stroke, May 2026.</b> OIG's national audit (A-02-23-01020, p.8) says its {stk['ledger_reports']} single-plan reports issued by
September 2025 found {fmt(stk['toolkit_unsupported'])} of {fmt(stk['toolkit_sampled'])} acute-stroke codes unsupported. The ledger's single-plan reports issued by
2025-09-30 give {fmt(stk['ledger_unsupported'])} of {fmt(stk['ledger_sampled'])}, from {stk['ledger_reports']} reports: <b class={'ok' if stk['result'] == 'exact match' else 'warn'}>{E(stk['result'])}</b>.</p>
<p style="margin:.4em 0"><b>2. Eight groups, December 2023.</b> OIG's toolkit (A-07-23-01213, p.3) gives
8 high-risk groups, {fmt(tot_a['toolkit_unsupported'])} errors in {fmt(tot_a['toolkit_sampled'])} sampled codes "as of November 2023". Rebuilt from the
individual reports issued by 2023-11-30 (filter a), the ledger reproduces it <b class=ok>exactly in all {exact_a} groups and in total</b>.
Across all groups in those reports the rate is {all_a['result'].split(' - ')[0]}, beside the toolkit's "approximately 70 percent".
The second filter fixed in advance, payment years 2019 or earlier (filter b), <b class=warn>does not match</b>: it gives
{fmt(tot_b['ledger_unsupported'])} of {fmt(tot_b['ledger_sampled'])}, because it admits {late_n} reports issued after November 2023; across all groups it gives
{all_b['result'].split(' - ')[0]}, outside the 65–75% band. <a href="method.html#reconciliation">Both filters, with causes</a>.</p>
<details><summary>Show the 8 groups (filter a)</summary><div class=scroll><table><caption>Toolkit figure vs ledger, reports issued by 2023-11-30</caption>
<thead><tr>{sth('Toolkit group', sort=False)}{sth('Toolkit', 'n', False)}{sth('Ledger', 'n', False)}{sth('Result', sort=False)}</tr></thead><tbody>{recon_rows}</tbody></table></div></details></div>

<div class=stats>
<div class=stat><b>{N}</b><span>OIG audits in scope, issued {first} to {last} ({len(single)} single-plan, {len(nat)} national)</span></div>
<div class=stat><b>{fmt(tot_u)} of {fmt(tot_s)}</b><span>sampled enrollee-years (or enrollees) whose high-risk codes the medical records did not support. Pooled; not an MA-wide error rate</span></div>
<div class=stat><b>{rates[0]:.0f}%–{rates[-1]:.0f}%</b><span>range of the per-audit unsupported rates (median {med:.0f}%). Not comparable across plans: each audit tested a different mix of groups</span></div>
<div class=stat><b>{open_all} of {N}</b><span>audits whose recommendations all still show "Open" on OIG's report pages (checked {CHECKED}; {closed_all} all closed).
"Open" does not mean money was not recovered: CMS decides any overpayment through its own audit and appeal process (<a href="#next">why</a>)</span></div>
</div>

<div class=box><b>Data.</b> Every table here is a CSV file you can download and cite. Each figure carries its PDF page;
<code>tools/check.py</code> re-verifies them.<ul style="margin:.3em 0 0">
{''.join(f'<li><a href="{RAW}{f}">{f.split("/")[1]}</a>: {E(d)}</li>' for f, d in DATA_FILES)}</ul></div>

<h2 id="groups">By high-risk group</h2>
<p>All {N} audits pooled by group, ordered by sample size (click a column heading to re-sort). A group's rate pools audits of different
plans and years; it describes OIG's samples, which OIG drew from codes that its data mining had already flagged as likely wrong.</p>
<div class=scroll><table class=sortable><caption>Unsupported high-risk codes by group, all {N} audits pooled</caption>
<thead><tr>{sth('High-risk group')}{sth('Audits', 'n')}{sth('Sampled', 'n')}{sth('Unsupported', 'n')}{sth('Rate', 'n')}{sth("In OIG toolkit's 8 groups")}</tr></thead>
<tbody>{grp_html}</tbody></table></div>

<h2 id="why-stroke">Why the acute-stroke codes were unsupported</h2>
<p>Every report breaks down its unsupported acute-stroke codes in prose, e.g. "For 21 enrollee-years, the medical records indicated
in each case that the individual had previously had a stroke". Summed across all {len(ET_BY)} audits that tested acute stroke
({fmt(ET_N)} unsupported codes), by the wording of each finding:</p>
<div class=scroll><table><caption>Reasons OIG states for unsupported acute-stroke codes, {len(ET_BY)} audits pooled</caption>
<thead><tr><th scope=col>Reason, as OIG words it</th><th scope=col class=n>Codes</th><th scope=col class=n>Share</th></tr></thead><tbody>
{''.join(f"<tr><th scope=row>{E(c)}</th><td class=n>{fmt(ET_TOT[c])}</td><td class=n><span class=bar aria-hidden=true style='--w:{100 * ET_TOT[c] / ET_N:.1f}%'></span>{100 * ET_TOT[c] / ET_N:.1f}%</td></tr>" for c in ET_ORDER if ET_TOT.get(c))}
</tbody></table></div>
<p><b>How consistently it can be measured:</b> in {ET_FULL} of {len(ET_BY)} audits the stated reasons add up exactly to the report's
unsupported count, so nothing is left as "reason not stated". The share coded as a past stroke ranges from {ET_MIN:.0f}% to {ET_MAX:.0f}%
across audits (median {ET_MED:.0f}%). Without the national audit, which samples differently, the 41 single-plan audits give
{fmt(ET_SP_PAST)} of {fmt(ET_SP_N)} ({100 * ET_SP_PAST / ET_SP_N:.1f}%), so the finding does not rest on that audit. Each audit's
breakdown is in its row below.</p>
<p class=sub>These are OIG's stated reasons, sorted by rules and not by judgment
(<a href="{RAW}tools/error_types.py">tools/error_types.py</a>). "Not supported by the records" covers several kinds of finding, including
insufficient documentation. A medical-record review cannot show intent. Other groups are not yet broken down.</p>

<h2 id="audits">By audit</h2>
<p>Sorted by issue date. It can be re-sorted by date, organization or payment years, but not by rate, because rates are not comparable
across plans. Money figures are exactly as each report states them, with the PDF page. They are never added up across reports: OIG's
estimates are mostly lower confidence bounds, some refunds are limited by a lookback rule, and nothing here says what was repaid.
Open a row's details for its group mix, the plan's full response, and the quotes behind each figure.</p>
<form id=filters class=filters role=search aria-label="Filter the audits">
<label>Plan, report or contract<input name=q type=search placeholder="e.g. Humana, H2649, A-07-20" autocomplete=off></label>
<label>Tested this group<select name=g><option value="">any</option>{g_opts}</select></label>
<label>Year issued<select name=y><option value="">any</option>{y_opts}</select></label>
<label>Plan's response<select name=r><option value="">any</option>{r_opts}</select></label>
<label>Recommendations<select name=s><option value="">any</option>{s_opts}</select></label>
<label>Audit type<select name=ty><option value="">any</option>{t_opts}</select></label>
<button type=reset>Clear</button>
<output id=count aria-live=polite>{N} of {N} audits shown</output>
</form>
<div class="scroll tall"><table class="sortable audits"><caption>The {N} audits, by issue date</caption><thead><tr>
{sth('Issued')}{sth('Organization (report · contract)')}{sth('Payment years')}{sth('Unsupported of sampled', 'n', False)}{sth('Money, as stated', sort=False)}{sth("Plan's response", sort=False)}{sth('Recommendation status', sort=False)}</tr></thead>
{''.join(audit_body(a) for a in audits)}</table></div>

<h2 id="limits">What this does and does not show</h2>
<ul>
<li><b>An unsupported code is not fraud.</b> OIG found that the medical records did not support the code. Intent is a separate
legal question. OIG notes that many errors are real conditions coded at the wrong status, such as a history of stroke coded as an acute stroke.</li>
<li><b>These are not error rates for Medicare Advantage coding in general.</b> OIG chose the codes by data mining because they were
likely to be wrong, then sampled within those groups.</li>
<li><b>Headline rates are not comparable across plans.</b> Each audit tested a different mix of groups (see each row's details), and some
groups (acute stroke, breast cancer) run near 100% while others (major depressive disorder, vascular claudication) run far lower.
The table is sorted by date and cannot be sorted by rate, for that reason.</li>
<li><b>Plans usually disputed the findings or the method.</b> Only {sum(a['plan_response'] == 'agreed' for a in audits)} of the {N} responses agree outright; each row quotes the response.</li>
<li><b>"Open" or "closed" in OIG's tracker is not money recovered</b>, unless the source says so. Nothing on this page reports repayment.</li>
<li><b>Money is never summed.</b> Estimates are mostly the lower limit of a 90% confidence interval, and refunds after a 2023 CMS rule
are limited for payment years before 2018.</li>
<li><b>Unit.</b> Single-plan audits count enrollee-years with one high-risk HCC each; the national stroke audit counts enrollees.
The toolkit says "diagnosis codes". The exact reconciliation shows its counts are the same sampled items.</li>
</ul>

<h2 id="related">Related, not in the ledger</h2>
<p>Read and excluded by the scope test (an Objective naming selected or high-risk codes <i>and</i> a sample drawn by high-risk group), and audits not yet issued:</p>
<ul>{''.join(f"<li>{('<a href=' + chr(34) + E(r['url']) + chr(34) + '>' + E(r['report_no']) + '</a>') if r['url'] else E(r['report_no'])} {E(r['issued'])}: {E(r['title'])}. <span class=sub>{E(r['decision'])}: {E(r['reason'])}</span></li>" for r in related)}</ul>
"""
body += f"""
<h2 id="next">Open questions and next steps</h2>
<p>Each item below is here because it could produce something people other than the maintainer would use. An adversarial review
on 2026-12-22 tested each one. Status is kept current with the weekly check.</p>
<ol>
<li><b>Error types within each group, across all audits.</b> <i>Done for acute stroke</i>
(<a href="#why-stroke">above</a>): {100 * ET_TOT.get("past condition coded as current", 0) / ET_N:.0f}% of unsupported acute-stroke codes were a past stroke coded as current.
<i>Next:</i> the other groups, with the same rules and the same sum check. For each group, each report says how many unsupported codes were
a past condition coded as current (e.g. a history of stroke coded as an acute stroke), how many had no support in the records, and
how many had records that could not be found. OIG's toolkit already names the code that should usually have been used. Summing these subtotals across the 41 single-plan reports, with a
rule-based parser whose subtotals must add up to each group's unsupported count, would put numbers on OIG's explanation. It cannot show
intent. <i>Users:</i> MA coding-compliance and chart-review staff; CMS and MedPAC analysts of coding guidance. <i>Cost:</i> about an hour, no
language model. <i>Status:</i> done for acute stroke; other groups not started.</li>
<li><b>Why the recommendations stay open.</b> CMS, not OIG, decides whether an overpayment exists and recovers it. Plans can appeal
(42 CFR 422.311, cited in {n_311} of the {N} reports). The 2023 rule allowing CMS to extrapolate audit findings was vacated by a federal court on
2025-09-25 (N.D. Tex.); the government's appeal (5th Cir. No. 25-11293) was pending when last checked. OIG's tracker gives an
expected-update date for each open recommendation, now shown in each row: the latest dates run from {nu_first} to {nu_last}
({sum(1 for v in NU.values() if v and v < CHECKED)} of them had already passed on {CHECKED}). Each recommendation is recorded by OIG's own ID (e.g. 24-A-07-044.01) in
<a href="{RAW}data/recommendations.csv"><code>recommendations.csv</code></a>. Every change is recorded with its date in
<a href="{RAW}data/recommendation_history.csv"><code>recommendation_history.csv</code></a>, and every weekly check in
<a href="{RAW}data/check_log.csv"><code>check_log.csv</code></a>. Closed recommendations carry OIG's closing date. The record starts at a
baseline: the first observation is {CHECK_FIRST}. Only one audit's recommendations have closed so far, so how long recommendations stay
open cannot yet be analysed; that needs more observations. <i>Users:</i> congressional and policy staff, reporters. <i>Status:</i> running weekly.</li>
<li><b>CMS's response to the national stroke recommendation.</b> OIG recommended that CMS put in place a procedure to prevent
overpayments when an acute-stroke code is submitted on a physician record and the enrollee has no acute-stroke diagnosis on a hospital
record that year (A-02-23-01020, p.13). CMS took no position (p.14). The weekly check will show when OIG's tracker records CMS action.
<i>Users:</i> policy staff. <i>Status:</i> running weekly.</li>
<li><b>CMS's own audits of the same contracts.</b> CMS publishes a total overpayment for each contract it audited for payment years 2011–2015,
and lists of the contracts it audited for 2018–2024. Most of this ledger's contracts appear in those files. The two programs sample
differently: CMS takes random enrollees with any condition, while OIG takes codes it had already flagged as likely wrong. So a side-by-side
comparison is context, not a comparison of error rates. The weekly check opens an issue when CMS posts new results. <i>Users:</i> researchers.
<i>Status:</i> watching.</li>
<li><b>What CMS actually collected.</b> Only CMS's records can say whether money was recovered on these 42 audits. A FOIA request is
the route; it is slow and uncertain, and it has not been filed. <i>Users:</i> reporters, oversight staff. <i>Status:</i> not started.</li>
</ol>
<p class=sub>Considered and dropped after review:</p>
<ul class=sub>
<li>Audit-to-enforcement timelines: the 2026 False Claims Act settlements with Aetna and Independence Blue Cross concern other programs
and years than OIG's audits.</li>
<li>A language model to extract error types: the reports' wording is regular enough for rules.</li>
<li>A collections base rate taken from a 2022 OIG review: that review covered other Medicare audits.</li>
</ul>
<p class=sub>Suggestions are welcome as <a href="{REPO}/issues">issues</a>.</p>
"""
page("index.html", "MA diagnosis-audit ledger", f"{N} HHS-OIG audits of Medicare Advantage high-risk diagnosis codes in one table, reconciled exactly with OIG's own toolkit figure.", body)

# ------------------------------------------------------------------------------------------------- method
def recon_table(f):
    return "".join(
        f"<tr><th scope=row>{E(r['toolkit_group'])}</th><td class=n>{(E(r['toolkit_unsupported']) + ' of ' + E(r['toolkit_sampled'])) if r['toolkit_sampled'] else '—'}</td>"
        f"<td class=n>{fmt(r['ledger_unsupported'])} of {fmt(r['ledger_sampled'])}</td><td class=n>{E(r['ledger_reports'])}</td>"
        f"<td class='{'ok' if r['result'].startswith(('exact', ) ) or 'inside' in r['result'] else 'warn'}'>{E(r['result'])}</td>"
        f"<td>{E(r['cause'])}{('<br><span class=sub>' + E(r['cause_test']) + '</span>') if r['cause_test'] and r['result'] == 'mismatch' else ''}</td></tr>"
        for r in recon if r["filter"] == f)


log = (D / "enumeration_log.md").read_text(encoding="utf-8")
cand = len(rows("candidates.csv"))
mbody = f"""
<h1>Method</h1>
<p class=sub>How the {N} audits were found, which were kept, how the figures were taken out, and how they were checked.</p>

<h2>1. Enumeration: from OIG's own listing only</h2>
<p>Every report came from <a href="https://oig.hhs.gov/reports/all/">oig.hhs.gov/reports/all/</a>, which is server-rendered. The filter names and values were read from the
page's own form HTML. The text-search box was <b>not</b> used: it is ignored server-side, so a search result can never
show that something is absent. All 293 pages of Audit-type reports (5,856 reports, every agency) were read at one request
per second and cached. A title screen picked {cand} candidates to <i>read</i>, and each report's own Objective section and
sample design then decided scope. No report number was guessed.</p>
<h3>Controls</h3>
<ul>
<li><b>Known-answer:</b> A-07-20-01198 (MediGold) and A-02-22-01001 (Humana H2649), fixed in advance, both found. No pre-2019 report of
this design exists; older reports back to 1990 are in the listing.</li>
<li><b>Null, fixed in advance: failed as specified.</b> CMS reports with a 1990 date range were expected to return 0 and returned 15.
OIG really does hold 1990 reports; the control's assumption was wrong. It is recorded as failed, not re-specified. Supplementary
nulls (CMS 1970–1979, a 2030 date range, an agency value not in the form) each return 0.</li>
<li><b>Second paths:</b> the listing's own <code>managed-care</code> filter (the same 51 candidates), OIG's three work-plan series pages
(every completed project is in the ledger; 4 active projects have no report yet), and a <code>site:oig.hhs.gov</code> search. No report was found only by a second path.</li>
</ul>
<p>Full log: <a href="{REPO}/blob/main/data/enumeration_log.md"><code>data/enumeration_log.md</code></a>.</p>

<h2>2. Scope: decided from each report's Objective and sample design</h2>
<p>A report is in the ledger only if its Objective names selected, specific or high-risk diagnosis codes <b>and</b> its sample is drawn by
high-risk group. That keeps the 2019–2026 "specific diagnosis codes" series and the 2026 national acute-stroke audit, whose whole sample is
one high-risk group. It excludes the 2012–2013 risk-adjustment validation audits and eight 2021–2024 audits of "200 enrollees with at least one HCC".
Their Objectives name no specific codes and their samples are not split by group. It also excludes a 2020 audit of codes from
traditional-Medicare physicians. Each decision and its reason: <a href="{REPO}/blob/main/data/scope.csv"><code>data/scope.csv</code></a>.</p>

<h2>3. Extraction: by rule, two paths to each count</h2>
<p>Each PDF was converted to text three ways with <code>pdftotext</code>: plain for prose, <code>-layout</code>, and <code>-raw</code>. The
<code>-layout</code> mode scrambles most results tables, so it is kept for reference only. The <code>-raw</code> mode gives one row per group.
The per-group counts come from each report's appendix "Sample Details and Results" table. A report is extracted automatically only when its group rows add up to its own
headline ("for X of the Y sampled enrollee-years"). Some reports print one table per payment year; those are summed by group. A report that fails goes to a hand list and is read from the PDF page:
<b>{auto} reports were extracted automatically, {N - auto} by hand, 0 left unextracted.</b> A random sample of 3 automatic rows was
checked against the PDF pages; all matched. Money is quoted exactly as stated, with its page. No model or AI call reads the reports.</p>

<h2>4. Checks</h2>
<p><code>tools/check.py</code> exits non-zero if any hard check fails:</p>
<ul><li>the sha256 of every source file;</li>
<li>the groups summing to the headline for every report;</li>
<li>every rate recomputed from counts;</li>
<li>every cited page existing, with each quote found on its page;</li>
<li>every group name present in <code>data/group_map.csv</code>, which was written before extraction.</li></ul>
<p>The group-map check caught a real parser bug before release (see <a href="corrections.html">corrections</a>).</p>

<h2 id="reconciliation">5. Reconciliation with the toolkit (never graded, always published)</h2>
<p>Only an exact match counts as a pass. Two filters were fixed before the data was seen: (a) reports issued on or before 2023-11-30;
(b) reports whose payment years are all 2019 or earlier. The 65–75% band for "approximately 70 percent" was also fixed in advance.</p>
<h3>Filter (a): issued on or before 2023-11-30</h3>
<div class=scroll><table><caption>Toolkit figure vs ledger, filter (a): reports issued by 2023-11-30</caption><thead><tr><th scope=col>Group</th><th scope=col class=n>Toolkit</th><th scope=col class=n>Ledger</th><th scope=col class=n>Reports</th><th scope=col>Result</th><th scope=col>Cause</th></tr></thead><tbody>{recon_table('a')}</tbody></table></div>
<h3>Filter (b): payment years all ≤ 2019</h3>
<div class=scroll><table><caption>Toolkit figure vs ledger, filter (b): payment years all 2019 or earlier</caption><thead><tr><th scope=col>Group</th><th scope=col class=n>Toolkit</th><th scope=col class=n>Ledger</th><th scope=col class=n>Reports</th><th scope=col>Result</th><th scope=col>Cause</th></tr></thead><tbody>{recon_table('b')}</tbody></table></div>
<h3>Second benchmark: OIG's stroke total (A-02-23-01020, p.8)</h3>
<p>OIG's national stroke audit says that, as of September 2025, its 34 single-plan reports found 1,146 of 1,185 acute-stroke codes unsupported.
The rule applied is OIG's own wording: single-plan reports issued on or before 2025-09-30, in the acute-stroke group. It was written down on 2026-12-22,
after an adversarial review had already computed the match, so it was not fixed in advance the way filters (a) and (b) were.</p>
<div class=scroll><table><caption>OIG's stroke figure vs ledger</caption><thead><tr><th scope=col>Group</th><th scope=col class=n>OIG</th>
<th scope=col class=n>Ledger</th><th scope=col class=n>Reports</th><th scope=col>Result</th><th scope=col>Cause</th></tr></thead>
<tbody>{recon_table('s')}</tbody></table></div>
<p>The toolkit's footnote 2 says its audits span payment years 2013–2019. The reports issued by 2023-11-30 cover 2013–2018 only.
That difference is reported, not resolved. No later revision of the toolkit was found in OIG's listing (checked {CHECKED}).</p>

<h2>6. Recommendation status</h2>
<p>Read from each report's own page, most recently on {CHECKED} ("Recommendation Details": e.g. "Open Unimplemented"), as a count of recommendations per status.
A status is not evidence that money was or was not recovered. {blank_status} reports show no status.</p>

<h2 id="kept-current">7. Kept current</h2>
<p>A job on GitHub re-reads OIG's own sources every week (<code>tools/monitor.py</code>). Each run first repeats a known-answer control
(MediGold must appear in the listing for its issue date) and a null control (a 2030 date range must return nothing). If either fails,
the run changes nothing and alerts the maintainer.</p>
<ul>
<li>Changes to recommendation status, new active audits in OIG's work plan and the "last checked" date are published automatically, and
only if every hard check passes. Status changes are kept with their dates in <a href="{REPO}/blob/main/data/status_history.csv"><code>data/status_history.csv</code></a>.</li>
<li>A newly issued report is downloaded and extracted by rule, and given a <i>proposed</i> scope decision. It is published only after a person
reviews it in a pull request. On the 57 reports already classified by hand, the proposer agrees with every decision, but it was tuned on those
reports, so it remains a proposal.</li>
<li>A changed PDF, a new OIG toolkit, or a work-plan project marked completed but not found in the listing opens an issue for a person.</li>
</ul>
<p>The same job watches <a href="https://www.cms.gov/data-research/monitoring-programs/medicare-advantage-risk-adjustment-data-validation-radv-program/radv-documents-data">CMS's
RADV documents page</a> and opens an issue when CMS posts a new file. A new results file matters most, because it would let readers set
CMS's findings for the same contracts beside OIG's. Last check: {CHECKED}.</p>
"""
page("method.html", "Method · MA diagnosis-audit ledger", "How the audits were enumerated, scoped, extracted and checked, and the full reconciliation with OIG's toolkit.", mbody)

# ------------------------------------------------------------------------------------------------- corrections
cbody = f"""
<h1>Corrections</h1>
<p>Any error found after publication is listed here, with the date, the old and new values, and the cause. Report one by opening an
issue at <a href="{REPO}/issues">{REPO.replace('https://', '')}/issues</a>.</p>
<h2>Since publication</h2>
<ul>
<li><b>2026-12-22, update, no figure changed.</b> A later search found OIG work-plan series SRS-A-27-004 (announced 2026-12-10), with one
active audit, OAS-26-04-139. It is added to "not yet issued". The About page now credits two earlier partial compilations by vendors.
The page layout was revised after a design review.</li>
<li><b>2026-12-22, figure corrected: the national audit's denominator.</b> The ledger showed the national stroke audit
(A-02-23-01020) as 97 unsupported of 100 sampled. OIG drew 100 enrollees, but 3 were not in an MA coordinated care or private
fee-for-service plan and were not reviewed (p.8, footnote 12). All 97 reviewed were unsupported (p.10). The hand entry had taken a
sentence about the review's scope as the finding. An external review spotted the error; a search of the other 41 reports found no
similar exclusion. Before and after:
<ul><li>national audit: 97 of 100 (97.0%) became 97 of 97 (100%);</li>
<li>all audits pooled: 7,895 of 10,322 became 7,895 of 10,319 (76.5% either way);</li>
<li>acute-stroke group: 1,419 of 1,465 (96.9%) became 1,419 of 1,462 (97.1%);</li>
<li>top of the per-audit range: 97% became 100%.</li></ul>
Unchanged: both reconciliations with OIG's figures (neither includes this audit) and the 65.8% error-type finding, whose denominator is
unsupported codes.</li>
<li><b>2026-12-22, wording corrected.</b> The README called OIG's 2023 toolkit "OIG's only cross-audit figure". OIG published a second one,
in its May 2026 national stroke audit (A-02-23-01020, p.8): 1,146 of 1,185 acute-stroke codes across 34 reports. An adversarial review
found it. The ledger reproduces it exactly, and both figures are now shown on the front page.</li>
</ul>
<h2>Found and fixed before publication ({PUBLISHED})</h2>
<ul>
<li><b>A group name carried footnote text.</b> In WellCare (A-04-19-07084) a footnote prints between table rows, and the parser read it
into the next group's name. <code>check.py</code> failed on the unmapped name. Before the fix, the toolkit reconciliation was short by
exactly that row (39 of 50 mis-keyed codes). The parser was fixed and the filter was left as it was. After the fix, all 8 groups match exactly.</li>
<li><b>Payment years read from the wrong sentence.</b> The first rule matched "payment years 2018 and forward" in the extrapolation-rule text,
which gave 2018 for audits of earlier years. It now reads the audit-period sentence. Filter (b) depends on this field.</li>
<li><b>Refund figures taken from plans' comment letters.</b> The first rule searched sentence by sentence. OIG's recommendation
lists have no full stops, so the rule skipped them and matched a later figure in the plan's appended letter (e.g. Blue Care Network, UPMC).
For five reports it found nothing. The rule now searches OIG's own page text, and every refund comes from OIG's summary or brief page.</li>
<li><b>A footnote marker glued to a count.</b> In Coventry (A-02-22-01020) the text extract reads "2842" for "28" with footnote 42. The row
was read by hand: the prose says 28 of 30, and the headline confirms it.</li>
<li><b>The pre-registered null control failed as specified</b> (see <a href="method.html">method</a>, §1). It is kept as failed.</li>
</ul>
"""
page("corrections.html", "Corrections · MA diagnosis-audit ledger", "Corrections to the Medicare Advantage diagnosis-audit ledger, with dates and causes.", cbody)

# ------------------------------------------------------------------------------------------------- about
abody = f"""
<h1>About &amp; disclosure</h1>
<h2>Who made this</h2>
<p>An independent compilation by the owner of <a href="https://pon00050.github.io/">pon00050.github.io</a>. It is not affiliated with HHS-OIG, CMS,
any Medicare Advantage organization, any law firm or any coding vendor. No one paid for it, and the author holds no position for or against any
plan named here.</p>
<h2>How it was made</h2>
<p>The code that fetches, extracts and checks the reports was written with an AI coding assistant (Claude, by Anthropic). The assistant does
not read or summarize the reports for the data: every figure is taken from OIG's PDF text by stated rules, or by hand from a cited page, and
is checked by <code>tools/check.py</code>. The method page lists every step and control.</p>
<h2>Earlier compilations</h2>
<p>As of 2026-12-22 we found no complete compilation of these audits, by OIG or anyone else. Two vendor pages tabulate parts of the series:</p>
<ul>
<li><a href="https://www.vbcriskanalytics.com/insights/insights-radv-audit-findings-diagnosis-code-validation">VBC Risk Analytics</a> (updated 2026-06-10)
tabulates 10 audits published in 2024–2025, with per-plan rates, estimates and per-category tables. It includes two audits this ledger excludes
by its scope test (MMM Healthcare and EmblemHealth, whose samples are not drawn by high-risk group).</li>
<li><a href="https://www.raapidinc.com/blogs/high-risk-diagnosis-codes-oig-audits-acute-stroke-acute-mi-active-cancer/">RAAPID</a> (2026-09-09)
gives one plan's group table (Priority Health), the national stroke audit's record outcomes, and the toolkit's totals.</li>
</ul>
<p>Both sell risk-adjustment software. This ledger differs in covering all 42 audits from 2019 to 2026, citing the PDF page for every figure,
quoting each plan's response, recording recommendation status, and reconciling the reports exactly with OIG's toolkit figure.
A search of KFF, MedPAC, Health Affairs, JAMA and working papers found no comparable table; a search can miss things.
If you know of an earlier compilation, please open an issue and we will credit it here.</p>
<h2 id="cite">How to cite</h2>
<p>pon00050 (2026). <i>Medicare Advantage diagnosis-audit ledger</i> [dataset]. {BASE} (data as checked against OIG's sources on
{CHECKED}). For an exact version, cite the repository commit; the data files are in <a href="{REPO}/tree/main/data"><code>data/</code></a>
and the repository's <a href="{REPO}/blob/main/CITATION.cff"><code>CITATION.cff</code></a> holds the same details.</p>
<h2>Sources and licence</h2>
<p>All findings are HHS-OIG's, from its public reports, which are works of the U.S. Government. Each row links its report. The compiled data and
code are in the <a href="{REPO}">repository</a>; see its LICENSE file.</p>
<h2>Named organizations</h2>
<p>Each plan is named because a public OIG audit report names it. Each row quotes the plan's own response as OIG printed it. An unsupported code is
not an allegation of fraud.</p>
<h2 id="visit-counts">Visit counts</h2>
<p>This site counts page views with <a href="https://www.goatcounter.com/">GoatCounter</a>. It records the page, the referring site, the browser
and screen size, and a country derived from the IP address. It sets no cookies and does not store IP addresses. The counts are used only to see which
pages are read.</p>
"""
page("about.html", "About and disclosure · MA diagnosis-audit ledger", "Who made the Medicare Advantage diagnosis-audit ledger, how, and what the site records.", abody)

# ------------------------------------------------------------------------------------------------- README answer block
answer = f"""1. **{N} OIG audits** are in scope, issued {first} to {last}: {len(single)} of single plans and {len(nat)} national audit(s)
   of acute stroke codes. They were found by paging OIG's own report listing in full, never by search, and new ones are
   picked up by a weekly job (see "Kept current automatically").
2. In those audits, the medical records did not support the sampled high-risk codes for **{fmt(tot_u)} of {fmt(tot_s)}**
   sampled enrollee-years (or enrollees). That pools very different samples, and it is **not** an MA-wide error rate: OIG
   chose these codes because data mining flagged them as likely wrong.
3. **The ledger reproduces both of OIG's own cross-audit figures exactly.** OIG's May 2026 stroke audit counts
   {fmt(stk['toolkit_unsupported'])} of {fmt(stk['toolkit_sampled'])} acute-stroke codes unsupported across its single-plan reports, and the ledger gives the same. The December 2023 toolkit (A-07-23-01213) gives
   **{fmt(tot_a['toolkit_unsupported'])} of {fmt(tot_a['toolkit_sampled'])}** for 8 groups "as of November 2023". Rebuilt from the reports issued by 2023-11-30, the ledger
   matches it in every group and in total; across all groups in those reports the rate is {all_a['result'].split(' - ')[0]}.
4. Per-audit rates run from {rates[0]:.0f}% to {rates[-1]:.0f}%. **They are not comparable across plans**, because each audit tested a
   different mix of groups.
5. Money is quoted exactly as each report states it, with the page, and is **never added up**. On {CHECKED}, OIG's
   report pages showed every recommendation still "Open" for {open_all} of the {N} audits."""
rd = ROOT / "README.md"
rt = rd.read_text(encoding="utf-8")                # universal newlines: any CRLF becomes LF on the way in
rt = re.sub(r"(<!-- answer:start[^>]*-->\n).*?(<!-- answer:end -->)", lambda m: m.group(1) + answer + "\n" + m.group(2), rt, flags=re.S)
rd.write_text(rt, encoding="utf-8", newline="\n")

# ------------------------------------------------------------------------------------------------- sitemap
sm = "".join(f"<url><loc>{BASE}{'' if f == 'index.html' else f}</loc><lastmod>{CHANGED}</lastmod></url>" for f, _ in PAGES)
(ROOT / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>\n', encoding="utf-8", newline="\n")
print("wrote", ", ".join(f for f, _ in PAGES), "sitemap.xml")
