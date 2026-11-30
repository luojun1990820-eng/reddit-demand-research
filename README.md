# reddit-demand-research

[![selftest](https://github.com/luojun1990820-eng/reddit-demand-research/actions/workflows/selftest.yml/badge.svg)](https://github.com/luojun1990820-eng/reddit-demand-research/actions/workflows/selftest.yml)

Turn Reddit complaints into a **verifiable opportunity pool** — every quote, score and link traceable to a row in a CSV you can open.

A [DeepSeek Harness](https://github.com/) skill, but the scripts are plain Python and run anywhere.

```
harvest ──► select ──► tag (you) ──► verify ──► aggregate
 (archive)  (candidates)  (S1–S4)     (13 checks)   (Top 10)
```

## What it proves — and what it does not

It proves: **the pain is real, how common it is, and how people phrase it.**

It does **not** prove: that people search for it on Google, that they will pay, or that it can be built.

So the default output is a **candidate pool, not an opportunity list**. Turning a pool into an opportunity requires the decision gate in [`references/decision-gate.md`](references/decision-gate.md): pain is stock, search is the entrance, and the two are not equivalent.

## Why not just "search the web"

Every number, quote and URL comes from a saved CSV, not from the model's memory:

- Links may only come from the `url` column; comment links only from `quote_url`.
- `quote_en` is copied verbatim — one changed word and `verify.py` fails the run.
- 13 hard checks must pass before anything is delivered. Non-zero exit = not delivered.

## Install

```bash
# macOS / Linux
cp -r reddit-demand-research ~/.dsh/skills/reddit-demand-research

# Windows
Copy-Item -Recurse .\reddit-demand-research "$env:USERPROFILE\.dsh\skills\reddit-demand-research"
```

Requires Python **3.10+**, standard library only — no `pip install`, no API keys.

## Quickstart

```bash
export SKILL="$(pwd)"          # run from the skill directory
export PYTHONIOENCODING=utf-8

# 1. harvest 6 months of posts + top comments
python3 scripts/harvest.py \
  --subs restaurateur,BarOwners \
  --after 2026-05-26 --before 2026-11-26 \
  --out ./harvest

# 2. score and shortlist candidates
python3 scripts/shortlist.py --harvest ./harvest --out ./candidates.csv --per-sub 40

# 3. tag: copy candidates.csv -> tagged.csv, fill `signals` (S1..S4) and `pain`
# 4. verify: 13 checks, non-zero exit means do not deliver
python3 scripts/verify.py --tagged ./tagged.csv --harvest ./harvest

# 5. aggregate by pain into a Top 10
```

Windows PowerShell equivalents are in [`SKILL.md`](SKILL.md).

## Scripts

| Script | Input → output | Role |
|---|---|---|
| `scripts/harvest.py` | params → `posts.csv`, `comments.csv`, `stats.json` | Pages the archive backwards by timestamp; pulls top comments with permalinks |
| `scripts/shortlist.py` | `harvest/` → `candidates.csv`, `candidates_evidence.csv` | Exclusions, relevance filter, crosspost dedupe, ranking, N per community |
| `scripts/verify.py` | `tagged.csv` + `harvest/` → exit code | 13 hard checks |
| `scripts/audit_competitors.py` | URL list → capability table | Scrapes competitor pages: platform coverage, field count, ads/returns handling |
| `scripts/selftest.py` | none | 1 positive + 3 negative fixtures, offline audit replay, feedback regression |
| `scripts/refresh_fixtures.py` | none (dry-run by default) | Re-baselines the audit fixtures; `--write` to persist |
| `scripts/check_frontmatter.py` | none | Validates the `SKILL.md` frontmatter contract (kebab-case name, description) |

## Two lenses: pain and money

Default mode picks the posts with the most complaints. `--paid-only` switches to posts where **money already moved** — the quote must contain an amount or a payment verb ("I paid / subscribed / switched / cancelled").

`--paid-tier any` (default) accepts either; `--paid-tier strong` requires **both** amount and verb — fewer, but harder.

Known weakness: `cancel` can misread "cancel an order" as "cancel a subscription". Eyeball strong-mode hits.

## 13 hard checks

`verify.py` enforces, among others: URLs exist in the harvest, quotes match the source comment verbatim, scores are integers within the harvested range, signal codes are from the S1–S4 set, no duplicate rows, no invented communities, and required columns are non-empty for every delivered row. See [`references/workflow.md`](references/workflow.md) for the full list and the CSV column contract.

## Self-test

```bash
python3 scripts/selftest.py     # expect 6 lines OK and exit 0
```

6 cases: 4 run `verify.py` (1 clean sample must PASS, 3 corrupted samples must FAIL on the expected check), 1 replays `audit_competitors.py` against 4 stored HTML fixtures, 1 asserts the 8 historical lessons in `feedback.md` are still present. Fully offline.

Re-baseline the audit fixtures quarterly, otherwise case 5 only proves "the code still runs", not "the baseline still reflects reality".

## CI

`.github/workflows/selftest.yml` runs on every push and pull request (Python 3.10 and 3.12, `ubuntu-latest`, no network, no secrets):

| Step | What it proves |
|---|---|
| `python scripts/selftest.py` | the 6 offline cases still hold — the negative fixtures still fail on the expected check, the audit replay still matches, the 8 feedback lessons are still present |
| `python scripts/check_frontmatter.py` | `SKILL.md` still has a valid kebab-case `name` and a usable description |

The frontmatter check matters more than it looks: DSH silently drops a skill with invalid frontmatter, so a typo there is indistinguishable from "the skill does not exist". CI is the only place that surfaces it.

## Data source

Reads the public Reddit **arctic-shift** archive (keyless). The fetching approach is derived from [last30days](https://github.com/mvanhorn/last30days-skill) (MIT); this skill does not depend on its engine, uses the same archive endpoint, and adds historical backward paging that it lacks.

**Privacy note:** the test fixtures under `tests/harvest/` are real public Reddit samples with **usernames replaced by `u_anon_NNNN`**. Post text is unmodified so the quote-verification checks stay meaningful.

## License

MIT — see [LICENSE](LICENSE).

---

## 中文速览

把 Reddit 社区抱怨变成**带出处、可复核的需求证据库**：采集（6 个月帖子 + 高赞评论）→ 选片 → 打标（S1 抱怨 / S2 找工具 / S3 比替代 / S4 付费意愿）→ 13 项硬检查 → 聚合 Top 10。

- 只证明「痛是真的、有多普遍、原话怎么说」；**不**证明有人搜、有人付、做得出。
- 所有数字落盘成 CSV，链接和原话都能回到某一行；改写一个词就会被 `verify.py` 抓出来。
- 只依赖 Python 3.10+ 标准库，不需要任何 Key。
- `--paid-only` 切换「钱」的视角：只选已经动过钱的帖。
- `scripts/selftest.py` 离线跑 6 个用例，改脚本后先跑它。

安装：把本目录复制到 `~/.dsh/skills/reddit-demand-research` 即可。
