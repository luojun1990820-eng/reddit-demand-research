#!/usr/bin/env python3
r"""Hard checks for the tagged Reddit demand sheet.

Every rule the prompt used to state in prose becomes a check here. A row
that fails a check is named by row number with the evidence attached, so
"违反即作废" is executable instead of aspirational.

  & $py verify.py --tagged tagged.csv --harvest harvest \
      --after 2026-05-26 --before 2026-11-26

Exit 0 = all checks pass. Exit 1 = at least one failure (printed).
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

COLUMNS = ["community", "url", "date", "score", "comments", "quote_en", "signals", "pain"]
SIGNALS = re.compile(r"^S[1-4](\+S[1-4]){0,3}$")


def load(path):
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def norm(text):
    return " ".join((text or "").split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tagged", required=True)
    ap.add_argument("--harvest", required=True)
    ap.add_argument("--after", required=True)
    ap.add_argument("--before", required=True)
    ap.add_argument("--per-sub", type=int, default=40)
    ap.add_argument("--allow-empty-tags", action="store_true", help="draft mode: signals/pain may be blank")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    rows = load(Path(args.tagged))
    harvest = Path(args.harvest)
    posts = {p["url"]: p for p in load(harvest / "posts.csv")}
    comments = load(harvest / "comments.csv")

    excerpts = {}
    for c in comments:
        excerpts.setdefault(c["post_url"], []).append(norm(c.get("quote_en")))
    comment_urls = {c.get("comment_url") for c in comments}

    fails = []

    def fail(row_no, check, detail):
        fails.append({"row": row_no, "check": check, "detail": detail})

    with Path(args.tagged).open(encoding="utf-8-sig", newline="") as fh:
        header = next(csv.reader(fh), [])
    if header != COLUMNS:
        fail(0, "schema", f"header must be {','.join(COLUMNS)}, got {','.join(header)}")

    if not rows:
        fail(0, "empty", "no data rows")

    seen = {}
    for i, row in enumerate(rows, start=2):
        url = (row.get("url") or "").strip()
        community = (row.get("community") or "").strip()
        post = posts.get(url)
        if not post:
            fail(i, "url", f"{url!r} is not in posts.csv")
            continue
        if community != post["community"]:
            fail(i, "community", f"{community!r} != posts.csv {post['community']!r}")
        date = (row.get("date") or "")[:10]
        if date != (post.get("date") or "")[:10]:
            fail(i, "date", f"{date!r} != posts.csv {(post.get('date') or '')[:10]!r}")
        if not (args.after <= date <= args.before):
            fail(i, "window", f"{date} outside {args.after}..{args.before}")
        for field in ("score", "comments"):
            try:
                got, want = int(row.get(field) or 0), int(post.get(field) or 0)
            except ValueError:
                fail(i, field, f"{row.get(field)!r} is not an integer")
                continue
            if got != want:
                fail(i, field, f"{got} != posts.csv {want}")

        quote = norm(row.get("quote_en"))
        if not quote:
            fail(i, "quote", "empty quote_en")
        elif quote != "UNVERIFIED":
            sources = [norm(post.get("title")), norm(post.get("selftext"))] + excerpts.get(url, [])
            if not any(quote in s for s in sources if s):
                fail(i, "quote", "not a verbatim substring of title, selftext, or a harvested comment")

        signals = (row.get("signals") or "").strip()
        pain = (row.get("pain") or "").strip()
        if not args.allow_empty_tags:
            if not signals:
                fail(i, "signals", "empty")
            elif signals != "UNVERIFIED" and not SIGNALS.match(signals):
                fail(i, "signals", f"{signals!r} is not S1..S4 joined by '+'")
            elif signals != "UNVERIFIED":
                parts = signals.split("+")
                if len(set(parts)) != len(parts):
                    fail(i, "signals", f"{signals!r} repeats a tag")
            if not pain:
                fail(i, "pain", "empty")

        if url in seen:
            fail(i, "duplicate", f"same url as row {seen[url]}")
        else:
            seen[url] = i

    counts = {}
    for row in rows:
        counts[row.get("community")] = counts.get(row.get("community"), 0) + 1
    for community, n in counts.items():
        if n > args.per_sub:
            fail(0, "cap", f"{community} has {n} rows (limit {args.per_sub})")

    evidence_file = Path(args.tagged).with_name(Path(args.tagged).stem + "_evidence.csv")
    if evidence_file.exists():
        evidence = json.loads(evidence_file.read_text(encoding="utf-8"))
        for i, row in enumerate(rows, start=2):
            meta = evidence.get((row.get("url") or "").strip())
            if not meta:
                continue
            if meta.get("quote_source") == "comment" and meta.get("quote_url") not in comment_urls:
                fail(i, "quote_url", f"{meta.get('quote_url')!r} is not in comments.csv")

    report = {
        "rows": len(rows),
        "per_community": counts,
        "checks": ["schema", "url", "community", "date", "window", "score", "comments",
                   "quote", "signals", "pain", "duplicate", "cap", "quote_url"],
        "failures": len(fails),
        "detail": fails[:40],
    }
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for f in fails:
            print(f"FAIL row {f['row']} [{f['check']}] {f['detail']}")
        print(f"\n{'PASS' if not fails else 'FAIL'}  rows={len(rows)}  failures={len(fails)}")
        print("per_community: " + json.dumps(counts, ensure_ascii=False))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
