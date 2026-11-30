# 故障排查

## 采集返回 0 条

1. 社区名拼错(不带 `r/`,大小写按子版实际)。
2. 窗口时间写反了:`--after` 必须早于 `--before`。
3. 子版在归档里就是安静的(小社区常见)。换 `--after` 往前挪 30 天再试。
4. 仍然 0 条 → 写 `NOT_FOUND`,不补凑。

## 422 / 请求失败

归档接口在并发高时返回 422 "slow down"。脚本会退避重试三次后放弃该页。

- 把 `--pause` 提到 2.0;
- 社区多时按社区分批跑(脚本无断点续传,分批即按 `--subs` 拆分重跑);
- 已抓到的页不会丢,重跑会从头翻,所以分批比中断更好。

## `pages_capped=true`

窗口内没翻完。三种处理:

- 加大 `--max-pages` 重跑该社区;
- 接受截断,但只能报「≥N」,并在采集日志注明;
- 若截断落在最近时段(倒序翻页先取最新),「最早出现时间」「近 3 个月占比」两项不可用。

## `removed` 比例偏高

测试样本 300 帖里 160 帖 `removed=true`。这不一定是采集错误:严格治理的子版(如 r/restaurantowners)大量帖子会被版主/自动规则删除。

`shortlist.py` 会直接丢弃这些行。需判断时跑:

```powershell
& $py -c "import csv,collections; rows=list(csv.DictReader(open(r'<W>\harvest\posts.csv',encoding='utf-8-sig'))); print(collections.Counter(r['community'] for r in rows if r['removed']=='True'))"
```

如果某社区几乎全被删,说明归档口径把"已删除"标得太宽,此时应改用「仅排除 `removed_by_category=moderator`」的自定义口径,改 `shortlist.py` 顶部逻辑,并在 `feedback.md` 记一条 B 类。

## `verify.py` 常见 FAIL

| FAIL 项 | 原因 | 处理 |
|---|---|---|
| `quote` | quote 被改写、翻译、加了省略号 | 从 `candidates.csv` 原值恢复,不要手动敲 |
| `score` / `comments` | 手改了数字,或从别处抄了实时分 | 用 posts.csv 原值;归档分是快照 |
| `url` | 链接被拼接或去掉尾斜杠 | 只能整串复制 posts.csv 的 `url` |
| `signals` | 写成 `S1,S2` 或重复 `S1+S1` | 用 `+` 连接且不重复 |
| `cap` | 某社区超 40 条 | 删到 40,或调 `--per-sub` 并同步 verify 参数 |
| `schema` | 列被改名或加列 | 八列固定,派生信息放附录不放 CSV |

## Windows 编码

中文标题、emoji、弯引号会让默认 GBK 控制台报 `UnicodeEncodeError`。每个 shell 先设:

```powershell
$env:PYTHONIOENCODING = 'utf-8'
$OutputEncoding = [Console]::OutputEncoding = [Text.UTF8Encoding]::new()
```

CSV 写盘用 `utf-8-sig`(脚本已处理),Excel 直接打开不乱码。

## 不要做的事

- 不要用 `| Select-Object -First N` 截断脚本输出,断管道会变 exit 1,且看不到真正的失败行。
- 不要用 `--subreddits` 那类检索入口替代本技能的归档翻页:那是按主题取样,6 个月窗口只会回十几条。
- 不要为了让 verify 通过去改 `posts.csv` / `comments.csv`,它们是证据基线。
