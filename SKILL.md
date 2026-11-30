---
name: reddit-demand-research
version: "1.0.0"
description: "把 Reddit 归档数据变成可核查的需求证据库:按社区全量翻页采集 6 个月帖子与高赞评论,过滤选片,逐条打 S1 抱怨 / S2 找工具 / S3 比替代 / S4 付费意愿 标签,再经 13 项硬检查验证后聚合成 Top 10 机会。Use when the user asks for Reddit demand research, 需求挖掘, 痛点验证, 用户抱怨聚类, 独立餐厅 / 餐饮 SaaS / 本地生意 的产品机会分析, or wants community research where every quote and score is verifiable against a saved CSV. Handles a per-community sweep or a single-painpoint deep check."
---

# Reddit demand research

把社区抱怨变成带出处、可复核的机会清单。四步:**采集 → 打标 → 验证 → 聚合**。
采集、选片、验证由脚本负责;模型只做两件需要判断的事:打标和聚合。

不是通用搜索。数据源是 Reddit 归档接口(arctic-shift),所有数字落盘成 CSV,不来自记忆。这一点是它和"让模型上网搜一圈"的根本区别:**每个链接、分数、原话都能回到 CSV 的某一行。**

## 这个技能证明什么,不证明什么

它证明:**这个痛是真实存在的,有多普遍,原话怎么说的。**
它**不**证明:有人会去 Google 搜它、有人肯付钱、有人做得出来。

所以输出默认是**候选池**,不是机会清单。要变成机会清单,必须过 [references/decision-gate.md](references/decision-gate.md) 的形态闸门——痛点是存量,搜索是入口,两者不等价。

## 先绑定环境

在技能目录下执行(PowerShell):

```powershell
$SKILL = (Resolve-Path .).Path
$py = (Get-Command python3 -ErrorAction SilentlyContinue).Source
if (-not $py) {
  $py = "$env:USERPROFILE\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe"
}
$env:PYTHONIOENCODING = 'utf-8'; $OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new()
```

macOS / Linux:

```bash
export SKILL="$(pwd)"
export PYTHONIOENCODING=utf-8
py=python3
```

只依赖 Python 3.10+ 标准库,不需要 pip 安装任何东西。`$py` 失效时用 `load_workspace_dependencies` 取 `python` 字段(要与 DSH 内置 3.12+ 一致)。系统 PATH 上没有 `python`/`python3` 时不要猜,用上面的兜底路径。

## 脚本

| 脚本 | 输入 → 输出 | 职责 |
|---|---|---|
| `scripts/harvest.py` | 纯参数 → `posts.csv` / `comments.csv` / `stats.json` | 归档翻页取帖,评论树取高赞评论(带评论 permalink) |
| `scripts/shortlist.py` | `harvest/` → `candidates.csv` + `candidates_evidence.csv` | 排除、相关性过滤、crosspost 去重、排序、每社区 40 条;并把 `quote_en` 绑定成该帖最高分评论的原话。加 `--paid-only` 切到"钱"的视角(见下) |
| `scripts/verify.py` | `tagged.csv` + `harvest/` → 退出码 | 13 项硬检查,非 0 即不交付 |
| `scripts/audit_competitors.py` | 网址列表 → 竞品能力表 | 抓竞品页面,输出平台覆盖/字段数/是否算广告与退货;主张"有缺口"之前必须先跑 |
| `scripts/selftest.py` | 无 | 用 `tests/` 夹具跑 1 正 3 反,确认工具没坏 |

不要手改脚本的产出,也不要绕过 `verify.py` 直接交付。

## 流程

细节在 [references/workflow.md](references/workflow.md),**开始前完整读一遍**。摘要:

1. **采集** — 时间窗按用户要求给 `--after/--before`。`--max-pages` 要足够大,6 个月窗口对日更社区约需 185 页。
2. **选片** — `shortlist.py` 出 `candidates.csv`,八列,`signals`/`pain` 留空。
3. **打标** — 把 `candidates.csv` 另存为 `tagged.csv`,只填 `signals`(S1..S4 组合)和 `pain`(一句话,同一痛点同一写法)。语义排除(招聘、纯信息贴)在这一步删行。
4. **验证** — `verify.py` 全绿才算完成。
5. **聚合** — 按 pain 聚类、标信号组合、算 Top 10,每个机会给需求/替代品/缺口/形态/定价线索。
6. **形态闸门** — 先判形态(工具站 / SaaS / 服务 / 不做),**再用 `audit_competitors.py` 跑竞品能力表**,最后过四条硬条件。结论只能写 `可做` / `待验证(缺哪个数)` / `不做(哪条失败)`。**跳过这一步 = 把候选池当机会清单,是最常见的误用。**

