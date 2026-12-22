#!/usr/bin/env python
"""monitor.py - re-read OIG's own sources and update what can safely change on its own. Run weekly by
.github/workflows/monitor.yml; also runnable by hand.

    python -I -B -X utf8 tools/monitor.py check     # controls, statuses, work plan, listing, PDF drift
    python -I -B -X utf8 tools/monitor.py ingest    # download + extract the new reports found by `check` (PR branch)

`check` writes, for the workflow to act on:
  data/rec_status.csv, data/status_history.csv   recommendation status per report (published automatically)
  data/related.csv                               new active work-plan audits added to "not yet issued" (automatic)
  data/last_checked.json                         the run's date and counts (shown on the site; keeps the repo active)
  cache/monitor/new_reports.json                 reports to ingest on a pull-request branch (never published unreviewed)
  cache/monitor/alerts.json                      things a person must look at (the workflow opens one issue each)
  cache/monitor/summary.md                       the run in prose (job summary, PR and issue bodies)

It exits non-zero, and so changes nothing, when a control fails or the status parser looks broken: a broken
instrument must never be published as "nothing changed".
"""
import csv, datetime, json, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from fetch_index import BASE, get, head, parse_listing, last_page, listing_url   # noqa: E402
from extract import parse_rec_status, parse_rec_updates, parse_recommendations   # noqa: E402

D, OUT = ROOT / "data", ROOT / "cache" / "monitor"
TODAY = datetime.date.today()
WATCH = {   # OIG work-plan series whose completed projects are this ledger's reports (see data/enumeration_log.md)
    "W-00-24-35079": "/reports/work-plan/browse-work-plan-projects/w-00-24-35079/medicare-advantage-risk-adjustment-data-targeted-review-of-documentation-supporting-specific-diagnosis-codes-audit-11/",
    "SRS-A-25-017": "/reports/work-plan/browse-work-plan-projects/srs-a-25-017/",
    "SRS-A-25-021": "/reports/work-plan/browse-work-plan-projects/srs-a-25-021/",
    "SRS-A-27-004": "/reports/work-plan/browse-work-plan-projects/series-compliance-audits-of-medicare-advantage-risk-adjustment-data-that-ma-organizations-submitted-to-cms/",
}
SCREEN = re.compile(r"diagnos", re.I)


def rows(n):
    with open(D / n, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(n, rs, fields):
    with open(D / n, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rs)


def text(h):
    import html as H
    return H.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h)))


def mdy(d):
    return d.strftime("%m/%d/%Y")


def listing(qs):
    """Every card of one filter combination, fresh."""
    h, _ = get(listing_url(qs, 1), fresh=True)
    cards = parse_listing(h)
    if not cards:
        return []
    for p in range(2, last_page(h) + 1):
        hp, _ = get(listing_url(qs, p), fresh=True)
        cards += parse_listing(hp)
    return cards


def screened(card):
    t = card["title"]
    return (SCREEN.search(t) and ("Medicare Advantage" in t or "Part C" in t or "Diagnosis Codes" in t)) or "Toolkit" in t


