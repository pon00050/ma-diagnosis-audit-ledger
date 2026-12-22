#!/usr/bin/env python
"""error_types.py - why the acute-stroke codes were unsupported, as each report states it. Rules only, no model.

    python -I -B -X utf8 tools/error_types.py        # -> data/error_types.csv

Each single-plan report has a section "Incorrectly Submitted Diagnosis Codes for Acute Stroke" that breaks the
unsupported enrollee-years into bullets: "• For 21 enrollee-years, the medical records indicated ... had previously had a
stroke ...", sometimes with sub-bullets ("o For 55 of the 88 enrollee-years ..."). The national audit (A-02-23-01020) has
the same kind of bullets after "For 97 sampled enrollees". Footnotes inside the section ("For 1 of these enrollee-years
...") qualify a bullet and are never counted.

Each bullet is put in one category by its own wording:
  a different HCC was supported     "instead of a diagnosis code for ...", "less severe manifestation"
  records not located               "could not locate", "could not obtain", "unable to provide"
  record not from an acceptable source   e.g. a radiology report or test result rather than a face-to-face encounter
  past condition coded as current   "previously had a stroke", "history of stroke", "old stroke"
  not supported by the records      "did not support", "did not contain sufficient information", "did not justify"
  other (wording not matched)       kept with its quote, never forced into a category
Whatever the bullets do not account for is published as "reason not stated" (unsupported minus the bullets), so
categories + reason not stated = the unsupported count in data/groups.csv. check.py tests that and that nothing is negative.
"""
import csv, pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from extract import flat, pages, find_page   # noqa: E402

D = ROOT / "data"
CATS = [   # order matters: a bullet's quoted example can mention "old stroke" even when the finding is another HCC
    ("a different HCC was supported", r"instead of a diagnosis (?:code )?for|less severe manifestation|lesser increased payment"),
    ("records not located", r"could not locate|could not obtain|unable to (?:locate|provide)|did not provide (?:any )?(?:the )?medical records?|could not be located|were not located"),
    ("record not from an acceptable source", r"not from an acceptable|acceptable data source|signed (?:and credentialed )?by a (?:radiologist|pharmacist)|radiology report|test results|carotid|echocardiogram"),
    ("past condition coded as current", r"previously had (?:a |an )?(?:acute )?stroke|history of (?:a )?stroke|old stroke|prior stroke|previous stroke"),
    ("not supported by the records", r"did not support|did not contain sufficient|not supported|did not justify|insufficient|no documentation|illegible|legible medical record"),
]
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
# "For 21 enrollee-years", "For each of the remaining 2", "For the 2 remaining", "For the 1 enrollee-year remaining",
# "For 55 of the 88 enrollee-years", "For 8 of the enrollee-years", "For one enrollee"
BULLET = re.compile(r"(?<!\w)([•o]) For (?:each of )?(?:the )?(?:remaining )?(\d+|one|two|three|four|five|six|seven|eight|nine|ten)"
                    r"(?: remaining)?(?: of the (\d+))? (?:of the )?(?:sampled )?enrollee(?:-?years?|s)?\b", re.I)
HEAD = re.compile(r"Incorrectly Submitted Diagnosis Codes for Acute Stroke(?! and)")
END = re.compile(r"Incorrectly Submitted (?:Diagnosis Codes for|Potentially)|Summary of Incorrectly|INCORRECTLY SUBMITTED|"
                 r"THE POLICIES AND PROCEDURES|[A-Z][A-Z ,'-]{25,}")


def section(no):
    """The acute-stroke section of a report's prose text, or None. Table-of-contents hits (dot leaders) are skipped."""
    t = flat("\n".join(pages(no)))
    if no == "A-02-23-01020":
        m = re.search(r"For 97 sampled enrollees", t)
    else:
        m = next((m for m in HEAD.finditer(t) if "....." not in t[m.end():m.end() + 80]), None)
    if not m:
        return None, t
    rest = t[m.end():]
    e = END.search(rest, 40)
    return rest[: e.start() if e else 6000], t


def first_sentence(body):
    """A bullet's finding is its first sentence; footnotes and examples that follow can mention other conditions."""
    b = re.sub(r"^[•o] ", "", body.strip())
    m = re.search(r"(?<!\b[A-Z])(?<!\d)\.(?=\s|\d|$)", b)
    return b[: m.end()] if m else b


