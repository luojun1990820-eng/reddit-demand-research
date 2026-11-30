#!/usr/bin/env python3
r"""Self-test: prove the pipeline still detects the mistakes it claims to catch.

Five cases. Four run verify.py against tests/ fixtures (one clean sheet that
must pass, three corrupted sheets that must fail on the named check). The
fifth replays audit_competitors.py against saved competitor HTML so the gate
tool keeps working without the network.

Exit 0 only when every expectation holds.
"""

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
TESTS = SKILL / "tests"
AUDIT_DIR = TESTS / "audit"
ARGS = ["--harvest", str(TESTS / "harvest"), "--after", "2026-10-01", "--before", "2026-11-26", "--per-sub", "3"]

VERIFY_CASES = [
    ("tagged.csv", 0, None),
    ("bad_score.csv", 1, "[score]"),
    ("bad_quote.csv", 1, "[quote]"),
    ("bad_signals.csv", 1, "[signals]"),
]

# feedback.md 的每一条都是一次踩坑。编辑时整行替换会悄悄吃掉记录,
# 所以这里锁住必须存在的关键词。
REQUIRED_FEEDBACK = [
    "循环论证",
    "竞品覆盖",
    "快照会过期",
    "基线过期",
    "年度词",
    "Keyword Planner",
    "paid-only",
    "cancel",
]


def run_verify():
    ok = True
    for name, want_code, want_text in VERIFY_CASES:
        target = TESTS / name
        if not target.exists():
            print(f"FAIL  {name}: fixture not found")
            ok = False
            continue
        proc = subprocess.run(
            [sys.executable, str(HERE / "verify.py"), "--tagged", str(target)] + ARGS,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        out = (proc.stdout or "") + (proc.stderr or "")
        code_ok = proc.returncode == want_code
        text_ok = want_text is None or want_text in out
        status = "OK  " if (code_ok and text_ok) else "FAIL"
        reason = "" if (code_ok and text_ok) else f" (exit {proc.returncode}, want {want_code}; text {want_text!r})"
        print(f"{status} verify {name:<16} exit={proc.returncode}{reason}")
        if not (code_ok and text_ok):
            ok = False
            for line in out.strip().splitlines()[:3]:
                print(f"        {line}")
    return ok


def run_audit():
    """Replay the competitor gate tool against saved HTML; no network."""
    expected_file = AUDIT_DIR / "expected.json"
    if not expected_file.exists():
        print("FAIL  audit: expected.json not found")
        return False
    try:
        sys.path.insert(0, str(HERE))
        import audit_competitors  # noqa: E402
    except Exception as e:  # pragma: no cover
        print(f"FAIL  audit: import failed ({type(e).__name__})")
        return False

    raw = json.loads(expected_file.read_text(encoding="utf-8"))
    expected = {k: v for k, v in raw.items() if not k.startswith("_")}
    bad = []
    for name, want in sorted(expected.items()):
        path = AUDIT_DIR / name
        if not path.exists():
            bad.append(f"{name}: fixture missing")
            continue
        got = audit_competitors.audit(str(path))
        if got["terms"] != want["terms"]:
            bad.append(f"{name}: terms {got['terms']!r} != {want['terms']!r}")
        if (got["year_mentioned"] or "") != (want.get("year") or ""):
            bad.append(f"{name}: year {got['year_mentioned']!r} != {want.get('year')!r}")
        if got["platforms"] != want["platforms"]:
            bad.append(f"{name}: platforms {got['platforms']} != {want['platforms']}")
        if len(got["inputs"]) != want["fields"]:
            bad.append(f"{name}: fields {len(got['inputs'])} != {want['fields']}")

    total = len(expected)
    if bad:
        print(f"FAIL  audit (offline fixtures)  {total - len(bad)}/{total} match")
        for b in bad[:6]:
            print(f"        {b}")
        return False
    print(f"OK   audit (offline fixtures)  {total}/{total} match")
    stale_warning(raw.get("_refreshed"))
    return True


def stale_warning(refreshed):
    """Warn when the baseline is old. Never fails: a stale baseline still
    proves the code works, it just stops proving the web still looks like it."""
    limit = int(os.environ.get("SELFTEST_MAX_AGE_DAYS", "120"))
    if not refreshed:
        print(f"WARN  audit baseline has no _refreshed date; run scripts\\refresh_fixtures.py --write")
        return
    try:
        when = datetime.strptime(refreshed, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    except ValueError:
        print(f"WARN  audit baseline _refreshed={refreshed!r} is not YYYY-MM-DD")
        return
    days = (datetime.now(timezone.utc) - when).days
    if days > limit:
        print(
            f"WARN  audit baseline refreshed {days} days ago (limit {limit}); "
            f"the fixtures no longer reflect the live pages. Run scripts\\refresh_fixtures.py"
        )


def run_feedback():
    """Every recorded lesson must still be in feedback.md. Editing a table row
    by replacing it silently deletes the record; this catches that."""
    path = SKILL / "feedback.md"
    if not path.exists():
        print("FAIL  feedback.md missing")
        return False
    text = path.read_text(encoding="utf-8")
    missing = [k for k in REQUIRED_FEEDBACK if k not in text]
    if missing:
        print(f"FAIL  feedback.md lost {len(missing)} record(s): {', '.join(missing)}")
        return False
    print(f"OK   feedback.md keeps all {len(REQUIRED_FEEDBACK)} records")
    return True


def main():
    ok = run_verify()
    ok = run_audit() and ok
    ok = run_feedback() and ok
    print("\nSELFTEST PASS" if ok else "\nSELFTEST FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
