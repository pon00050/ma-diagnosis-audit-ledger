#!/usr/bin/env python
"""extract.py - pull the ledger's figures out of the saved .txt extracts, by rule, with no model calls.

    python -I -B -X utf8 tools/extract.py groups     # print every group table found (used to build group_map.csv)
    python -I -B -X utf8 tools/extract.py run        # data/audits.csv + data/groups.csv (+ data/hand_list.csv)

Inputs: data/scope.csv (the scope decision per candidate, made from each report's Objective and sample design),
sources/<no>.txt (pdftotext, prose) and sources/<no>.raw.txt (pdftotext -raw, content-stream order: tables one row per group), and the cached report
landing page (recommendation status). Page numbers are PDF pages (form-feed index + 1), not printed page numbers.

Two paths to each group count:
  A. the appendix table "Sample Details and Results" (-raw text): one row per high-risk group with frame size,
     sample size and the number of sampled enrollee-years with unvalidated HCCs;
  B. the prose: "... incorrectly submitted diagnosis codes for <group> for N of M sampled enrollee-years".
A report is auto-extracted only when path A parses, its rows sum to the headline, and every group that path B finds
agrees with path A. Anything else goes to data/hand_list.csv and is filled from data/hand.csv (read from the PDF page).
"""
import csv, html, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
D, S, P = ROOT / "data", ROOT / "sources", ROOT / "cache" / "pages"
NUM = r"\$?\d[\d,]*"


def safe(no):
    return re.sub(r"[^A-Za-z0-9-]", "_", no)


def clean(s):
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return s.replace("–", "-").replace("—", "-").replace(" ", " ").replace("ﬁ", "fi").replace("ﬂ", "fl")


def flat(s):
    return re.sub(r"\s+", " ", clean(s)).strip()


def pages(no, mode=""):
    return (S / f"{safe(no)}{'.' + mode if mode else ''}.txt").read_text(encoding="utf-8", errors="replace").split("\f")


def num(s):
    return int(s.replace("$", "").replace(",", ""))


def find_page(pg, needle):
    """1-based PDF page on which the (whitespace-normalised) needle appears, first occurrence."""
    n = flat(needle).lower()
    for i, p in enumerate(pg, 1):
        if n in flat(p).lower():
            return i
    return None


# ------------------------------------------------------------------------------------------- path A: the table
ROW = re.compile(r"(?:^|\s)(?:(\d{1,2}) ?-\s*|(?<=[\d)*] ))([A-Z][A-Za-z ,/()'&.-]*?)\s+(\d[\d,]*)\s+\$?(\d[\d,]*)\s+(\d[\d,]*)\s+"
                 r"\$?(\d[\d,]*)\s+(\d[\d,]*)\*{0,2}\s+\$?(\d[\d,]*)\*{0,2}(?=\s|$)")
# A row is "<n> - <group name> <6 figures>"; WellCare-style tables omit "<n> -", so a row may also start right
# after the previous row's last figure. Group names start with a capital letter.
# "Total", "Total - First Nine Strata", "Totals for Statistical Sample", "Totals - All": the all-groups total is
# "Totals - All" when the table has one, otherwise the last total row. (flat() has already turned dashes into "-".)
TOTAL = re.compile(r"(Totals?\b(?: ?- ?[A-Za-z ]{1,30}?| for [A-Za-z ]{1,30}?)?)\s+(\d[\d,]*)\s+\$?(\d[\d,]*)\s+(\d[\d,]*)\s+"
                   r"\$?(\d[\d,]*)\s+(\d[\d,]*)\*?\s+\$?(\d[\d,]*)")


def total_row(t):
    ms = list(TOTAL.finditer(t))
    if not ms:
        return None
    allm = [m for m in ms if re.search(r"-\s*All", m.group(1))]
    m = (allm or ms)[-1]
    return num(m.group(4)), num(m.group(6))