def check():
    OUT.mkdir(parents=True, exist_ok=True)
    alerts, log = [], []
    last = json.loads((D / "last_checked.json").read_text(encoding="utf-8")) if (D / "last_checked.json").exists() else {}

    # 1. controls: the instrument must find a known answer and return nothing where nothing exists
    ka = listing("hhs-agency=CMS&report-type=Audit&issue-date=custom&from_date-=02/16/2024&to_date-=02/16/2024")
    nu = listing("hhs-agency=CMS&report-type=Audit&issue-date=custom&from_date-=01/01/2030&to_date-=12/31/2030")
    ok_ka = any(c["number"] == "A-07-20-01198" for c in ka)
    log.append(f"Controls: known-answer (MediGold A-07-20-01198 on 2024-02-16) {'found' if ok_ka else 'NOT FOUND'}; "
               f"null (2030) returned {len(nu)} cards.")
    if not ok_ka or nu:
        return fail(log, "Listing controls failed: OIG's listing or its filters changed. Nothing was updated.")

    # 2. recommendation status, read fresh from each report page; published automatically, with history
    audits = rows("audits.csv")
    st = {r["report_no"]: r for r in rows("rec_status.csv")}
    new_st, changes, lost, upd, recs = {}, [], [], {}, []
    for a in audits:
        h, _ = get(a["page_url"], sub="pages", fresh=True)
        s = parse_rec_status(h)
        recs += [{"report_no": a["report_no"], **r} for r in parse_recommendations(h)]
        upd[a["report_no"]] = parse_rec_updates(h) or st.get(a["report_no"], {}).get("next_update", "")
        old = st.get(a["report_no"], {}).get("rec_status", "")
        if old and not s:
            lost.append(a["report_no"])
            s = old                                    # never publish a blank over a known status
        if s != old:
            changes.append((a["report_no"], old, s))
        new_st[a["report_no"]] = s
    log.append(f"Recommendation status: {len(audits)} report pages read; {len(changes)} changed; "
               f"{len(lost)} could not be read (kept the last known status).")
    if len(lost) > 2:
        return fail(log, f"Status could not be read on {len(lost)} report pages ({', '.join(lost[:6])}). OIG's page "
                         "markup probably changed; parse_rec_status() needs a look. Nothing was updated.")
    for no in lost:
        alerts.append({"key": f"status-unreadable-{no}", "title": f"Monitor: status unreadable for {no}",
                       "body": f"The recommendation status on {no}'s report page could not be read on {TODAY}. The last known status is kept."})

    # gate: a report showing FEWER recommendation IDs than last week means the parser lost them, not that OIG withdrew
    # them; keep its previous rows and say so
    old_recs = rows("recommendations.csv") if (D / "recommendations.csv").exists() else []
    n_old, n_new = {}, {}
    for r in old_recs:
        n_old[r["report_no"]] = n_old.get(r["report_no"], 0) + 1
    for r in recs:
        n_new[r["report_no"]] = n_new.get(r["report_no"], 0) + 1
    rec_lost = sorted(n for n in n_old if n_new.get(n, 0) < n_old[n])
    for no in rec_lost:
        alerts.append({"key": f"recs-missing-{no}", "title": f"Monitor: recommendations missing for {no}",
                       "body": f"{no}'s report page showed {n_new.get(no, 0)} recommendation IDs on {TODAY}, fewer than the "
                               f"{n_old[no]} recorded before. Its previous rows are kept. parse_recommendations() may need a look."})

    # gate: many reports changing status in one week is far more likely a parser change than a wave of closures.
    # Hold the changes (publish nothing new for them) until a person confirms by running the workflow by hand with
    # confirm_mass_change = true
    held = []
    import os
    if len(changes) > 5 and os.environ.get("MONITOR_CONFIRM_MASS_CHANGE", "").lower() != "true":
        held = [n for n, _, _ in changes]
        for n, o, _ in changes:
            new_st[n] = o
        alerts.append({"key": "mass-status-change", "title": f"Monitor: {len(changes)} reports changed status at once (held)",
                       "body": f"On {TODAY}, {len(changes)} reports showed a new recommendation status. None was published.\n\n"
                               + "\n".join(f"- {n}: {o or '(none)'} -> {s}" for n, o, s in changes)
                               + "\n\nIf the changes are real (check two of the report pages), run the 'monitor' workflow by hand "
                                 "(Actions -> monitor -> Run workflow) with confirm_mass_change set to true."})
        log.append(f"HELD: {len(changes)} status changes, pending a person's confirmation.")
        changes = []
    write("rec_status.csv", [{"report_no": k, "rec_status": v,
                              "checked": TODAY.isoformat() if k not in lost else st.get(k, {}).get("checked", ""),
                              "next_update": upd.get(k, "")}
                             for k, v in new_st.items()], ["report_no", "rec_status", "checked", "next_update"])
    keep_old = set(lost) | set(rec_lost) | set(held)
    rec_changes = record_recommendations([r for r in recs if r["report_no"] not in keep_old],
                                         {a["report_no"] for a in audits} - keep_old)
    log.append(f"Recommendations: {len(recs)} read by OIG ID; {rec_changes} changed status or dates.")
    if changes:
        hist = rows("status_history.csv") + [{"date": TODAY.isoformat(), "report_no": n, "old_status": o, "new_status": s}
                                             for n, o, s in changes]
        write("status_history.csv", hist, ["date", "report_no", "old_status", "new_status"])
        log += [f"  - {n}: {o or '(none)'} -> {s}" for n, o, s in changes]

    # 3. OIG's work plan: new active audits are listed as "not yet issued"; completed ones must appear as reports
    related = rows("related.csv")
    known = {r["report_no"] for r in related} | {a["report_no"] for a in audits}
    known_any = known | {r["number"] for r in rows("candidates.csv")}
    completed = set()
    added = 0
    for series, path in WATCH.items():
        h, _ = get(BASE + path, sub="pages", fresh=True)
        t = text(h)
        if "PROJECTS IN THIS SERIES" not in t:
            alerts.append({"key": f"workplan-{series}", "title": f"Monitor: work-plan page for {series} not readable",
                           "body": f"{BASE + path} did not show its project list on {TODAY}."})
            continue
        act = t.split("ACTIVE PROJECTS", 1)[1].split("COMPLETED PROJECTS", 1)[0] if "ACTIVE PROJECTS" in t else ""
        for no, ann in re.findall(r"Project ((?:A|OAS)-[\d-]+) • Announced on ([A-Z][a-z]+ \d{1,2}, \d{4})", act):
            if no not in known:
                d = datetime.datetime.strptime(ann, "%b %d, %Y").date().isoformat()
                related.append({"report_no": no, "issued": "", "title": f"(unpublished; work-plan series {series}, announced {d})",
                                "decision": "not yet issued", "reason": "active audit; no report yet", "url": BASE + path})
                known.add(no)
                added += 1
        completed |= set(re.findall(r"Project ((?:A|OAS)-[\d-]+) • Completed on", t))
    # a work-plan audit that is now issued leaves the "not yet issued" list once it has a report in the ledger
    related = [r for r in related if not (r["decision"] == "not yet issued" and r["report_no"] in {a["report_no"] for a in audits})]
    write("related.csv", related, ["report_no", "issued", "title", "decision", "reason", "url"])
    log.append(f"Work plan: {len(WATCH)} series read; {added} new active audit(s) added to 'not yet issued'.")

    # 4. OIG's listing since the last run (with a 45-day overlap), screened by title for reports to READ
    since = datetime.date.fromisoformat(last.get("date", "2026-12-01")) - datetime.timedelta(days=45)
    recent = listing(f"hhs-agency=CMS&report-type=Audit&issue-date=custom&from_date-={mdy(since)}&to_date-={mdy(TODAY)}")
    new = [c for c in recent if screened(c) and c["number"] not in known_any]
    for c in new:
        if "Toolkit" in c["title"]:
            alerts.append({"key": f"toolkit-{c['number']}", "title": f"Monitor: new OIG toolkit {c['number']}",
                           "body": f"OIG issued '{c['title']}' ({BASE + c['path']}). If it revises the 'as of November 2023' figure, the reconciliation needs a look."})
    new = [c for c in new if "Toolkit" not in c["title"]]
    # two paths: a work-plan project marked completed must also be in the listing or the ledger
    missing = sorted(completed - known_any - {c["number"] for c in recent})
    for no in missing:
        alerts.append({"key": f"completed-not-listed-{no}", "title": f"Monitor: work-plan project {no} completed but not found",
                       "body": f"OIG's work plan marks {no} completed, but it is neither in the ledger nor in the listing since {since}. Find its report from OIG's own listing."})
    (OUT / "new_reports.json").write_text(json.dumps(new, indent=1), encoding="utf-8", newline="\n")
    log.append(f"Listing {since} to {TODAY}: {len(recent)} CMS audits; {len(new)} new report(s) to review"
               + ("".join(f"\n  - {c['number']} ({c['issued']}): {c['title']}" for c in new)))

    # 5. PDF drift: OIG reposting a report changes its size. Compare HEAD sizes with sources/MANIFEST.csv
    man = {r["file"]: int(r["bytes"]) for r in csv.DictReader(open(ROOT / "sources" / "MANIFEST.csv", encoding="utf-8"))}
    drift, nolen = [], 0
    for a in audits:
        code, hd = head(a["pdf_url"].replace(" ", "%20"))
        n = hd.get("Content-Length") or hd.get("content-length")
        f = re.sub(r"[^A-Za-z0-9-]", "_", a["report_no"]) + ".pdf"
        if code != 200 or not n:
            nolen += 1
            continue
        if int(n) != man.get(f, -1):
            drift.append(f"{a['report_no']}: {man.get(f)} -> {n} bytes")
    for d in drift:
        no = d.split(":")[0]
        alerts.append({"key": f"pdf-changed-{no}", "title": f"Monitor: OIG's PDF for {no} changed",
                       "body": f"{d} on {TODAY}. OIG may have revised the report; re-check its figures before replacing sources/."})
    log.append(f"PDF sizes: {len(audits) - nolen} compared, {len(drift)} changed, {nolen} without a size.")
    if nolen > len(audits) // 2:                       # a check that compares nothing must not read as "no change"
        alerts.append({"key": "pdf-sizes-unavailable", "title": "Monitor: PDF size check is not working",
                       "body": f"On {TODAY}, {nolen} of {len(audits)} PDFs returned no size, so revised reports would go unnoticed."})

    # 7. GitHub Pages: a failed build of the site would otherwise go unnoticed (its email goes to the bot that pushed)
    pages_status = github_pages_status()
    if pages_status and pages_status not in ("built", "building", "queued"):
        alerts.append({"key": "pages-build", "title": f"Monitor: GitHub Pages build is '{pages_status}'",
                       "body": f"The latest Pages build of the site reported '{pages_status}' on {TODAY}; the live site may be out of date."})
    log.append(f"GitHub Pages latest build: {pages_status or 'not checked (not running on GitHub)'}.")

    # 6. CMS's own RADV audit files: a new file (above all, contract-level results for payment year 2018 onward) opens an
    #    issue, because it would allow the first like-for-like comparison of the two federal audit programs
    try:
        cms_new = cms_radv_files()
        for f in cms_new:
            alerts.append({"key": f"cms-radv-{f['url']}", "title": f"Monitor: CMS posted RADV file: {f['title'][:90]}",
                           "body": f"New on CMS's RADV documents page ({CMS_RADV}) on {TODAY}: [{f['title']}]({f['url']}).\n\n"
                                   "If it holds contract-level results for a payment year that an OIG audit in this ledger also covers, "
                                   "the two federal audits of the same contract-year can be compared (see the site's Open questions)."})
        log.append(f"CMS RADV page: {len(cms_new)} new file(s) since the last run.")
    except Exception as e:                              # CMS is a second source: its outage must not stop the OIG checks
        alerts.append({"key": "cms-radv-unreadable", "title": "Monitor: CMS RADV page not readable",
                       "body": f"{CMS_RADV} could not be read on {TODAY}: {e}"})
        log.append(f"CMS RADV page: not readable ({e}).")

    prev_changed = last.get("content_changed", TODAY.isoformat())
    changed = bool(changes or added)
    rec = {"date": TODAY.isoformat(), "content_changed": TODAY.isoformat() if changed else prev_changed,
           "status_changes": len(changes), "workplan_added": added, "new_reports": len(new), "alerts": len(alerts)}
    (D / "last_checked.json").write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8", newline="\n")
    (OUT / "alerts.json").write_text(json.dumps(alerts, indent=1), encoding="utf-8", newline="\n")
    (OUT / "summary.md").write_text(f"# Monitor run {TODAY}\n\n" + "\n".join(log) + f"\n\nAlerts: {len(alerts)}\n", encoding="utf-8", newline="\n")
    print("\n".join(log))
    print(f"alerts: {len(alerts)}")


