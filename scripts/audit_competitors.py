#!/usr/bin/env python3
r"""Build a competitor capability table before claiming a gap exists.

The failure this prevents: "the official tool only does half, so there is
room for us". Usually someone already filled that half, and the claim was
never checked.

It fetches each URL and reports what the page actually offers: form field
count, whether cost / shipping / ads / returns are modelled, which
platforms it names, and the year it states. Read the table, not the copy.

  & $py audit_competitors.py https://a.com/tool https://b.com/tool --out report.md
  & $py audit_competitors.py --file urls.txt --json raw.json
  & $py audit_competitors.py tests\audit\yotpo.html.gz      # offline fixture

Always exits 0 (read-only survey). Per-URL failures are reported.
"""

import argparse
import gzip
import html
import json
import re
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}
PLATFORMS = ["ebay", "amazon", "etsy", "shopify", "walmart", "paypal", "square", "tiktok"]

# The columns that decide whether the assumed gap is real.
CAPABILITY = [
    ("profit", r"profit|net payout|margin"),
    ("shipping", r"shipping|postage"),
    ("ads", r"advertis|promoted|offsite|ad spend|ad fee|\bppc\b"),
    ("returns", r"\breturns?\b|refund"),
]


def fetch(url, timeout=25):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return r.read().decode("utf-8", "replace"), r.getcode()


def read_source(target, timeout=25):
    """A URL is fetched live; anything else is read from disk (.html or .html.gz)."""
    if target.startswith(("http://", "https://")):
        return fetch(target, timeout)
    path = Path(target)
    data = path.read_bytes()
    if path.suffix == ".gz":
        data = gzip.decompress(data)
    return data.decode("utf-8", "replace"), 200


def flat_text(page):
    stripped = re.sub(r"<script.*?</script>|<style.*?</style>", " ", page, flags=re.S | re.I)
    return " ".join(re.sub(r"<[^>]+>", " ", stripped).split())


def audit(url):
    page, code = read_source(url)
    low = flat_text(page).lower()
    title = (re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I) or [None, ""])[1]
    h1 = (re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S | re.I) or [None, ""])[1]
    inputs = re.findall(
        r'<input[^>]*?(?:name|id|placeholder|aria-label)="([^"]{2,48})"', page, re.I
    )
    year = re.search(r"(?:©|&copy;|copyright)[^\d]{0,10}(20\d\d)", low)
    years_in_title = re.findall(r"\b(20\d\d)\b", title)
    return {
        "url": url,
        "status": code,
        "title": " ".join(html.unescape(title).split()).replace("|", "/")[:120],
        "h1": " ".join(re.sub(r"<[^>]+>", "", html.unescape(h1)).split())[:100],
        "inputs": sorted(set(inputs))[:24],
        "terms": {name: bool(re.search(pattern, low)) for name, pattern in CAPABILITY},
        "platforms": [p for p in PLATFORMS if p in low],
        "year_mentioned": year.group(1) if year else (years_in_title[0] if years_in_title else ""),
        "page_kb": len(page) // 1024,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("urls", nargs="*")
    ap.add_argument("--file", help="file with one URL per line")
    ap.add_argument("--out", help="write the markdown table here")
    ap.add_argument("--json", help="write raw results here")
    args = ap.parse_args()

    urls = list(args.urls)
    if args.file:
        urls += [l.strip() for l in Path(args.file).read_text(encoding="utf-8").splitlines() if l.strip()]
    if not urls:
        ap.error("give at least one URL, or --file")

    rows = []
    for url in urls:
        try:
            rows.append(audit(url))
            print(f"OK   {url}", file=sys.stderr)
        except urllib.error.HTTPError as e:
            rows.append({"url": url, "status": e.code, "error": "http"})
            print(f"HTTP {e.code} {url}", file=sys.stderr)
        except Exception as e:
            rows.append({"url": url, "status": 0, "error": type(e).__name__})
            print(f"ERR  {url} {type(e).__name__}", file=sys.stderr)

    names = [name for name, _ in CAPABILITY]
    head = ["site", "platforms", "fields"] + names + ["year", "KB"]
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for r in rows:
        if r.get("status") != 200:
            site = re.sub(r"^https?://(www\.)?", "", r["url"]).split("/")[0]
            lines.append(f'| {site} | — | — | ' + " | ".join(["—"] * (len(names) + 2)) + " |")
            continue
        site = re.sub(r"^https?://(www\.)?", "", r["url"]).split("/")[0]
        marks = ["YES" if r["terms"].get(n) else "-" for n in names]
        lines.append(
            f'| {site} · {r["title"][:40]} | {",".join(r["platforms"]) or "-"} | {len(r["inputs"])} | '
            + " | ".join(marks)
            + f' | {r["year_mentioned"] or "-"} | {r["page_kb"]} |'
        )

    table = "\n".join(lines)
    print(table)
    if args.out:
        Path(args.out).write_text(table + "\n", encoding="utf-8")
    if args.json:
        Path(args.json).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    print(
        "\n判读:\n"
        "  1. profit=YES 且 fields>5 → 到手利润已是基础功能,不是差异点。\n"
        "  2. ads=YES 或 returns=YES → 你假设的缺口已被人填了。\n"
        "  3. platforms 全是单平台 → 跨平台可能仍空;反之亦然。\n"
        "  4. 结论只能写:可做 / 待验证(缺哪个数) / 不做(哪条被覆盖)。",
        file=sys.stderr,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