def tables_A(no):
    """Every appendix "Sample (Details and) Results" table in the -raw extract (one row per group).
    Columns: frame size, frame $, sample size, sample $, number unvalidated, overpayment $.
    -> [(rows [(name, sample, unvalidated)], total (sample, unvalidated) or None, page)]"""
    rp = pages(no, mode="raw")
    out = []
    for i, p in enumerate(rp, 1):
        f = flat(p)
        if not re.search(r"Sample (Details and )?Results", f, re.I) or "Frame" not in f or "....." in f:
            continue                                     # skip the table of contents
        t = flat(p + (" " + rp[i] if i < len(rp) and not TOTAL.search(f) else ""))
        rows = []
        for m in ROW.finditer(t):
            name = re.sub(r"^.*(?:Years\)|HCCs)\s+", "", flat(m.group(2)))   # header text bleeding into row 1
            name = re.sub(r"^.*\.\s+", "", name)          # a footnote sentence printed between rows (WellCare)
            if not name.lower().startswith("total"):
                rows.append((name, num(m.group(5)), num(m.group(7))))
        if rows:
            out.append((rows, total_row(t), i))
    return out


def table_A(no, want=None):
    """Pick the table whose rows sum to the headline (sample, unsupported). Some reports give one table per
    payment year and no combined table: then the per-year tables are summed by group, and the page is the first."""
    ts = tables_A(no)
    if not ts:
        return None
    sums = lambda rows: (sum(r[1] for r in rows), sum(r[2] for r in rows))
    for rows, tot, pg in ts:
        if want and sums(rows) == want:
            return rows, tot, pg, "one table"
    if want and len(ts) >= 2 and tuple(map(sum, zip(*[sums(r) for r, _, _ in ts]))) == want:
        comb = {}
        for rows, _, _ in ts:
            for n, s_, u in rows:
                k = n.lower()
                a_ = comb.get(k, (n, 0, 0))
                comb[k] = (a_[0], a_[1] + s_, a_[2] + u)
        return list(comb.values()), want, ts[0][2], f"{len(ts)} per-payment-year tables summed (pages {', '.join(str(t[2]) for t in ts)})"
    rows, tot, pg = ts[0]
    return rows, tot, pg, "one table (does not sum to the headline)"


# ------------------------------------------------------------------------------------------- path B: the prose
PROSE = re.compile(r"incorrectly submitted (?:diagnosis codes|[a-z ]*?) for ([a-z][a-z ,'()/-]{2,80}?) for "
                   r"(\d+|all) of (?:the )?(\d+) sampled enrollee-years", re.I)


def prose_B(no):
    t = flat("\n".join(pages(no)))
    out = {}
    for m in PROSE.finditer(t):
        g, u, s = m.group(1).strip().lower(), m.group(2), int(m.group(3))
        out.setdefault(g, (s, s if u.lower() == "all" else int(u)))
    return out


# ------------------------------------------------------------------------------------------- the rest of a row
def headline(pg):
    for i, p in enumerate(pg, 1):
        m = re.search(r"for (\d[\d,]*) of the (\d[\d,]*) sampled (enrollee-years|enrollees)", flat(p))
        if m:
            return num(m.group(1)), num(m.group(2)), m.group(3), i, m.group(0)
    return None


def sentence_with(pg, pat, start=1):
    """First sentence (whitespace-normalised) matching pat, with its page."""
    for i, p in enumerate(pg[start - 1:], start):
        prev = ""
        for sent in re.split(r"(?<=[.;])\s+(?=[A-Z(])", flat(p)):
            if "....." not in sent and len(sent) < 600 and re.search(pat, sent, re.I):   # never the table of contents
                if sent.startswith("However,") and prev:  # "X agreed that most ... However, X did not agree ..."
                    sent = prev + " " + sent
                return sent, i
            prev = sent
    return None, None


def money_quote(pg, pat):
    """First match of pat in OIG's text, page by page (never a table-of-contents line), with a short quote.
    Searching page text rather than sentences matters: recommendation lists have no full stops, so a "sentence"
    can run for a page and an earlier version skipped it and found the plan's comment letter instead."""
    for i, p in enumerate(pg, 1):
        f = flat(p)
        for m in re.finditer(pat, f, re.I):
            q = f[max(0, m.start() - 70): m.end() + 40]
            if "....." in q:
                continue
            q = q[q.find(" ") + 1:] if m.start() > 70 else q          # start on a word boundary
            q = q[: q.rfind(" ")] if len(f) > m.end() + 40 else q
            k = q.find("We recommend")
            q = q[k:] if 0 < k < 70 else q                             # drop a heading run into the quote
            amt = re.search(r"\$\d[\d,.]*(?: (?:million|billion))?", m.group(0))
            return (amt.group(0) if amt else ""), i, q.strip()
    return "", "", ""


