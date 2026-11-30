# 反馈记录

每条反馈先归类,再决定改哪里。**优先改检查和工具,其次改样例,最后才改提示词。**
同一要求写进 `SKILL.md` 超过两次,就该降级成 `verify.py` 的一条 check。

| 类型 | 落到哪 | 例子 |
|---|---|---|
| A 可机器判定 | `scripts/verify.py` 加一条 check | 链接不在 posts.csv、quote 被改写、行数超限 |
| B 确定性规则 | `scripts/shortlist.py` 加一条过滤/排序规则 | 新噪声类型:行业研报、外卖平台公告 |
| C 语义判断 | `SKILL.md` / `references/workflow.md` 加一句,或补一条好样例 | 什么算"具体经营问题"、pain 怎么命名 |
| D 单次要求 | 只写进本次任务说明,不进技能 | "这次只看酒吧" |

## 已处理

| 日期 | 问题 | 类型 | 处置 | 回归 |
|---|---|---|---|---|
| 2026-11-28 | 活跃度用采集条数排序 = 循环论证 | B | 改用 `stats.json` 实测发帖量/中位评论,并加 `pages_capped` 披露 | 依赖数据,无自动回归 |
| 2026-11-28 | 归档分冻结在入库时刻,近 3 天读成 0-1 残值 | C | 写进 SKILL.md 硬规则;排序以 comments 为主 | 无自动回归 |
| 2026-11-28 | 排除规则、选片、去重靠模型读 CSV | B | 落进 `shortlist.py`;提示词从 71 行降到 62 行,真正减掉的是判断面(从"读 8000 行 CSV 套 6 条规则产出 8 列"变成"只填 2 列") | `tests/candidates.csv` |
| 2026-11-28 | "违反即作废"无法执行 | A | `verify.py` 13 项检查 + 三个反例 | `tests/bad_*.csv` 必须全部 exit 1 |
| 2026-11-28 | **假设的缺口已被竞品覆盖**:只看官方工具就断言"官方只做一半",实际独立站和 API 早已补齐 | A | 新增 `scripts/audit_competitors.py`;`decision-gate.md` 增加"第二步:竞品能力表",主张有缺口前必须先跑;写入电商费率案例 | `tests/audit/` 4 份 HTML fixture + `expected.json`,`selftest.py` 第 5 个用例 |
| 2026-11-28 | 快照会过期:selftest 测的是冻结基线,半年后仍 PASS 但不代表现实 | A | 新增 `scripts/refresh_fixtures.py`(默认干跑、`--write` 才落盘、抓取失败整体中止);`tests/audit/sources.json` 存 URL 清单 | 干跑 + `--write` + 故障注入(改坏一个 URL 后 expected.json 哈希不变)均验证 |
| 2026-11-28 | 基线过期不报警:一年没刷新也照样 PASS,没人知道它已经不代表现实 | A | `selftest.py` 增加 `stale_warning()`:超过 120 天打 `WARN` 但不 FAIL,阈值由 `SELFTEST_MAX_AGE_DAYS` 覆盖 | 200 天注入 → 出 WARN 且仍 PASS;阈值 300 → 不再报警 |
| 2026-11-28 | 把年度词当机会(电商费率词的 2021–2023 全为 0 量、CPC $0) | C | `decision-gate.md` 反模式新增一条:年度词必须先查,不能套用 | 无 |
| 2026-11-29 | 三次调研都停在"痛点真实但没人付钱":管道只采抱怨,采不到交易 | B | `shortlist.py` 新增 `--paid-only` / `--paid-tier {any,strong}`:quote 必须带金额或付款动词,并把 quote 换成携带证据的那句 | 电商语料实测:strong 45 条 / medium 2,811 / 无证据 12,344;45 条草稿跑 `verify.py --allow-empty-tags` PASS(证明抽句仍是逐字子串) |
| 2026-11-29 | `cancel` 会误判"取消订单"为退订 | C | 写进 SKILL.md 已知弱点,要求人工扫 quote | 无自动回归(需语义判断) |
| 2026-11-28 | 把 Keyword Planner 的所有词相加当总量 | A | `decision-gate.md` 反模式新增一条;报告只写单桶量级,不写合计 | 无(属写作纪律) |

## 待处理

| 问题 | 类型 | 备注 |
|---|---|---|
| `removed` 比例偏高(300 帖里 160 帖) | B/C | 先确认是社区治理还是归档标记口径,再决定是否改为仅排除 moderator 删除 |
| 评论只在每社区 top 15 帖上采,覆盖窄 | B | 需要更多高赞评论时提高 `--comment-posts`,或按 comments 数分层抽样 |
| `FINANCE` / `NOT_DEMAND` 两个正则是我拍的关键词表 | B | 真实产出后大概率要调,改 `shortlist.py` 顶部 |
| 打标一致性没有自动检查 | C | 同一 `pain` 的不同写法目前靠人;可考虑加一条"pain 词表收敛"检查 |

## 回归夹具

```powershell
& $py "$SKILL\scripts\selftest.py"
# 期望: 4 项全部符合预期(1 个 PASS + 3 个 FAIL),退出码 0
```

单项手跑:

```powershell
& $py "$SKILL\scripts\verify.py" --tagged "$SKILL\tests\tagged.csv" --harvest "$SKILL\tests\harvest" `
  --after 2026-10-01 --before 2026-11-26 --per-sub 3
# 期望 PASS rows=5 failures=0  exit=0

foreach ($n in 'bad_score','bad_quote','bad_signals') {
  & $py "$SKILL\scripts\verify.py" --tagged "$SKILL\tests\$n.csv" --harvest "$SKILL\tests\harvest" `
    --after 2026-10-01 --before 2026-11-26 --per-sub 3
  # 期望 exit=1,失败项分别是 [score] [quote] [signals]
}
```