REC_FIELDS = ["report_no", "rec_id", "to", "kind", "status", "next_update", "closed_on", "first_seen", "checked", "text"]
HIST_FIELDS = ["date", "rec_id", "report_no", "status", "next_update", "closed_on"]


def github_pages_status():
    """Latest GitHub Pages build status of this repository, when running in GitHub Actions; '' otherwise."""
    import os, subprocess
    repo = os.environ.get("GITHUB_REPOSITORY")
    if not repo:
        return ""
    try:
        r = subprocess.run(["gh", "api", f"repos/{repo}/pages/builds/latest", "--jq", ".status"],
                           capture_output=True, text=True, timeout=60)
        return r.stdout.strip() if r.returncode == 0 else f"unreadable ({r.stderr.strip()[:80]})"
    except Exception as e:                              # noqa: BLE001 - a monitoring aid must not stop the run
        return f"unreadable ({e})"


def waiting():
    """A new-reports pull request is already open: say which further reports are waiting, so none is lost unseen."""
    new = json.loads((OUT / "new_reports.json").read_text(encoding="utf-8")) if (OUT / "new_reports.json").exists() else []
    alerts = json.loads((OUT / "alerts.json").read_text(encoding="utf-8")) if (OUT / "alerts.json").exists() else []
    for c in new:
        alerts.append({"key": f"waiting-{c['number']}", "title": f"Monitor: new report {c['number']} waiting (a pull request is open)",
                       "body": f"OIG issued {c['number']} ({c['issued']}): {c['title']}\n{BASE + c['path']}\n\n"
                               "It was not added because a new-reports pull request is still open. Merge or close that pull "
                               "request, and the next weekly run will propose this report."})
    (OUT / "alerts.json").write_text(json.dumps(alerts, indent=1), encoding="utf-8", newline="\n")
    print(f"{len(new)} waiting report(s) recorded as alerts")