STATUS_RE = re.compile(r"\d\d-A-\d\d-\d{3}\.\d\d to CMS - (Open Unimplemented|Closed Implemented|Closed Unimplemented|Open|"
                       r"Closed[A-Za-z ]*?)(?= Update| We| Closed| [A-Z]|$)")


def parse_rec_status(page_html):
    """Per-recommendation status as OIG's report page shows it ("Recommendation Details"), counted by status."""
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page_html)))
    c = {}
    for s_ in STATUS_RE.findall(t):
        c[s_] = c.get(s_, 0) + 1
    return "; ".join(f"{k}: {v}" for k, v in sorted(c.items()))


REC_RE = re.compile(r"(\d\d-A-\d\d-\d{3}\.\d\d) to (\w+) - (Open Unimplemented|Closed Implemented|Closed Unimplemented|Open|Closed)"
                    r"(?: (Update expected on|Closed on) (\d\d)/(\d\d)/(\d{4}))? (.*?)(?= \d\d-A-\d\d-\d{3}\.\d\d to | View in Recommendation Tracker|$)")


def rec_kind(text):
    t = text.lower()
    if "similar instances" in t or "instances of noncompliance" in t:      # checked before "refund": these also say refund
        return "identify similar noncompliance"
    if "did not review" in t or "not reviewed" in t:
        return "review the enrollee-years OIG did not review"            # "determine, for the 212 enrollee-years ... refund"
    if "compliance procedures" in t or "policies and procedures" in t or "compliance program" in t:
        return "compliance procedures"                                    # these also say "identify areas"
    if "refund" in t:
        return "refund"
    if t.startswith("we recommend that cms"):
        return "CMS procedure"
    return "other"


def parse_recommendations(page_html):
    """Each recommendation on a report page, with OIG's own ID: [{rec_id, to, status, date_kind, date, kind, text}]."""
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page_html)))
    out = []
    for m in REC_RE.finditer(t):
        rid, to, st, dk, mm, dd, yy, text = m.groups()
        out.append({"rec_id": rid, "to": to, "status": st,
                    "next_update": f"{yy}-{mm}-{dd}" if dk == "Update expected on" else "",
                    "closed_on": f"{yy}-{mm}-{dd}" if dk == "Closed on" else "",
                    "kind": rec_kind(text), "text": text.strip()})
    return out


def parse_rec_updates(page_html):
    """The latest "Update expected on MM/DD/YYYY" date OIG's tracker shows for a report's open recommendations (ISO), or ""."""
    t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page_html)))
    ds = sorted(f"{y}-{m}-{d}" for m, d, y in re.findall(r"Update expected on (\d\d)/(\d\d)/(\d{4})", t))
    return ds[-1] if ds else ""


def rec_status(no):
    """Status lives in data/rec_status.csv, written by tools/monitor.py from a fresh read of each report page, so a
    rebuild never depends on a local cache. -> (status, date checked)."""
    f = D / "rec_status.csv"
    if not f.exists():
        return "", ""
    for r in csv.DictReader(open(f, encoding="utf-8")):
        if r["report_no"] == no:
            return r["rec_status"], r["checked"]
    return "", ""


def payment_years(t):
    """The audit period as the report states it: "For the 2017 and 2018 payment years (audit period)", or
    "payment years 2018 and 2019 (audit period)", or "During payment year 2021 (audit period)". Fallback: the first
    "<year> and/through <year> payment years". Never the extrapolation rule's "payment years 2018 and forward"."""
    Y = r"(\d{4})(?:,? (?:and|through) (\d{4}))?"
    for pat in (Y + r" payment years? \(audit period\)", r"payment years? " + Y + r" \(audit period\)",
                Y + r" payment years?\b"):
        m = re.search(pat, t)
        if m:
            a, b = int(m.group(1)), int(m.group(2) or m.group(1))
            return ";".join(str(y) for y in range(a, b + 1))
    return ""


def organization(title):
    m = re.search(r"Diagnosis Codes (?:That |)(.+?),? \(?Contract", title)
    return m.group(1).strip(" ,") if m else ""


