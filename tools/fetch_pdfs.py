#!/usr/bin/env python
"""fetch_pdfs.py - download each candidate report's landing page and PDF, and write text extracts.

    python -I -B -X utf8 tools/fetch_pdfs.py fetch      # data/candidates.csv -> cache/pages, sources/<no>.pdf + .txt + .layout.txt
    python -I -B -X utf8 tools/fetch_pdfs.py text       # re-run pdftotext on the saved PDFs (no network)
    python -I -B -X utf8 tools/fetch_pdfs.py manifest   # sources/MANIFEST.csv (sha256 of every file in sources/)

Downloaded files are untrusted data: they live only in sources/ and cache/, are never executed, and are read only as
bytes or as text written by pdftotext (mingw64). pdftotext runs twice: plain (prose; default reading order) and
-layout (tables). check.py reads only the saved .txt files, so it needs neither the network nor pdftotext.
Landing pages and PDFs go through the same 1 request/second cache as fetch_index.py.
"""
import csv, hashlib, html, pathlib, re, shutil, subprocess, sys, urllib.parse

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))           # -I drops the script dir; add tools/ (our own code) explicitly
from fetch_index import BASE, get                 # noqa: E402

SRC = ROOT / "sources"
PDFTOTEXT = shutil.which("pdftotext") or "C:/Program Files/Git/mingw64/bin/pdftotext.exe"


def safe(no):
    return re.sub(r"[^A-Za-z0-9-]", "_", no)


def pdf_link(page_html):
    """The report's own PDF link on its landing page. Prefer the 'Complete Report' document."""
    links = [html.unescape(u) for u in re.findall(r'href="([^"]+\.pdf)"', page_html, re.I)]
    links = [u for u in links if "/documents/" in u or u.startswith("/oas/") or "oig.hhs.gov" in u]
    full = [u for u in links if "complete" in u.lower() or "full" in u.lower()]
    pick = (full or links or [None])[0]
    return urllib.parse.urljoin(BASE, pick) if pick else None


def to_text(pdf, out, mode):
    """mode: "" (prose), "layout" (columns kept; scrambles many tables) or "raw" (content-stream order: the
    per-group results tables come out one row per group, which is what extract.py parses)."""
    args = [PDFTOTEXT, "-enc", "UTF-8"] + ([f"-{mode}"] if mode else []) + [str(pdf), str(out)]
    subprocess.run(args, check=True, capture_output=True)


def fetch():
    SRC.mkdir(exist_ok=True)
    rows = list(csv.DictReader(open(ROOT / "data" / "candidates.csv", encoding="utf-8")))
    out = []
    for r in rows:
        h, _ = get(BASE + r["path"], sub="pages")
        url = pdf_link(h)
        if not url:
            print("  NO PDF LINK", r["number"], r["path"])
            out.append({**r, "pdf_url": "", "status": "no pdf link"})
            continue
        b, cached = get(url.replace(" ", "%20"), sub="pdf", binary=True)
        if not b.startswith(b"%PDF"):
            print("  NOT A PDF", r["number"], url)
            out.append({**r, "pdf_url": url, "status": "not a pdf"})
            continue
        p = SRC / f"{safe(r['number'])}.pdf"
        p.write_bytes(b)
        for mode in ("", "layout", "raw"):
            to_text(p, p.with_suffix(f".{mode}.txt" if mode else ".txt"), mode)
        out.append({**r, "pdf_url": url, "status": "ok"})
        print("  ok", r["number"], "cached" if cached else "fetched", len(b))
    with open(ROOT / "data" / "candidates_fetched.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    print(f"{sum(o['status'] == 'ok' for o in out)} of {len(out)} PDFs saved")


def retext():
    """Re-run pdftotext on every saved PDF (no network)."""
    for p in sorted(SRC.glob("*.pdf")):
        for mode in ("", "layout", "raw"):
            to_text(p, p.with_suffix(f".{mode}.txt" if mode else ".txt"), mode)
    print("re-extracted", len(list(SRC.glob("*.pdf"))), "PDFs")


def manifest():
    files = sorted(p for p in SRC.iterdir() if p.is_file() and p.name != "MANIFEST.csv")
    with open(SRC / "MANIFEST.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["file", "bytes", "sha256"])
        for p in files:
            w.writerow([p.name, p.stat().st_size, hashlib.sha256(p.read_bytes()).hexdigest()])
    print(f"MANIFEST.csv: {len(files)} files")


if __name__ == "__main__":
    {"fetch": fetch, "manifest": manifest, "text": retext}[sys.argv[1]]()
