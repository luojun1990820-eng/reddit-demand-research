#!/usr/bin/env python3
r"""Harvest Reddit posts and top comments from the arctic-shift archive.

Keyless. Gives real url / date / score / num_comments / comment permalinks,
which is what the final CSV and the "never invent a number" rule need.

The last30days engine samples subreddit listing pages, so a 6-month window
comes back with a handful of posts. This pages the archive backwards by
timestamp instead, so a window is actually covered.

Run with any Python 3.10+ interpreter (stdlib only):
  python3 harvest.py --subs restaurateur,BarOwners --after 2026-05-26 --before 2026-11-26
"""

import argparse
import csv
import json
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

API = "https://arctic-shift.photon-reddit.com/api/posts/search"
TREE = "https://arctic-shift.photon-reddit.com/api/comments/tree"
UA = {"User-Agent": "Mozilla/5.0 (reddit-demand-harvest)"}
PAGE = 100  # archive cap per request


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def get(url, tries=3, pause=2.0):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=60) as resp:
                return json.loads(resp.read().decode("utf-8", "replace"))
        except Exception as exc:  # 422 "slow down" / timeout / 5xx
            last = exc
            wait = pause * (i + 1)
            log(f"  retry {i + 1}/{tries} in {wait:.1f}s: {exc}")
            time.sleep(wait)
    raise SystemExit(f"request failed: {url} :: {last}")


def iso(epoch):
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%d %H:%M")


def harvest_posts(sub, after, before, max_pages, pause):
    """Page the archive newest -> oldest until the window start or the page cap."""
    rows, seen, cursor = [], set(), before
    for page in range(max_pages):
        query = urllib.parse.urlencode(
            {"subreddit": sub, "after": after, "before": str(cursor), "limit": PAGE, "sort": "desc"}
        )
        data = get(API + "?" + query).get("data") or []
        if not data:
            log(f"  r/{sub}: empty page {page + 1}, stop")
            break
        added = 0
        for row in data:
            pid = row.get("id")
            if not pid or pid in seen:
                continue
            seen.add(pid)
            rows.append(row)
            added += 1
        oldest = min(int(r.get("created_utc") or 0) for r in data)
        log(f"  r/{sub}: page {page + 1} +{added} (total {len(rows)}), oldest {iso(oldest)}")
        if iso(oldest)[:10] <= after or added == 0:
            break
        cursor = oldest
        time.sleep(pause)
    return rows


def flatten(nodes):
    """Walk the t1 tree the archive returns; replies arrive as a listing dict."""
    for node in nodes or []:
        body = node.get("data") if isinstance(node, dict) else None
        if not isinstance(body, dict):
            continue
        if node.get("kind") == "t1":
            yield body
        replies = body.get("replies")
        children = replies.get("data", {}).get("children") if isinstance(replies, dict) else replies
        if isinstance(children, list):
            yield from flatten(children)