FIELDS = ["report_no", "title", "issued", "page_url", "pdf_url", "organization", "contracts", "payment_years",
          "audit_type", "unit", "one_unit_one_hcc", "sampled_total", "unsupported_total", "headline_quote", "verified_by",
          "sample_overpayment", "sample_overpayment_page", "sample_overpayment_quote",
          "estimated_overpayment", "estimate_kind", "estimate_page", "estimate_quote",
          "refund_recommended", "refund_page", "refund_quote", "lookback_note", "partial_credit_note",
          "plan_response", "plan_response_page", "plan_response_quote", "rec_status", "rec_status_checked",
          "inclusion_reason", "extract_method", "group_path", "notes", "sample_note"]
GFIELDS = ["report_no", "group_as_written", "sampled", "unsupported", "page", "path"]


def build(no, meta, scope):
    pg = pages(no)
    t = flat("\n".join(pg))
    row = {k: "" for k in FIELDS}
    row.update(report_no=no, title=meta["title"], issued=meta["issued_iso"], page_url="https://oig.hhs.gov" + meta["path"],
               pdf_url=meta["pdf_url"], organization=organization(meta["title"]) or scope.get("organization", ""),
               contracts=";".join(sorted(set(re.findall(r"\b([HR]\d{4})\b", meta["title"] + " " + t[:6000])))),
               payment_years=payment_years(t), audit_type=scope["audit_type"], inclusion_reason=scope["inclusion_reason"],
               rec_status=rec_status(no)[0], rec_status_checked=rec_status(no)[1])
    hl = headline(pg)
    problems = []
    if hl:
        u, s, unit, page, q = hl
        row.update(unsupported_total=u, sampled_total=s, unit=unit.rstrip("s").replace("enrollee-year", "enrollee-year"),
                   verified_by=page, headline_quote=q)
    else:
        problems.append("headline regex missed")
    # money, each figure exactly as stated, with page and quote
    amt, p_, q = money_quote(pg, r"resulted in \$[\d,]+ in (?:net )?overpayments")
    if not amt:                                   # older wording: "resulting in $566,476 of net overpayments"
        amt, p_, q = money_quote(pg, r"result(?:ed|ing) in \$[\d,]+ (?:in|of) (?:net )?overpayments")
    row.update(sample_overpayment=amt, sample_overpayment_page=p_, sample_overpayment_quote=q)
    amt, p_, q = money_quote(pg, r"estimated? that [^.]{0,80}?received (?:at least )?\$[\d,.]+(?: (?:million|billion))?")
    row.update(estimated_overpayment=amt, estimate_page=p_, estimate_quote=q)
    if q:
        row["estimate_kind"] = "lower limit of 90% CI" if ("at least" in q or "lower limit" in t) else "as stated"
    amt, p_, q = money_quote(pg, r"refund (?:to the Federal Government )?(?:the )?\$[\d,.]+(?: (?:million|billion))?")
    row.update(refund_recommended=amt, refund_page=p_, refund_quote=q)
    if re.search(r"limit the use of extrapolation", t):
        row["lookback_note"] = "the report applies CMS's 2023 rule limiting extrapolation to payment years 2018 and forward (88 Fed. Reg. 6643)" + (
            "; so the refund recommended differs from the estimate" if row["refund_recommended"] and row["estimated_overpayment"]
            and row["refund_recommended"] != row["estimated_overpayment"] else "")
    if re.search(r"less severe manifestation|lesser increased payment", t):
        row["partial_credit_note"] = "where records supported a less severe HCC in the same group, OIG credited it (net overpayment)"
    s_, p_ = sentence_with(pg, r"\b(did not (?:fully )?(?:concur|agree)|disagreed|objected|concurred|agreed)\b[^.]{0,200}\b(recommendations?|findings)\b", 3)
    if s_:
        neg = re.search(r"did not (?:fully )?(?:concur|agree)|disagreed|objected|requested that (?:we|the OIG) withdraw", s_, re.I)
        pos = re.search(r"(?<!not )\b(?:concurred|agreed)\b", s_, re.I)
        some = re.search(r"(?:disagreed|did not (?:concur|agree)) with some", s_, re.I)
        label = "concurred in part" if (neg and pos) else ("disagreed in part" if some else ("disagreed" if neg else "agreed"))
        row.update(plan_response_quote=s_[:420], plan_response_page=p_, plan_response=label)
    # groups, two paths
    A, B = table_A(no, (hl[1], hl[0]) if hl else None), prose_B(no)
    groups = []
    if A:
        rows, total, page, how = A
        groups = [{"report_no": no, "group_as_written": n, "sampled": s, "unsupported": u, "page": page, "path": "A"}
                  for n, s, u in rows]
        gs = (sum(g["sampled"] for g in groups), sum(g["unsupported"] for g in groups))
        if hl and gs != (hl[1], hl[0]):
            problems.append(f"group rows sum to {gs[1]}/{gs[0]}, headline says {hl[0]}/{hl[1]}")
        agree = 0
        for g in groups:
            b = B.get(g["group_as_written"].lower())
            if b and b != (g["sampled"], g["unsupported"]):
                problems.append(f"prose disagrees on {g['group_as_written']}: {b[1]}/{b[0]}")
            agree += bool(b and b == (g["sampled"], g["unsupported"]))
        row["group_path"] = f"A: appendix table p.{page} ({how}); total row {total}; prose agrees on {agree} group(s)"
    else:
        problems.append("group table not parsed")
    row["extract_method"] = "auto" if not problems else "hand"
    row["notes"] = "; ".join(problems)
    return row, groups, problems


