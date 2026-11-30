# 四步规程

开始前先绑定 `$py` / `$SKILL`,并选一个工作目录 `$W`(采集产物落在这里,通常是当前会话工作区下的 `reddit-demand/`)。

```powershell
$W = Join-Path (Get-Location) 'reddit-demand'
New-Item -ItemType Directory -Force -Path $W | Out-Null
```

# 1. 采集

```powershell
& $py "$SKILL\scripts\harvest.py" --subs <社区1,社区2,...> `
  --after <YYYY-MM-DD> --before <YYYY-MM-DD> --max-pages 400 `
  --comment-posts 15 --comment-limit 100 --min-comments 3 --pause 1.2 --out "$W\harvest"

& $py "$SKILL\scripts\shortlist.py" --harvest "$W\harvest" --out "$W\candidates.csv" `
  --after <YYYY-MM-DD> --before <YYYY-MM-DD> --per-sub 40
```

社区名不带 `r/`。`--pause` 是请求间隔,归档接口在并发高时返回 422,脚本会退避重试三次;把 `--pause` 调到 2.0 可显著降低踩限流。

`--max-pages` 按窗口长度给:6 个月对日更社区约需 185 页(每页 100 条),400 页足够;窗口只有一两个月时 20-30 页就够。

## 读产出

- `posts.csv`:每帖一行。`removed` / `stickied` / `crosspost` 是过滤标记,`selftext` 截断 4000 字。
- `comments.csv`:每条评论一行,`comment_url` 是评论级 permalink,`quote_en` 已经是单行化后的原话。
- `stats.json`:每社区条数、实际窗口起止、分月直方、中位评论/中位分、`pages_capped`。

`pages_capped=true` 表示该社区窗口内没翻完。此时:

- 只能报「≥N 条」,不能报「共 N 条」;
- 「最早出现时间」「近 3 个月占比」不可信,必须写进采集日志;
- 不要用它的总量和其他未截断社区直接比。

# 1.5 付费视角(可选,但优先)

默认的选片按"抱怨密度"排序,证明的是痛。要证明**有人付钱**,在同一步加两个参数:

```powershell
& $py "$SKILL\scripts\shortlist.py" --harvest "$W\harvest" --out "$W\paid.csv" `
  --after <YYYY-MM-DD> --before <YYYY-MM-DD> --per-sub 20 `
  --paid-only --paid-tier strong
```

- 判定:quote 里同时出现**金额**($/£/€ 加数字)和**付款动词**(i pay / i paid / subscribe / cancel / switched from / worth paying / out of pocket)
- quote 被替换成**携带证据的那一句** —— 优先高赞评论,没有就用帖子正文里含金额的原句(仍是逐字子串,`verify.py` 会校验)
- stdout 会打 `paid_only: {tier, strong, medium, no_evidence}` 三个数,用它们判断这个语料"有多少钱"

**为什么值得切**:三次实战里,痛点都能找到,付钱证据找不到。付费视角把"痛"换成"交易",是同一批数据里唯一能碰到钱的信号。

**局限**:付款动词是词面匹配,`cancel` 会误伤"取消订单",`pay` 会误伤"pay attention"。strong 模式下也可能出现非付款语义,必须人工扫一遍 quote。

# 2. 打标

把 `candidates.csv` 另存为 `tagged.csv`,八列不变,**只填 `signals` 和 `pain`**。

| 列 | 要求 |
|---|---|
| `signals` | `S1` / `S1+S2` / `S1+S2+S3` 这类组合,`+` 连接,不重复;不确定写 `UNVERIFIED` |
| `pain` | 一句话;同一痛点必须用同一写法,聚合靠它分类;不确定写 `UNVERIFIED` |
| 其余六列 | **不得改动** |

信号定义:

- **S1 抱怨**:I hate / frustrated / struggle / tired of / wish 等负面表达,且指向具体经营问题
- **S2 找工具**:Is there a tool / recommend / what do you use / any software / suggestions for
- **S3 比替代**:alternative / vs / too expensive / switching from / canceling / cheaper than
- **S4 付费意愿**:I would pay / take my money / I wish there was / worth paying for / I'd happily pay

「≥3 次或 ≥3 人」只在聚合阶段判定同痛点成立,不是单条帖子的打标门槛。

## 语义排除

`shortlist.py` 只做关键词级过滤。以下由你判断并**删行**(删行不改列):招聘、店铺转让、广告、自我推广、纯信息贴、与经营无关的帖子。

删行时记下条数,写进采集日志。

# 3. 验证

```powershell
& $py "$SKILL\scripts\verify.py" --tagged "$W\tagged.csv" --harvest "$W\harvest" `
  --after <YYYY-MM-DD> --before <YYYY-MM-DD> --per-sub 40
```

退出码非 0 就按 FAIL 行号改,直到全绿。13 项检查:

`schema`(列头)、`url`(必须存在于 posts.csv)、`community`、`date`、`window`、`score`、`comments`、`quote`(逐字子串)、`signals`(格式与去重)、`pain`(非空)、`duplicate`、`cap`(每社区 ≤40)、`quote_url`(评论 permalink 存在)。

**没跑过 verify 或没全绿的结果不得交付。**

# 4. 聚合

只基于 `tagged.csv`,不再新增数据。

- **A. 聚类**:按 `pain` 合并同义写法,给出提及次数、涉及社区数、最早/最近出现时间
- **B. 标信号组合**:S1 / S1+S2 / S1+S2+S3 / 含 S4
- **C. 排序**:信号组合强度 × 提及次数 × 近 3 个月占比,输出 Top 10
- **D. 每个机会**:一句话需求、现有替代品、缺口在哪、适合产品形态、定价线索(引用原话 + 链接)

"现有替代品"只能来自 CSV 里被提到的产品/做法,不要凭常识补充品牌名。

# 5. 形态闸门

按 [decision-gate.md](decision-gate.md) 逐条判。每个候选一行:

```
形态 | 候选 | 痛点强度(条数/社区) | 搜索证据等级 | 四条件过几条 | 结论 | 需要补的证据
```

结论只能是 `可做` / `待验证(缺哪个数)` / `不做(哪条失败)`。

三条不许:

- 不许把"有人在 Reddit 抱怨"当作"有人会去搜"。
- 不许在没有 A 级证据时写出搜索量数字,只写等级。
- 不许因为痛感强就跳过验量。

# 6. 交付

- CSV(`tagged.csv`)+ 聚合报告
- 链接只能来自 `tagged.csv` 的 `url`;要引用评论链接时从 `candidates_evidence.csv` 的 `quote_url` 取
- 每条结论标注 `tagged.csv` 行号
- 末尾「采集日志」:各社区条数、实际窗口起止、分月分布、`pages_capped` 标记、语义删行条数、抽查结论
- 人工抽查 5 条:打开链接核对 quote 与分数,把抽查结果写进日志

四类状态要分开写,不要混:

| 状态 | 谁来定 |
|---|---|
| 自动验证通过 | `verify.py` 退出码 |
| AI 评估通过 | 打标与聚合的自评 |
| 人工确认通过 | 抽查 5 条 |
| 尚未验证 | 因样本或口径问题无法判断的部分 |