def harvest_comments(post_id, limit, pause):
    query = urllib.parse.urlencode({"link_id": f"t3_{post_id}", "limit": limit})
    payload = get(f"{TREE}?{query}")
    rows = []
    for body in flatten(payload.get("data") or []):
        author = body.get("author") or ""
        text = body.get("body") or ""
        if author in ("[deleted]", "[removed]") or text in ("[deleted]", "[removed]"):
            continue
        permalink = body.get("permalink") or ""
        rows.append(
            {
                "score": int(body.get("score") or 0),
                "date": iso(body.get("created_utc") or 0),
                "author": author,
                "excerpt": " ".join(text.split()),
                "url": f"https://www.reddit.com{permalink}" if permalink else "",
                "depth": int(body.get("depth") or 0),
            }
        )
    rows.sort(key=lambda r: r["score"], reverse=True)
    time.sleep(pause)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--subs", required=True, help="comma-separated, no r/ prefix")
    ap.add_argument("--after", required=True, help="YYYY-MM-DD, window start inclusive")
    ap.add_argument("--before", required=True, help="YYYY-MM-DD, window end inclusive")
    ap.add_argument("--out", default="harvest", help="output directory")
    ap.add_argument("--max-pages", type=int, default=30, help="page cap per sub (100 posts/page)")
    ap.add_argument("--comment-posts", type=int, default=15, help="posts per sub to pull comments for")
    ap.add_argument("--comment-limit", type=int, default=100, help="comment rows requested per post")
    ap.add_argument("--min-comments", type=int, default=3, help="only pull comments for posts with >= N comments")
    ap.add_argument("--pause", type=float, default=1.2, help="seconds between requests")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    subs = [s.strip().removeprefix("r/") for s in args.subs.split(",") if s.strip()]
    stats, post_rows, comment_rows = {}, [], []

    for sub in subs:
        log(f"harvesting r/{sub} {args.after} -> {args.before}")
        raw = harvest_posts(sub, args.after, args.before, args.max_pages, args.pause)
        kept = []
        for row in raw:
            permalink = row.get("permalink") or ""
            url = f"https://www.reddit.com{permalink}" if permalink else row.get("url") or ""
            if not url:
                continue
            item = {
                "community": sub,
                "id": row.get("id") or "",
                "url": url,
                "date": iso(row.get("created_utc") or 0),
                "score": int(row.get("score") or 0),
                "comments": int(row.get("num_comments") or 0),
                "title": " ".join((row.get("title") or "").split()),
                "author": row.get("author") or "",
                "flair": row.get("link_flair_text") or "",
                "is_self": bool(row.get("is_self")),
                "stickied": bool(row.get("stickied")),
                "over_18": bool(row.get("over_18")),
                "removed": bool(row.get("removed_by_category")),
                "crosspost": bool(row.get("crosspost_parent")),
                "selftext": " ".join((row.get("selftext") or "").split())[:4000],
                "comments_pulled": 0,
            }
            post_rows.append(item)
            kept.append(item)

        dates = sorted(p["date"][:10] for p in kept)
        months = {}
        for d in dates:
            months[d[:7]] = months.get(d[:7], 0) + 1
        candidates = sorted(
            [p for p in kept if p["comments"] >= args.min_comments and not p["removed"] and not p["stickied"]],
            key=lambda p: (p["comments"], p["score"]),
            reverse=True,
        )[: args.comment_posts]
        for post in candidates:
            log(f"  comments for {post['id']} ({post['comments']} c, {post['score']} s)")
            for c in harvest_comments(post["id"], args.comment_limit, args.pause):
                comment_rows.append(
                    {
                        "community": sub,
                        "post_url": post["url"],
                        "post_title": post["title"],
                        "post_date": post["date"],
                        "comment_url": c["url"],
                        "comment_date": c["date"],
                        "comment_score": c["score"],
                        "comment_author": c["author"],
                        "quote_en": c["excerpt"],
                    }
                )
            post["comments_pulled"] = sum(1 for c in comment_rows if c["post_url"] == post["url"])

        stats[sub] = {
            "posts": len(kept),
            "window_from": dates[0] if dates else None,
            "window_to": dates[-1] if dates else None,
            "by_month": dict(sorted(months.items())),
            "median_comments": statistics.median([p["comments"] for p in kept]) if kept else 0,
            "median_score": statistics.median([p["score"] for p in kept]) if kept else 0,
            "comment_threads_pulled": len(candidates),
            "pages_capped": len(kept) >= args.max_pages * PAGE,
        }

    def write_csv(path, rows):
        if not rows:
            path.write_text("", encoding="utf-8")
            return
        with path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
            writer.writeheader()
            writer.writerows(rows)

    write_csv(out / "posts.csv", post_rows)
    write_csv(out / "comments.csv", comment_rows)
    (out / "stats.json").write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(stats, ensure_ascii=False, indent=2))
    log(f"\nwrote {len(post_rows)} posts, {len(comment_rows)} comments -> {out.resolve()}")


if __name__ == "__main__":
    main()