def load_meta():
    cand = {r["number"]: r for r in csv.DictReader(open(D / "candidates_fetched.csv", encoding="utf-8"))}
    for r in cand.values():
        m, d, y = r["issued"].split("/")
        r["issued_iso"] = f"{y}-{m}-{d}"
    return cand


def run():
    meta = load_meta()
    scope = [r for r in csv.DictReader(open(D / "scope.csv", encoding="utf-8")) if r["decision"] == "in"]
    hand = {}
    if (D / "hand.csv").exists():
        for h in csv.DictReader(open(D / "hand.csv", encoding="utf-8")):
            hand.setdefault(h["report_no"], []).append(h)
    hand_audit = {}
    if (D / "hand_audits.csv").exists():
        for h in csv.DictReader(open(D / "hand_audits.csv", encoding="utf-8")):
            hand_audit[h["report_no"]] = h
    audits, groups, handlist = [], [], []
    for sc in scope:
        row, gs, probs = build(sc["report_no"], meta[sc["report_no"]], sc)
        if sc["report_no"] in hand or sc["report_no"] in hand_audit:
            auto_problems = row["notes"]
            for k, v in hand_audit.get(sc["report_no"], {}).items():
                if k != "report_no" and v != "":
                    row[k] = v
            if sc["report_no"] in hand:
                gs = [{"report_no": h["report_no"], "group_as_written": h["group_as_written"], "sampled": int(h["sampled"]),
                       "unsupported": int(h["unsupported"]), "page": h["page"], "path": "hand"} for h in hand[sc["report_no"]]]
            row["extract_method"] = "hand"
            row["group_path"] = "hand (read from the PDF page)" if sc["report_no"] in hand else row["group_path"]
            hn = hand_audit.get(sc["report_no"], {}).get("notes", "")
            row["notes"] = "; ".join(x for x in (hn, f"auto extraction failed: {auto_problems}" if auto_problems else "") if x)
        elif probs:
            handlist.append({"report_no": sc["report_no"], "problems": "; ".join(probs)})
        audits.append(row)
        groups += gs
    audits.sort(key=lambda r: (r["issued"], r["report_no"]))
    with open(D / "audits.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(audits)
    with open(D / "groups.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=GFIELDS)
        w.writeheader()
        w.writerows(groups)
    with open(D / "hand_list.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["report_no", "problems"])
        w.writeheader()
        w.writerows(handlist)
    print(f"audits {len(audits)}  groups {len(groups)}  auto {sum(a['extract_method'] == 'auto' for a in audits)}"
          f"  hand {sum(a['extract_method'] == 'hand' for a in audits) - len(handlist)}  still on hand list {len(handlist)}")
    for h in handlist:
        print("  HAND", h["report_no"], h["problems"])


def show_groups():
    for sc in csv.DictReader(open(D / "scope.csv", encoding="utf-8")):
        if sc["decision"] != "in":
            continue
        A = table_A(sc["report_no"])
        print(sc["report_no"], "NONE" if not A else f"p.{A[2]} total={A[1]} " + " | ".join(f"{n}={s}/{u}" for n, s, u in A[0]))


if __name__ == "__main__":
    {"run": run, "groups": show_groups}[sys.argv[1]]()