def record_recommendations(recs, readable):
    """data/recommendations.csv: every recommendation by OIG's own ID, as of this check.
    data/recommendation_history.csv: one row the first time an ID is seen and one each time its status or dates change.
    data/check_log.csv: one row per run, so 'no row in the history' can be read as 'unchanged at every listed check'.
    Reports whose page could not be read keep their previous rows. -> number of IDs whose status or dates changed."""
    old = {r["rec_id"]: r for r in rows("recommendations.csv")} if (D / "recommendations.csv").exists() else {}
    hist = rows("recommendation_history.csv") if (D / "recommendation_history.csv").exists() else []
    cur, changed = {}, 0
    for r in recs:
        o = old.get(r["rec_id"])
        cur[r["rec_id"]] = {**r, "first_seen": o["first_seen"] if o else TODAY.isoformat(), "checked": TODAY.isoformat()}
        key = (r["status"], r["next_update"], r["closed_on"])
        if not o or key != (o["status"], o["next_update"], o["closed_on"]):
            hist.append({"date": TODAY.isoformat(), "rec_id": r["rec_id"], "report_no": r["report_no"],
                         "status": r["status"], "next_update": r["next_update"], "closed_on": r["closed_on"]})
            changed += bool(o)
    for rid, o in old.items():                         # unreadable this week: keep, do not drop
        if rid not in cur and o["report_no"] not in readable:
            cur[rid] = o
    write("recommendations.csv", sorted(cur.values(), key=lambda r: r["rec_id"]), REC_FIELDS)
    write("recommendation_history.csv", hist, HIST_FIELDS)
    log_rows = rows("check_log.csv") if (D / "check_log.csv").exists() else []
    log_rows.append({"date": TODAY.isoformat(), "reports_read": len(readable), "recommendations": len(recs), "changed": changed})
    write("check_log.csv", log_rows, ["date", "reports_read", "recommendations", "changed"])
    return changed


