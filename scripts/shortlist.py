#!/usr/bin/env python3
r"""Turn raw harvest rows into the 40-per-community candidate sheet.

Owns every deterministic decision the prompt used to ask a model to make:
exclusions, restaurant relevance for the mixed subs, crosspost dedupe,
ordering and the per-community cap. Also binds each row to one verbatim
quote and its comment permalink, so `quote_en` becomes a lookup instead
of a transcription.

  & $py shortlist.py --harvest harvest --out candidates.csv \
      --after 2026-05-26 --before 2026-11-26 --per-sub 40

Writes candidates.csv (the 8 report columns, signals/pain blank) and
candidates_evidence.csv (quote provenance + drop reasons, for verify.py).
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

COLUMNS = ["community", "url", "date", "score", "comments", "quote_en", "signals", "pain"]

MIXED_SUBS = {"smallbusiness", "Entrepreneur"}
RESTAURANT = re.compile(
    r"\b(restaurant|cafe|café|coffee shop|bar|pub|kitchen|menu|chef|cook|server|bartender|"
    r"food truck|foodtruck|diner|bistro|pizzeria|bakery|hospitality|catering|hostess|boh|foh)\b",
    re.I,
)
FINANCE = re.compile(
    r"\b(stock|stocks|shares|share price|price target|earnings|analyst|sector roundup|"
    r"market cap|ticker|ipo|valuation|dividend|investors?|quarterly results|q[1-4] fy)\b",
    re.I,
)
NOT_DEMAND = re.compile(
    r"\b(hiring|now hiring|job opening|job posting|apply now|looking for a job|"
    r"for sale|selling (my|our)|lease takeover|buy my|business for sale|"
    r"promo code|discount code|use my code|my new app|now open|grand opening|"
    r"self[- ]promo|shameless plug|newsletter)\b",
    re.I,
)

# --- paid-only mode: prefer evidence that money already moved -------------
PAY_MONEY = re.compile(r"[$£€]\s?\d[\d,]*(?:\.\d{1,2})?|\b\d+\s?(?:usd|dollars?|bucks|gbp|eur)\b", re.I)
PAY_VERB = re.compile(
    r"\b(i pay|i paid|i'm paying|im paying|paying for|i subscribe|subscribed to|"
    r"my subscription|cancel(l)?(ed|ing)|i switched (from|to)|switching (from|to)|"
    r"worth (paying|the money)|would pay|out of pocket)\b",
    re.I,
)
PAY_ANY = re.compile(f"(?:{PAY_MONEY.pattern})|(?:{PAY_VERB.pattern})", re.I)


def load(path):
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def norm(text):
    return " ".join((text or "").split())


def pay_tier(text):
    """strong = money amount AND a payment verb; medium = either alone."""
    if not text:
        return None
    if PAY_MONEY.search(text) and PAY_VERB.search(text):
        return "strong"
    if PAY_ANY.search(text):
        return "medium"
    return None


def evidence_quote(text):
    """The sentence that carries the payment evidence, verbatim."""
    t = norm(text)
    m = PAY_ANY.search(t)
    if not m:
        return None
    start = max(t.rfind(c, 0, m.start()) for c in ".!?")
    start = 0 if start < 0 else start + 1
    ends = [t.find(c, m.end()) for c in ".!?"]
    ends = [x for x in ends if x != -1]
    quote = t[start:(min(ends) + 1) if ends else len(t)].strip()
    if len(quote) < 20:
        quote = t[max(0, m.start() - 70): m.end() + 70].strip()
    return quote if len(quote) >= 12 else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harvest", required=True, help="directory holding posts.csv / comments.csv")
    ap.add_argument("--out", default="candidates.csv")
    ap.add_argument("--after", required=True)
    ap.add_argument("--before", required=True)
    ap.add_argument("--per-sub", type=int, default=40)
    ap.add_argument("--mixed-subs", default="smallbusiness,Entrepreneur")
    ap.add_argument("--paid-only", action="store_true",
                    help="keep only rows carrying payment evidence (money amount or a pay/switch/cancel verb)")
    ap.add_argument("--paid-tier", choices=["any", "strong"], default="any",
                    help="any = money or verb; strong = the quote must carry both")
    args = ap.parse_args()

    harvest = Path(args.harvest)
    posts = load(harvest / "posts.csv")
    comments = load(harvest / "comments.csv")
    mixed = {s.strip() for s in args.mixed_subs.split(",") if s.strip()}
    after, before = args.after, args.before

    by_post = {}
    for c in comments:
        try:
            score = int(c.get("comment_score") or 0)
        except ValueError:
            score = 0
        by_post.setdefault(c["post_url"], []).append(
            {"score": score, "url": c.get("comment_url", ""), "quote": norm(c.get("quote_en"))}
        )

    drops = {"removed": 0, "stickied": 0, "out_of_window": 0, "finance": 0,
             "not_demand": 0, "off_topic": 0, "duplicate": 0}
    kept, seen_url, seen_title = [], set(), set()

    for p in posts:
        community = p["community"]
        url = p["url"]
        date = (p.get("date") or "")[:10]
        if p.get("removed") == "True":
            drops["removed"] += 1
            continue
        if p.get("stickied") == "True":
            drops["stickied"] += 1
            continue
        if not (after <= date <= before):
            drops["out_of_window"] += 1
            continue
        title, body = p.get("title") or "", p.get("selftext") or ""
        haystack = f"{title} {body[:600]}"
        if FINANCE.search(title):
            drops["finance"] += 1
            continue
        if NOT_DEMAND.search(haystack):
            drops["not_demand"] += 1
            continue
        if community in mixed and not RESTAURANT.search(haystack):
            drops["off_topic"] += 1
            continue
        key_title = (community, norm(title).lower())
        if url in seen_url or key_title in seen_title:
            drops["duplicate"] += 1
            continue
        seen_url.add(url)
        seen_title.add(key_title)
        kept.append(p)

    rows, evidence = [], {}
    paid_stats = {"strong": 0, "medium": 0, "no_evidence": 0}
    for community in sorted({p["community"] for p in kept}):
        group = [p for p in kept if p["community"] == community]
        group.sort(key=lambda p: (int(p.get("comments") or 0), int(p.get("score") or 0)), reverse=True)
        taken = 0
        for p in group:
            if taken >= args.per_sub:
                break
            candidates = sorted(by_post.get(p["url"], []), key=lambda c: c["score"], reverse=True)
            if args.paid_only:
                picked = None
                for c in candidates:
                    tier = pay_tier(c["quote"])
                    if tier:
                        picked = (c["quote"], "comment", c["url"], c["score"], tier)
                        break
                if not picked:
                    for text in (p.get("title"), p.get("selftext")):
                        q = evidence_quote(text)
                        if q:
                            picked = (q, "title", "", 0, pay_tier(q) or "medium")
                            break
                if not picked:
                    paid_stats["no_evidence"] += 1
                    continue
                if args.paid_tier == "strong" and picked[4] != "strong":
                    paid_stats["medium"] += 1
                    continue
                quote, source, quote_url, quote_score = picked[0], picked[1], picked[2], picked[3]
                paid_stats[picked[4]] += 1
            else:
                best = candidates[0] if candidates else None
                if best and best["quote"]:
                    quote, source = best["quote"], "comment"
                    quote_url, quote_score = best["url"], best["score"]
                else:
                    quote, source = norm(p.get("title")) or norm(p.get("selftext"))[:300], "title"
                    quote_url, quote_score = "", 0
            taken += 1
            rows.append(
                {
                    "community": community,
                    "url": p["url"],
                    "date": p["date"],
                    "score": int(p.get("score") or 0),
                    "comments": int(p.get("comments") or 0),
                    "quote_en": quote,
                    "signals": "",
                    "pain": "",
                }
            )
            evidence[p["url"]] = {
                "quote_url": quote_url,
                "quote_score": quote_score,
                "quote_source": source,
                "title": norm(p.get("title")),
                "selftext": norm(p.get("selftext"))[:4000],
            }

    out = Path(args.out)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)
    (out.with_name(out.stem + "_evidence.csv")).write_text(
        json.dumps(evidence, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    per_sub = {role: sum(1 for r in rows if r["community"] == role) for role in sorted({r["community"] for r in rows})}
    payload = {"candidates": len(rows), "per_community": per_sub,
               "dropped": {k: v for k, v in drops.items() if v},
               "comment_quotes": sum(1 for v in evidence.values() if v["quote_source"] == "comment"),
               "title_quotes": sum(1 for v in evidence.values() if v["quote_source"] == "title")}
    if args.paid_only:
        payload["paid_only"] = {"tier": args.paid_tier, **paid_stats}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
