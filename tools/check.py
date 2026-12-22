#!/usr/bin/env python
"""check.py - the one check for the Medicare Advantage diagnosis-audit ledger.

    python -I -B -X utf8 tools/check.py           # hard checks (exit 1 on any failure) + reconciliation (never fails)
    python -I -B -X utf8 tools/check.py --sums    # (release time only) rewrite SHA256SUMS

Standard library only. No network. It reads only the saved files: data/*.csv and the .txt extracts in sources/, so it
needs neither pdftotext nor OIG's servers.

HARD checks (any failure exits non-zero):
  1. every file in sources/ matches sources/MANIFEST.csv, and every ledger row has its PDF and .txt there;
  2. per report, the sum over groups of sampled and unsupported equals the report's headline totals (two paths to one
     number), and unsupported <= sampled everywhere;
  3. every rate is recomputed from counts (no stored rate is trusted);
  4. every `verified_by` page exists in the report's .txt, and the quoted headline, money and response text is found
     on that page (whitespace-normalised);
  5. every group name in data/groups.csv appears in data/group_map.csv;
  6. every file listed in SHA256SUMS matches, when SHA256SUMS exists;
  7. the headline numbers in README.md equal the numbers recomputed from data/audits.csv;
  8. no published authored file carries a local path or a personal mail address;
  9. the acute-stroke error types (data/error_types.csv) add up to each report's unsupported count, quotes on their pages.

RECONCILIATION (always exits 0): the toolkit's "Errors in High-Risk Groups as of November 2023" figure is compared
with the ledger under two filters fixed in advance (PLAN.md, change 3):
  (a) reports issued on or before 2023-11-30;
  (b) reports whose payment years are all <= 2019, any issue date.
Only an exact match is a pass. Each mismatch is written to data/reconciliation.csv with its diagnosed cause from
data/reconciliation_causes.csv (written by hand after the bug hunt; a mismatch with no diagnosis says so).
The ~70 percent control: all groups, each filter, band fixed in advance at 65-75 percent.
"""
import csv, hashlib, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
D, S = ROOT / "data", ROOT / "sources"
FAIL = []


def check(ok, label, detail=""):
    print(("  PASS  " if ok else "  FAIL  ") + label + (f"  [{detail}]" if detail else ""))
    if not ok:
        FAIL.append(label)