CMS_RADV = "https://www.cms.gov/data-research/monitoring-programs/medicare-advantage-risk-adjustment-data-validation-radv-program/radv-documents-data"


def cms_radv_files():
    """Every document link on CMS's RADV documents page, compared with data/cms_radv_files.csv. Returns the new ones and
    rewrites the snapshot. A page that yields fewer than 10 links is treated as unreadable, never as 'nothing new'."""
    import html as H
    h, _ = get(CMS_RADV, sub="cms", fresh=True)
    found = {}
    for url, label in re.findall(r'<a[^>]+href="([^"]+\.(?:xlsx|pdf|zip|csv))"[^>]*>(.*?)</a>', h, re.S | re.I):
        u = url if url.startswith("http") else "https://www.cms.gov" + url
        found[u] = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", "", label))).strip()
    if len(found) < 10:
        raise RuntimeError(f"only {len(found)} document links found")
    snap = D / "cms_radv_files.csv"
    old = {r["url"] for r in csv.DictReader(open(snap, encoding="utf-8"))} if snap.exists() else set(found)
    write("cms_radv_files.csv", [{"title": t, "url": u} for u, t in sorted(found.items(), key=lambda kv: kv[1])], ["title", "url"])
    return [{"title": t, "url": u} for u, t in found.items() if u not in old]


def fail(log, why):
    OUT.mkdir(parents=True, exist_ok=True)
    log.append("FAILED: " + why)
    (OUT / "summary.md").write_text(f"# Monitor run {TODAY}: FAILED\n\n" + "\n".join(log) + "\n", encoding="utf-8", newline="\n")
    print("\n".join(log))
    sys.exit(1)