def category(text):
    for name, pat in CATS:
        if re.search(pat, text, re.I):
            return name
    return "other (wording not matched)"


def parse(no):
    sec, full = section(no)
    if sec is None:
        return None
    marks = list(BULLET.finditer(sec))
    items = []
    for i, m in enumerate(marks):
        body = sec[m.start(): marks[i + 1].start() if i + 1 < len(marks) else len(sec)]
        body = re.split(r"\bFor example\b", body)[0]                    # the illustrative quote is not the finding
        n = int(m.group(2)) if m.group(2).isdigit() else WORDS[m.group(2).lower()]
        items.append({"level": 1 if m.group(1) == "•" else 2, "n": n, "of": m.group(3), "text": body.strip(),
                      "first": first_sentence(body)})
    # sub-bullets replace their parent when they add up to it; otherwise the parent stands
    leaves, i = [], 0
    while i < len(items):
        it = items[i]
        kids = []
        j = i + 1
        while j < len(items) and items[j]["level"] == 2:
            kids.append(items[j])
            j += 1
        if it["level"] == 1 and kids and sum(k["n"] for k in kids) == it["n"]:
            leaves += kids
        else:
            leaves += [it] + ([] if it["level"] == 1 and kids else [])
        i = j if it["level"] == 1 else i + 1
    out = []
    for lf in leaves:
        quote = re.sub(r"^[•o] ", "", lf["text"])[:150]
        quote = quote[: quote.rfind(" ")] if len(quote) == 150 else quote
        out.append({"category": category(lf["first"]), "count": lf["n"], "quote": quote,
                    "page": find_page(pages(no), quote[:60]) or ""})
    return out


def run():
    audits = {a["report_no"]: a for a in csv.DictReader(open(D / "audits.csv", encoding="utf-8"))}
    gmap = {m["group_as_written"].strip().lower(): m["normalized_group"] for m in csv.DictReader(open(D / "group_map.csv", encoding="utf-8"))}
    stroke = {g["report_no"]: g for g in csv.DictReader(open(D / "groups.csv", encoding="utf-8"))
              if gmap[g["group_as_written"].strip().lower()] == "Acute stroke"}
    rows, notes = [], []
    hand = list(csv.DictReader(open(D / "error_types_hand.csv", encoding="utf-8"))) if (D / "error_types_hand.csv").exists() else []
    for no, g in stroke.items():
        unsupported = int(g["unsupported"])
        items = parse(no)
        if items is None:
            rows.append({"report_no": no, "group": "Acute stroke", "category": "reason not stated", "count": unsupported,
                         "page": "", "quote": "(no acute-stroke breakdown found in the report text)"})
            notes.append(f"{no}: no section found")
            continue
        # counts OIG states in prose rather than as a bullet, read by hand with quote and page (data/error_types_hand.csv)
        items += [{"category": h["category"], "count": int(h["count"]), "quote": h["quote"], "page": h["page"]}
                  for h in hand if h["report_no"] == no and h["group"] == "Acute stroke"]
        stated = sum(i["count"] for i in items)
        if stated > unsupported:
            notes.append(f"{no}: bullets add to {stated}, more than the {unsupported} unsupported; breakdown not used")
            items = []
            stated = 0
        for i in items:
            rows.append({"report_no": no, "group": "Acute stroke", **i})
        if unsupported - stated:
            rows.append({"report_no": no, "group": "Acute stroke", "category": "reason not stated", "count": unsupported - stated,
                         "page": "", "quote": ""})
    rows.sort(key=lambda r: (audits[r["report_no"]]["issued"], r["report_no"], r["category"]))
    with open(D / "error_types.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["report_no", "group", "category", "count", "page", "quote"])
        w.writeheader()
        w.writerows(rows)
    tot = {}
    for r in rows:
        tot[r["category"]] = tot.get(r["category"], 0) + int(r["count"])
    print(f"acute stroke: {len(stroke)} reports, {sum(tot.values())} unsupported")
    for k, v in sorted(tot.items(), key=lambda kv: -kv[1]):
        print(f"  {v:5d}  {k}")
    for n in notes:
        print("  note:", n)


if __name__ == "__main__":
    run()
