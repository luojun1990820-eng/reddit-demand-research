#!/usr/bin/env python3
r"""Re-capture the competitor fixtures and recompute the golden baseline.

Fixtures age. The offline self-test keeps passing because it compares against
a frozen baseline, not against the live web — so after a few months it proves
the code still works, not that the baseline still reflects reality.

Run quarterly:

  & $py scripts\refresh_fixtures.py              # dry run: show what changed
  & $py scripts\refresh_fixtures.py --write      # apply: rewrite .html.gz + expected.json

Dry run is the default on purpose. Refreshing the baseline silently would
retire the very regression it exists to catch, so every change is printed and
has to be approved by typing --write.
"""

import argparse
import gzip
import json
import ssl
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
AUDIT_DIR = HERE.parent / "tests" / "audit"
SOURCES = AUDIT_DIR / "sources.json"
EXPECTED = AUDIT_DIR / "expected.json"
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Accept-Language": "en-US,en;q=0.9",
}


def download(url, timeout=30):
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
        return r.read()


def snapshot(html_bytes, name):
    """Parse a captured page the same way audit_competitors.py does."""
    tmp = AUDIT_DIR / f".refresh-{name}"
    with gzip.open(tmp, "wb") as fh:
        fh.write(html_bytes)
    try:
        sys.path.insert(0, str(HERE))
        import audit_competitors  # noqa: E402

        got = audit_competitors.audit(str(tmp))
    finally:
        tmp.unlink(missing_ok=True)
    return {
        "terms": got["terms"],
        "fields": len(got["inputs"]),
        "platforms": got["platforms"],
        "year": got["year_mentioned"],
    }


def diff(old, new):
    changes = []
    for key in ("terms", "fields", "platforms", "year"):
        if old.get(key) != new.get(key):
            changes.append(f"{key}: {old.get(key)!r} -> {new.get(key)!r}")
    return changes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", action="store_true", help="apply the changes (default is dry run)")
    ap.add_argument("--only", help="refresh a single fixture by name")
    args = ap.parse_args()

    if not SOURCES.exists():
        print(f"missing {SOURCES}", file=sys.stderr)
        return 1
    sources = {k: v for k, v in json.loads(SOURCES.read_text(encoding="utf-8")).items() if not k.startswith("_")}
    old = json.loads(EXPECTED.read_text(encoding="utf-8")) if EXPECTED.exists() else {}
    if args.only:
        sources = {k: v for k, v in sources.items() if k == args.only}
        if not sources:
            print(f"no such fixture: {args.only}", file=sys.stderr)
            return 1

    new_expected, changed, failed = {}, [], []
    for name, url in sorted(sources.items()):
        try:
            raw = download(url)
        except urllib.error.HTTPError as e:
            failed.append(f"{name}: HTTP {e.code}")
            continue
        except Exception as e:
            failed.append(f"{name}: {type(e).__name__}")
            continue
        entry = snapshot(raw, name)
        new_expected[name] = entry
        changes = diff(old.get(name, {}), entry)
        if changes:
            changed.append((name, changes, raw))
            print(f"CHANGED {name}  ({len(raw) // 1024} KB)")
            for c in changes:
                print(f"    {c}")
        else:
            print(f"same    {name}")
            if args.write:
                with gzip.open(AUDIT_DIR / name, "wb") as fh:
                    fh.write(raw)

    for f in failed:
        print(f"FAILED  {f}", file=sys.stderr)

    if not args.write:
        print(
            f"\nDRY RUN: {len(changed)} changed, {len(failed)} failed. "
            f"Re-run with --write to apply, then run scripts\\selftest.py.",
            file=sys.stderr,
        )
        return 0 if not failed else 1

    # A failed download must never silently drop a baseline entry: refuse the
    # whole write and let the operator retry.
    if failed:
        print(
            f"\nABORTED: {len(failed)} fixture(s) failed to download; expected.json left untouched. "
            f"Re-run when the pages are reachable.",
            file=sys.stderr,
        )
        return 1

    for name, _changes, raw in changed:
        with gzip.open(AUDIT_DIR / name, "wb") as fh:
            fh.write(raw)
    payload = {"_refreshed": datetime.now(timezone.utc).strftime("%Y-%m-%d")}
    payload.update({k: v for k, v in old.items() if not k.startswith("_")})
    payload.update(new_expected)
    EXPECTED.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nWROTE {len(changed)} fixture(s) + expected.json. 现在跑 selftest 确认基线一致。", file=sys.stderr)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