def propose_scope(no, title):
    """A PROPOSAL from the report's own Objective and sample design, for a person to confirm in the pull request."""
    t = re.sub(r"\s+", " ", (ROOT / "sources" / f"{re.sub(r'[^A-Za-z0-9-]', '_', no)}.txt").read_text(encoding="utf-8", errors="replace"))
    ob = re.search(r"[Oo]ur objectives? (?:was|were) (.{0,300}?\.)", t)
    obj = ob.group(1) if ob else ""
    named = re.search(r"\b(selected|certain|specific|high-risk)\b[^.]{0,60}diagnos", obj, re.I)
    by_group = re.search(r"(stratified[^.]{0,200}high-risk|Based on High-Risk Groups|high-risk groups? covered by our audit|"
                         r"groups of high-risk diagnosis codes)", t, re.I)
    national = "MA organizations" in obj and "Contract" not in title
    if national and named and re.search(r"stratified random sample", t, re.I):
        by_group = True               # a national audit of one high-risk group: the whole sample is that group
    ffs = re.search(r"traditional Medicare|fee-for-service|submitted by physicians", obj, re.I)
    decision = "in" if (named and by_group and not ffs) else "related"
    why = ("PROPOSED by tools/monitor.py, confirm before merging. Objective: \"" + obj[:200] + "\"; "
           + ("names selected/high-risk codes" if named else "names no selected or high-risk codes") + "; "
           + ("sample drawn by high-risk group" if by_group else "no evidence the sample is drawn by high-risk group"))
    return {"report_no": no, "issued": "", "title": title, "decision": decision,
            "audit_type": "national" if national else "single-plan", "inclusion_reason": why}


def ingest():
    """On the pull-request branch: download each new report, extract it, and leave everything for review."""
    from fetch_pdfs import pdf_link, to_text
    new = json.loads((OUT / "new_reports.json").read_text(encoding="utf-8"))
    cand, fetched, scope = rows("candidates.csv"), rows("candidates_fetched.csv"), rows("scope.csv")
    status, related = rows("rec_status.csv"), rows("related.csv")
    for c in new:
        h, _ = get(BASE + c["path"], sub="pages", fresh=True)
        url = pdf_link(h)
        b, _ = get(url.replace(" ", "%20"), sub="pdf", binary=True) if url else (b"", False)
        if not b.startswith(b"%PDF"):
            print("  no PDF for", c["number"])
            continue
        p = ROOT / "sources" / f"{re.sub(r'[^A-Za-z0-9-]', '_', c['number'])}.pdf"
        p.write_bytes(b)
        for mode in ("", "layout", "raw"):
            to_text(p, p.with_suffix(f".{mode}.txt" if mode else ".txt"), mode)
        cand.append({k: c[k] for k in ("path", "title", "type", "number", "agency", "issued")})
        fetched.append({**{k: c[k] for k in ("path", "title", "type", "number", "agency", "issued")}, "pdf_url": url, "status": "ok"})
        sc = propose_scope(c["number"], c["title"])
        sc["issued"] = c["issued"]
        scope.append(sc)
        status.append({"report_no": c["number"], "rec_status": parse_rec_status(h), "checked": TODAY.isoformat(),
                       "next_update": parse_rec_updates(h)})
        if sc["decision"] != "in":
            related.append({"report_no": c["number"], "issued": c["issued"], "title": c["title"], "decision": "related",
                            "reason": sc["inclusion_reason"], "url": BASE + c["path"]})
        print(f"  {c['number']}: scope proposed '{sc['decision']}' ({sc['audit_type']})")
    write("candidates.csv", cand, ["path", "title", "type", "number", "agency", "issued"])
    write("candidates_fetched.csv", fetched, ["path", "title", "type", "number", "agency", "issued", "pdf_url", "status"])
    write("scope.csv", scope, ["report_no", "issued", "title", "decision", "audit_type", "inclusion_reason"])
    write("rec_status.csv", status, ["report_no", "rec_status", "checked", "next_update"])
    write("related.csv", related, ["report_no", "issued", "title", "decision", "reason", "url"])


def notify():
    """In the workflow: one GitHub issue per alert, never a duplicate of an open one; and one for a failed run."""
    import subprocess
    def gh(*a):
        return subprocess.run(["gh", *a], capture_output=True, text=True, check=True).stdout
    alerts = json.loads((OUT / "alerts.json").read_text(encoding="utf-8")) if (OUT / "alerts.json").exists() else []
    summary = (OUT / "summary.md").read_text(encoding="utf-8") if (OUT / "summary.md").exists() else "(no summary written)"
    if "failed" in sys.argv[2:] or "FAILED" in summary:
        alerts.append({"key": "run-failed", "title": "Monitor: weekly check failed", "body": summary})
    open_titles = {i["title"] for i in json.loads(gh("issue", "list", "--state", "open", "--limit", "200", "--json", "title"))}
    for a in alerts:
        if a["title"] in open_titles:
            print("already open:", a["title"])
            continue
        gh("issue", "create", "--title", a["title"], "--body", a["body"] + f"\n\nOpened by tools/monitor.py on {TODAY}.")
        print("opened:", a["title"])


if __name__ == "__main__":
    {"check": check, "ingest": ingest, "notify": notify, "waiting": waiting}[sys.argv[1]]()