## 两种视角:痛,和钱

默认模式选的是**抱怨最集中的帖**。它证明"有人痛",不证明"有人付"。
`--paid-only` 换成**钱已经动过的帖**:quote 里必须出现金额或"我付/我订阅/我换了/我退了"。

```powershell
& $py "$SKILL\scripts\shortlist.py" --harvest "$W\harvest" --out "$W\paid.csv" `
  --after 2026-08-01 --before 2026-11-26 --per-sub 20 --paid-only --paid-tier strong
```

- `--paid-tier any`(默认):金额 **或** 付款动词,任一即可
- `--paid-tier strong`:quote 必须**同时**有金额和付款动词 —— 少但硬

quote 会被换成**携带付款证据的那一句**(优先高赞评论,其次帖子里含金额的原句),所以列进去的每一行都自带钱。

实测(r/电商 10 社区,37,921 帖):strong 命中 **45 条** / 跳过 medium 2,811 条 / 无证据 12,344 条。三项计数会打在 stdout 的 `paid_only` 里。

**已知弱点**:`cancel` 这个词会把"取消订单"误判成"退订",strong 模式下也偶发。看到 quote 里是"取消订单"就人工删掉。

## 硬规则

- 链接只能来自 CSV 的 `url`,评论链接只能来自 `candidates_evidence.csv` 的 `quote_url`。不拼、不猜、不改写。
- `quote_en` 是原话,逐字照抄。改写一个词 `verify.py` 就会抓出来。
- 任一项无法确认写 `UNVERIFIED`;某社区 0 条写 `NOT_FOUND`。**不补凑。**
- 归档分是抓取时点快照,最近约 3 天的帖子会读成 0-1 残值。排序以 comments 为主、score 为辅。
- `stats.json` 里 `pages_capped=true` 的社区,其「最早出现时间」不可信,必须写进采集日志。

## 自检

```powershell
& $py "$SKILL\scripts\selftest.py"
```

6 个用例:4 个跑 `verify.py`(1 个干净样本必须 PASS、3 个损坏样本必须按指定项 FAIL),1 个用 `tests/audit/` 里存的 4 份竞品 HTML 离线重放 `audit_competitors.py`,1 个检查 `feedback.md` 里 8 条历史教训是否还在。全程不需要联网。期望 6 行全 OK 且退出码 0。改过脚本或规则后先跑它。

**每季度重抓一次快照**,否则第 5 个用例测的只是"代码没坏",不是"基线还符合现实":

```powershell
& $py "$SKILL\scripts\refresh_fixtures.py"           # 干跑,列出哪些竞品变了
& $py "$SKILL\scripts\refresh_fixtures.py" --write   # 确认后写入,再跑 selftest
```

默认干跑。任何一份抓取失败会整体中止且不动 `expected.json`——避免一次网络抖动把基线删掉。

基线超过 120 天未刷新时,`selftest.py` 会多打一行 `WARN` 但**不 FAIL**(过期基线仍然证明代码没坏,只是不再证明现实)。阈值可覆盖:`$env:SELFTEST_MAX_AGE_DAYS = '90'`。

## 参考

| 文件 | 内容 |
|---|---|
| [references/workflow.md](references/workflow.md) | 四步完整规程、CSV 列定义、聚合口径、交付格式 |
| [references/decision-gate.md](references/decision-gate.md) | 形态闸门:痛点 → 生意之间必须过的四条硬条件 |
| [references/troubleshooting.md](references/troubleshooting.md) | 0 条、窗口截断、`removed` 偏高、422 限流、Windows 编码 |
| [feedback.md](feedback.md) | 反馈分类(检查 / 选片规则 / 提示词 / 单次)与回归夹具 |

## 出处

数据源与 Reddit 侧的取数思路衍生自 [last30days](https://github.com/mvanhorn/last30days-skill)(MIT)。本技能不依赖它的引擎,只用了它内部同样使用的 arctic-shift 归档接口,并补上了它没做的历史翻页。
