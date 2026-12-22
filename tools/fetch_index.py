#!/usr/bin/env python
"""fetch_index.py - enumerate candidate reports from OIG's own listing, https://oig.hhs.gov/reports/all/.

    python -I -B -X utf8 tools/fetch_index.py probe "<query string>"   # page 1 of one filter combination: count + rows
    python -I -B -X utf8 tools/fetch_index.py crawl "<query string>"   # every page of one combination -> data/index_<tag>.csv
    python -I -B -X utf8 tools/fetch_index.py page <url-path>          # one report landing page (cached)

The listing is server-rendered, 20 cards per page. Filter names and values were read from the page's own <select>
and checkbox HTML (data/enumeration_log.md). The `query`/`search` text box is NOT used: the plan's test showed it is
ignored server-side, so its result can never be evidence of absence.

Politeness: 1 request per second, a descriptive User-Agent, and every response cached under cache/ keyed by URL, so a
re-run fetches nothing new. Standard library only.
"""
import csv, hashlib, html, pathlib, re, sys, time, urllib.parse, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"
BASE = "https://oig.hhs.gov"
UA = "ma-diagnosis-audit-ledger/1.0 (public-interest research; https://github.com/pon00050/ma-diagnosis-audit-ledger)"
_last = [0.0]


def get(url, sub="index", binary=False, fresh=False):
    """Fetch url once, ever: cached by sha256 of the URL. Returns (bytes or str, from_cache).
    fresh=True always refetches (and refreshes the cache): tools/monitor.py needs today's page, not the first one seen."""
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    d = CACHE / sub
    d.mkdir(parents=True, exist_ok=True)
    p = d / (key + (".bin" if binary else ".html"))
    if p.exists() and not fresh:
        b = p.read_bytes()
        return (b if binary else b.decode("utf-8", "replace")), True
    wait = 1.0 - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(3):                       # transient network errors only; an HTTP 4xx is raised at once
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                b = r.read()
            break
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(5)
    _last[0] = time.time()
    p.write_bytes(b)
    (d / (key + ".url")).write_text(url, encoding="utf-8")
    return (b if binary else b.decode("utf-8", "replace")), False


def head(url):
    """HTTP HEAD, same politeness rules: -> (status, headers dict). Transient network errors are retried twice and then
    returned as (0, {}), so one DNS or connection blip cannot crash a weekly run (the caller counts it as 'no size')."""
    req = urllib.request.Request(url, headers={"User-Agent": UA}, method="HEAD")
    for attempt in range(3):
        wait = 1.0 - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, dict(r.headers)
        except urllib.error.HTTPError as e:
            return e.code, {}
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt == 2:
                return 0, {}
            time.sleep(5)
        finally:
            _last[0] = time.time()


CARD = re.compile(r'<li class="usa-card.*?</li>', re.S)


def parse_listing(h):
    rows = []
    for c in CARD.findall(h):
        a = re.search(r'<a [^>]*href="(/reports/[^"]+)"[^>]*>(.*?)</a>', c, re.S)
        if not a:
            continue
        meta = dict((html.unescape(t).strip(), html.unescape(v).strip()) for t, v in
                    re.findall(r'<dt class="pep-metadata__term">(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>', c, re.S))
        typ = next((k for k in meta if k not in ("HHS Agency", "Issued")), "")
        rows.append({"path": a.group(1), "title": html.unescape(re.sub(r"\s+", " ", a.group(2))).strip(),
                     "type": typ, "number": meta.get(typ, ""), "agency": meta.get("HHS Agency", ""),
                     "issued": meta.get("Issued", "")})
    return rows


def last_page(h):
    n = [int(x) for x in re.findall(r'href="\?[^"]*?page=(\d+)', h)]
    return max(n) if n else 1


def listing_url(qs, page):
    q = urllib.parse.parse_qsl(qs, keep_blank_values=True)
    q = [kv for kv in q if kv[0] != "page"] + [("page", str(page))]
    return BASE + "/reports/all/?" + urllib.parse.urlencode(q)


def probe(qs):
    h, _ = get(listing_url(qs, 1))
    rows = parse_listing(h)
    return last_page(h) if rows else 0, rows


def crawl(qs, tag):
    h, _ = get(listing_url(qs, 1))
    n = last_page(h)
    allrows = []
    for p in range(1, n + 1):
        h, cached = get(listing_url(qs, p))
        rows = parse_listing(h)
        if not rows:
            raise SystemExit(f"page {p} of {n} returned no cards: stop (never treat as absence)")
        allrows += rows
        if p % 20 == 0 or p == n:
            print(f"  page {p}/{n}  rows {len(allrows)}", flush=True)
    out = ROOT / "data" / f"index_{tag}.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["path", "title", "type", "number", "agency", "issued"])
        w.writeheader()
        w.writerows(allrows)
    print(f"wrote {out.relative_to(ROOT)}: {len(allrows)} rows, {len({r['path'] for r in allrows})} distinct paths")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "probe":
        pages, rows = probe(sys.argv[2])
        print(f"pages={pages} cards_on_page1={len(rows)}")
        for r in rows[:5]:
            print("  ", r["number"], r["issued"], r["agency"], r["title"][:90])
    elif cmd == "crawl":
        crawl(sys.argv[2], sys.argv[3])
    elif cmd == "page":
        h, c = get(BASE + sys.argv[2], sub="pages")
        print(len(h), "cached" if c else "fetched")