def rows(name):
    with open(D / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def norm(s):
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", "-").replace(" ", " ").replace("ﬁ", "fi").replace("ﬂ", "fl")
    s = re.sub(r"-\s*\n\s*", "-", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def pages(txt_path):
    """pdftotext separates PDF pages with form feeds: page n is element n-1."""
    return txt_path.read_text(encoding="utf-8", errors="replace").split("\f")


def safe(no):
    return re.sub(r"[^A-Za-z0-9-]", "_", no)


def pct(u, s):
    return 100.0 * u / s if s else float("nan")


# ----------------------------------------------------------------------------------------------- hard checks
def step_manifest(audits):
    print("[1] sources/MANIFEST.csv")
    man = {r["file"]: r for r in csv.DictReader(open(S / "MANIFEST.csv", encoding="utf-8"))}
    present = {p.name for p in S.iterdir() if p.is_file() and p.name != "MANIFEST.csv"}
    bad = [f for f, r in man.items() if f not in present or sha(S / f) != r["sha256"]]
    check(not bad, f"{len(man)} manifest entries match their sha256", str(bad[:5]))
    check(not (present - set(man)), "no file in sources/ is missing from the manifest", str(sorted(present - set(man))[:5]))
    need = [f"{safe(a['report_no'])}{ext}" for a in audits for ext in (".pdf", ".txt")]
    miss = [n for n in need if n not in man]
    check(not miss, f"every ledger row ({len(audits)}) has its PDF and .txt in the manifest", str(miss[:5]))


def step_sums(audits, groups):
    print("[2] sum of groups = headline (two paths), unsupported <= sampled")
    by = {}
    for g in groups:
        by.setdefault(g["report_no"], []).append(g)
    for a in audits:
        gs = by.get(a["report_no"], [])
        s, u = sum(int(g["sampled"]) for g in gs), sum(int(g["unsupported"]) for g in gs)
        ok = gs and s == int(a["sampled_total"]) and u == int(a["unsupported_total"])
        check(ok, f"{a['report_no']}: {len(gs)} groups sum to {a['unsupported_total']}/{a['sampled_total']}",
              f"groups give {u}/{s}")
    over = [f"{g['report_no']}:{g['group_as_written']}" for g in groups if int(g["unsupported"]) > int(g["sampled"])]
    check(not over, "unsupported <= sampled in every group", str(over[:5]))
    orphan = sorted({g["report_no"] for g in groups} - {a["report_no"] for a in audits})
    check(not orphan, "every group row belongs to a ledger report", str(orphan))


def step_rates(audits, groups):
    print("[3] rates recomputed from counts")
    bad = []
    for a in audits:
        if a.get("headline_pct_stated"):           # a percentage the report itself prints, if any
            r = pct(int(a["unsupported_total"]), int(a["sampled_total"]))
            if round(r) != round(float(a["headline_pct_stated"])):
                bad.append(f"{a['report_no']} stated {a['headline_pct_stated']} computed {r:.1f}")
    check(not bad, "every rate a report states equals the rate recomputed from its counts", "; ".join(bad[:5]))
    tu = sum(int(a["unsupported_total"]) for a in audits)
    ts = sum(int(a["sampled_total"]) for a in audits)
    gu = sum(int(g["unsupported"]) for g in groups)
    gs = sum(int(g["sampled"]) for g in groups)
    check((tu, ts) == (gu, gs), "ledger total by audits = ledger total by groups", f"{tu}/{ts} vs {gu}/{gs}")
    print(f"      ledger: {tu} of {ts} sampled items unsupported = {pct(tu, ts):.1f}% (pooled; see caveats)")


QUOTE_FIELDS = [("headline_quote", "verified_by"), ("sample_overpayment_quote", "sample_overpayment_page"),
                ("estimate_quote", "estimate_page"), ("refund_quote", "refund_page"),
                ("plan_response_quote", "plan_response_page")]


def step_pages(audits, groups):
    print("[4] verified_by pages exist and carry the quoted text")
    miss = []
    for a in audits:
        t = S / f"{safe(a['report_no'])}.txt"
        if not t.exists():
            miss.append(f"{a['report_no']}: no .txt")
            continue
        pg = pages(t)
        for qf, pf in QUOTE_FIELDS:
            q, p = a.get(qf, ""), a.get(pf, "")
            if not q and not p:
                continue
            if not p.isdigit() or not (1 <= int(p) <= len(pg)):
                miss.append(f"{a['report_no']} {pf}={p!r} (pdf has {len(pg)} pages)")
                continue
            if q and norm(q) not in norm(pg[int(p) - 1]):
                miss.append(f"{a['report_no']} {qf} not on page {p}")
    for g in groups:
        t = S / f"{safe(g['report_no'])}.txt"
        p = g["page"]
        if not t.exists() or not p.isdigit() or not (1 <= int(p) <= len(pages(t))):
            miss.append(f"{g['report_no']} group {g['group_as_written']} page {p}")
    check(not miss, "every cited page exists and every quote is found on its page", "; ".join(miss[:6]))


def step_map(groups, gmap):
    print("[5] group names are mapped")
    known = {m["group_as_written"].strip().lower() for m in gmap}
    un = sorted({g["group_as_written"] for g in groups if g["group_as_written"].strip().lower() not in known})
    check(not un, "every group name in groups.csv is in group_map.csv", str(un[:8]))


def step_release_sums():
    p = ROOT / "SHA256SUMS"
    if not p.exists():
        print("[6] SHA256SUMS not written yet (release time)")
        return
    print("[6] SHA256SUMS")
    bad = []
    for ln in p.read_text(encoding="utf-8").splitlines():
        h, rel = ln.split("  ", 1)
        f = ROOT / rel
        if not f.exists() or sha(f) != h:
            bad.append(rel)
    check(not bad, "every file in SHA256SUMS matches", str(bad[:5]))


def step_error_types(audits, groups, gmap):
    print("[9] acute-stroke error types: categories + reason not stated = unsupported, quotes on their pages")
    if not (D / "error_types.csv").exists():
        check(False, "data/error_types.csv exists (run tools/error_types.py)")
        return
    et = rows("error_types.csv")
    nmap = {m["group_as_written"].strip().lower(): m["normalized_group"] for m in gmap}
    want = {g["report_no"]: int(g["unsupported"]) for g in groups if nmap[g["group_as_written"].strip().lower()] == "Acute stroke"}
    got = {}
    for r in et:
        got[r["report_no"]] = got.get(r["report_no"], 0) + int(r["count"])
    bad = [f"{n}: {got.get(n)} vs {u}" for n, u in want.items() if got.get(n) != u]
    check(not bad and set(got) == set(want), f"{len(want)} reports: error-type counts add up to each report's unsupported acute-stroke count", "; ".join(bad[:5]))
    check(all(int(r["count"]) > 0 for r in et), "no zero or negative error-type count")
    miss = []
    for r in et:
        if r["category"] == "reason not stated":
            continue
        pg = pages(S / f"{safe(r['report_no'])}.txt")
        if not r["page"].isdigit() or norm(r["quote"])[:60] not in norm(pg[int(r["page"]) - 1]):
            miss.append(f"{r['report_no']} p.{r['page']}")
    check(not miss, "every error-type quote is found on its cited page", "; ".join(miss[:5]))


def step_hygiene():
    print("[8] path and mail hygiene in authored files")
    pat = re.compile(r"([A-Za-z]:[\\/]Users|/c/Users|[\w.+-]+@(?:gmail|outlook|yahoo)\.com)", re.I)
    hits = []
    for rel in release_files():
        p = ROOT / rel
        if rel.startswith("sources/") or p.suffix not in (".py", ".md", ".csv", ".html", ".xml", ".txt", "") or "pat = re.compile" in rel:
            continue
        for i, ln in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if pat.search(ln) and "pat = re.compile" not in ln:
                hits.append(f"{rel}:{i}")
    check(not hits, "no local path or personal mail address in any published authored file", ", ".join(hits[:8]))


def step_readme(audits):
    print("[7] README numbers equal the data")
    t = (ROOT / "README.md").read_text(encoding="utf-8")
    n = len(audits)
    s, u = sum(int(a["sampled_total"]) for a in audits), sum(int(a["unsupported_total"]) for a in audits)
    rates = [100 * int(a["unsupported_total"]) / int(a["sampled_total"]) for a in audits]
    op = sum(1 for a in audits if a["rec_status"] and all(x.startswith("Open") for x in a["rec_status"].split("; ")))
    first, last = min(a["issued"] for a in audits), max(a["issued"] for a in audits)
    want = [f"**{n} OIG audits**", f"issued {first} to {last}", f"**{u:,} of {s:,}**",
            f"from {min(rates):.0f}% to {max(rates):.0f}%", f"for {op} of the {n} audits",
            f"{sum(a['audit_type'] == 'single-plan' for a in audits)} of single plans",
            f"{sum(a['audit_type'] == 'national' for a in audits)} national"]
    miss = [w for w in want if w not in t]
    check(not miss, "every headline number in README.md is recomputed from data/audits.csv", str(miss))


def release_files():
    skip = {"cache", ".git", "__pycache__"}          # cache/ is the crawl cache: regenerable, not published
    private = {"PLAN.md", "REVIEW.md"}                # the build plan stays local (.gitignore)
    out = []
    # sort by the POSIX path string: Path objects sort case-insensitively on Windows and case-sensitively on Linux,
    # which would reorder SHA256SUMS between a local build and the CI build
    for p in sorted(ROOT.rglob("*"), key=lambda q: q.relative_to(ROOT).as_posix()):
        rel = p.relative_to(ROOT)
        if p.is_file() and not (set(rel.parts) & skip) and rel.as_posix() != "SHA256SUMS" and rel.as_posix() not in private:
            out.append(rel.as_posix())
    return out


def write_sums():
    lines = [f"{sha(ROOT / r)}  {r}" for r in release_files()]
    (ROOT / "SHA256SUMS").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote SHA256SUMS: {len(lines)} files")


# ----------------------------------------------------------------------------------------------- reconciliation
def years(s):
    return [int(y) for y in re.findall(r"\d{4}", s)]


FILTERS = {
    "a": ("issued on or before 2023-11-30", lambda a: a["issued"] <= "2023-11-30"),
    "b": ("payment years all <= 2019, any issue date", lambda a: years(a["payment_years"]) and max(years(a["payment_years"])) <= 2019),
}


def reconcile(audits, groups, gmap):
    print("[R] reconciliation with the toolkit figure (never fails the run; exact match only)")
    tk = rows("toolkit_figure.csv")
    causes = {(c["filter"], c["toolkit_group"]): c["cause"] for c in rows("reconciliation_causes.csv")} \
        if (D / "reconciliation_causes.csv").exists() else {}
    norm_of = {m["group_as_written"].strip().lower(): m["toolkit_group"] for m in gmap}
    aud = {a["report_no"]: a for a in audits}
    out = []
    for fk, (fdesc, fn) in FILTERS.items():
        inset = {n for n, a in aud.items() if fn(a)}
        tot_s = tot_u = 0
        for t in tk:
            gs = [g for g in groups if g["report_no"] in inset and norm_of.get(g["group_as_written"].strip().lower()) == t["toolkit_group"]]
            s, u = sum(int(g["sampled"]) for g in gs), sum(int(g["unsupported"]) for g in gs)
            tot_s, tot_u = tot_s + s, tot_u + u
            res = "exact match" if (s, u) == (int(t["sampled"]), int(t["unsupported"])) else "mismatch"
            rs = [g for g in gs if aud[g["report_no"]]["issued"] <= "2023-11-30"]
            r_s, r_u = sum(int(g["sampled"]) for g in rs), sum(int(g["unsupported"]) for g in rs)
            resid = {"cause_test": f"{r_u}/{r_s} from reports issued by 2023-11-30; "
                     + ("equals the toolkit" if (r_s, r_u) == (int(t["sampled"]), int(t["unsupported"])) else "does NOT equal the toolkit")}
            out.append({**resid, "filter": fk, "filter_rule": fdesc, "toolkit_group": t["toolkit_group"],
                        "toolkit_sampled": t["sampled"], "toolkit_unsupported": t["unsupported"],
                        "ledger_sampled": s, "ledger_unsupported": u, "ledger_reports": len({g["report_no"] for g in gs}),
                        "diff_sampled": s - int(t["sampled"]), "diff_unsupported": u - int(t["unsupported"]),
                        "result": res, "cause": "" if res == "exact match" else causes.get((fk, t["toolkit_group"]), "NOT YET DIAGNOSED")})
        ts, tu = sum(int(t["sampled"]) for t in tk), sum(int(t["unsupported"]) for t in tk)
        res = "exact match" if (tot_s, tot_u) == (ts, tu) else "mismatch"
        r_s = sum(int(o["cause_test"].split(" ")[0].split("/")[1]) for o in out if o["filter"] == fk and "cause_test" in o)
        r_u = sum(int(o["cause_test"].split(" ")[0].split("/")[0]) for o in out if o["filter"] == fk and "cause_test" in o)
        out.append({"cause_test": f"{r_u}/{r_s} from reports issued by 2023-11-30; " + ("equals the toolkit" if (r_s, r_u) == (ts, tu) else "does NOT equal the toolkit"), "filter": fk, "filter_rule": fdesc, "toolkit_group": "TOTAL (8 groups)", "toolkit_sampled": ts,
                    "toolkit_unsupported": tu, "ledger_sampled": tot_s, "ledger_unsupported": tot_u,
                    "ledger_reports": len(inset), "diff_sampled": tot_s - ts, "diff_unsupported": tot_u - tu,
                    "result": res, "cause": "" if res == "exact match" else causes.get((fk, "TOTAL"), "NOT YET DIAGNOSED")})
        # the ~70 percent control: ALL groups, this filter
        allg = [g for g in groups if g["report_no"] in inset]
        s, u = sum(int(g["sampled"]) for g in allg), sum(int(g["unsupported"]) for g in allg)
        r = pct(u, s)
        out.append({"cause_test": "", "filter": fk, "filter_rule": fdesc, "toolkit_group": "ALL GROUPS vs 'approximately 70 percent'",
                    "toolkit_sampled": "", "toolkit_unsupported": "", "ledger_sampled": s, "ledger_unsupported": u,
                    "ledger_reports": len(inset), "diff_sampled": "", "diff_unsupported": "",
                    "result": f"{r:.1f}% - {'inside' if 65 <= r <= 75 else 'outside'} the 65-75% band",
                    "cause": "" if 65 <= r <= 75 else causes.get((fk, "ALL"), "NOT YET DIAGNOSED")})
    # second benchmark: OIG's own stroke total across its single-plan reports (A-02-23-01020, p.8)
    nmap = {m["group_as_written"].strip().lower(): m["normalized_group"] for m in gmap}
    for b in rows("stroke_figure.csv") if (D / "stroke_figure.csv").exists() else []:
        inset = {n for n, a in aud.items() if a["audit_type"] == "single-plan" and a["issued"] <= "2025-09-30"}
        gs = [g for g in groups if g["report_no"] in inset and nmap.get(g["group_as_written"].strip().lower()) == "Acute stroke"]
        s_, u_, n_ = sum(int(g["sampled"]) for g in gs), sum(int(g["unsupported"]) for g in gs), len({g["report_no"] for g in gs})
        ok = (s_, u_, n_) == (int(b["sampled"]), int(b["unsupported"]), int(b["reports"]))
        out.append({"cause_test": "", "filter": "s", "filter_rule": b["rule"], "toolkit_group": "Acute stroke (OIG national audit, p.8)",
                    "toolkit_sampled": b["sampled"], "toolkit_unsupported": b["unsupported"], "ledger_sampled": s_,
                    "ledger_unsupported": u_, "ledger_reports": n_, "diff_sampled": s_ - int(b["sampled"]),
                    "diff_unsupported": u_ - int(b["unsupported"]), "result": "exact match" if ok else "mismatch",
                    "cause": "" if ok else causes.get(("s", "Acute stroke"), "NOT YET DIAGNOSED")})
    with open(D / "reconciliation.csv", "w", newline="", encoding="utf-8") as f:
        cols = ["filter", "filter_rule", "toolkit_group", "toolkit_sampled", "toolkit_unsupported", "ledger_sampled",
                "ledger_unsupported", "ledger_reports", "diff_sampled", "diff_unsupported", "result", "cause", "cause_test"]
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(out)
    for o in out:
        print(f"      ({o['filter']}) {o['toolkit_group'][:40]:40s} toolkit {str(o['toolkit_unsupported']):>5}/{str(o['toolkit_sampled']):<5}"
              f" ledger {o['ledger_unsupported']:>5}/{o['ledger_sampled']:<5} {o['result']}"
              + (f"  [{o['cause_test']}]" if o["result"] == "mismatch" else ""))
    print("      wrote data/reconciliation.csv")


if __name__ == "__main__":
    if "--sums" in sys.argv:
        write_sums()
        sys.exit(0)
    audits, groups, gmap = rows("audits.csv"), rows("groups.csv"), rows("group_map.csv")
    step_manifest(audits)
    step_sums(audits, groups)
    step_rates(audits, groups)
    step_pages(audits, groups)
    step_map(groups, gmap)
    step_release_sums()
    step_readme(audits)
    step_hygiene()
    step_error_types(audits, groups, gmap)
    reconcile(audits, groups, gmap)
    print()
    if FAIL:
        print(f"CHECK FAILED: {len(FAIL)} hard check(s)")
        for f in FAIL:
            print("  -", f)
        sys.exit(1)
    print("CHECK OK - every hard check passed (the reconciliation is reported above, not graded)")
