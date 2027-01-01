# 清单约定 · schema 1

按任务查阅下列小节。先看最小清单，再按需要增加文档、数据、复算、证据和输出字段。用户上传附件后由助手运行 `upload` 生成结构并按原始证据补足，无需作者编写 JSON。详见 [附件审阅流程](intake.md)。

## 最小清单

假设受审目录里只有 `study.md` 和 `figure.svg`。在单独工作目录建立 `plan.json`，声明正文和图上的读数。这里的 12.4 是示范用的事先冻结值，实际工作必须注明依据。字面值相符只能核对转录。

```json
{
  "schema": 1,
  "title": "演示项目",
  "documents": [
    {"id": "paper", "path": "study.md", "role": "main"},
    {"id": "fig", "path": "figure.svg", "role": "figure"}
  ],
  "bindings": [
    {"id": "body", "doc": "paper", "anchor": "平均时长为", "value": 12.4, "digits": 1, "suffix": "分钟"},
    {"id": "bar", "doc": "fig", "anchor": "平均时长", "value": 12.4, "digits": 1, "suffix": "分钟"}
  ]
}
```

从技能根目录运行 `python -I -B scripts/audit.py audit "work/plan.json" --root "study" --rules version,results,writing`。可用 `--out "work/review-01"` 保留记录。输入目录和清单目录可以分开。若传入目录且未指定清单文件，默认找该目录的 `project.json`。

清单是 UTF-8 JSON。禁用注释、重复键、未知字段、非有限数和表达式。数组索引在清单错误中从 0 起算。顶层只需 `schema: 1`、`title` 以及一个非空的 `documents`、`datasets` 或 `artifacts` 数组。其余顶层字段均为对象数组。每项必须有本数组内唯一的 `id`，以英文字母开头，最多 63 字符，可用字母、数字、连字符和下划线。所有输入路径必须在指定根目录中，使用相对路径和正斜线。拒绝网址、上级路径、符号链接和 Windows 设备名称。

## 文档和文件

|数组|字段|
|---|---|
|`documents`|必填 `id,path,role`。角色为 `main`、`edition`、`figure`、`source` 或 `appendix`。可加 `sha256`、`version`（应出现的版本短语）、`compare`（基准文档 id）、`captions`（按顺序的规范编号数组，如 `["表1","式1","图1"]`）。|
|`artifacts`|必填 `id,path`，可加 `sha256,label`。只登记文件指纹、大小及修改时间。适用于脚本、日志及图片。|
|`bindings`|必填 `id,doc`、一个位置和一个来源。位置选 `anchor` 或 Word 的 `cell`。来源三选一，使用 `metric`、`model` 加 `column`、或数值 `value`。可指定 `page,digits,suffix`，对于指标可加 `as` 指明文意所指的统计口径。|

`anchor` 是唯一出现的连续原文，数值紧随其后，可隔空格、等号或冒号。绑定用的锚点不含待检数字。不能跨行、跨 Word 单元格或使用正则。多个相同锚点会生成待核项。可加物理页码 `page` 缩小范围。页码从 1 开始，分页文本用换页字符 U+000C 分隔。Word 段落没有稳定物理页码，需用 PDF 核页。核对独立数值单元格时，用 `"cell":"T6R2C3"` 替代 `anchor`，不要同时给 `page`。该格需以数字开头。稿本比对会忽略大小写、空白、Markdown 标题标记与简单竖线表格分隔符，可能掩盖空格或列边界差异，必须另验关键单元格。

数值示例 `-1.23`、`1,250.3`、`2.1e-5`。数字读法以小数点为准，`suffix` 为原样后缀，不会自动把 0.12 转成 12%。`digits` 是公布的小数位，默认 6，可为 0 至 12。`as` 允许计算操作名、`weighted_mean` 或 `weighted_sum`。只有先核对真实表头和文意，口径标签才有意义。

## 数据与样本

- `datasets` 必填 `id,path`。可指定 `key`（有序字段数组）、`rows`、`missing`（额外缺失码字符串数组）、`columns`（字段到规则对象的映射）、`checks`（逐行比较）、`receipt`（来源回执路径）和 `sha256`。空字符串恒为缺失，其他编码须显式声明。没有主键或来源回执时，数据审计会注明缺口。
- 列规则可声明 `required`、`numeric`（布尔值），`unit`（字符串），`min,max`（含端点），`levels`（字符串数组）。示例 `"score":{"unit":"points","min":0,"max":100}`。单位标签来自清单，不能证明原表单位。未声明的离群值不会被自动裁剪。
- 每张数据表的 `checks` 取对象数组。声明确有业务依据的行内关系。数值可用 `le`（不大于）和 `lt`（小于），例如 `{"id":"subset","left":"timely","op":"le","right":"deliveries"}`。核对逐行加总用 `{"id":"net","left":"total","op":"sum","parts":["route","packing"],"digits":2}`。不预设所有百分比都小于 100%。单位由清单给出，缺值或无法比较会单列待核，并继续检查其余行。
- 策略、行研或预测可声明 `{"id":"lag","left":"released","op":"before","right":"decision"}`，要求信息可得日早于决策日。`by` 允许同时。两端均须为 YYYY-MM-DD 或均为含明确时区的时刻，如 `2025-01-08T09:30:00+08:00` 和 `2025-01-08T01:31:00Z`。时刻只接受 T 分隔、分钟至微秒精度，不推测遗漏时区。日期检查不能判定日内是否可交易。另查实际披露、修订、信号延迟及成交记录。
- `samples` 必填 `id,dataset`，可加 `where`、`complete`、`n` 和 `fingerprint`。`where` 采取逐列精确字符串相等并以 AND 连接，例如 `{"year":"2025","treated":"1"}`。`complete` 是要求非缺失的字段列表。可在外部脚本按冻结的复杂条件生成纳入标记列，然后用 `where` 筛选，并把外部脚本和日志列入 `artifacts`。签名算法见 [复算定义](calculations.md)。
- `bounds` 必填 `id,sample,field,low,high`，低高值为数值。引用筛选评分缺失之前的目标样本。上下界仅适用于已知支持集的等权算术均值。
- `breaks` 必填 `id,dataset,field,at,doc,anchor,handling`。`field` 是整数年份列，`at` 是变更年，`handling` 取 `split`、`bridge`、`sensitivity`、`unaddressed`。检查样本是否跨界和说明行是否出现该年。人工核实是否确有断点及处理是否正确。
- 数据回执为独立 JSON 对象。`producer,origin,retrieved,version,unit,license,sha256` 均为非空字符串。首次取得的日期用 `YYYY-MM-DD`，哈希为输入表的 SHA-256。人工再补原始来源、访问条件、取得日期、转换步骤、原表指纹和发布版本。来源未知不应把当前文件自行包装成原始回执。

## 计算和引文

- `metrics`、`identities`、`models`、`families` 的逐项字段和结果 CSV 列定义见 [复算定义](calculations.md)。模型绑定列可选 `n,coef,se,df,p,low,high,groups,adj`。未声明检验族时没有 `adj`。
- `citations` 和 `claims` 的逐项字段、原件指纹、语义映射和核验策略见 [引文与表达](evidence.md)。
- 选择 `results` 且存在数据表时会一并运行 `data`。`sources` 单独运行不自动触发回归，涉及模型或缺失界的论断应配合 `results` 或 `data`。默认全选，选中但没有输入对象的组记为待核。若某类确实不适用，显式选用子集并在结论中解释。

## 位置与输出

`L` 表示原文行号或 PDF 提取行号，`p` 表示物理页。`段` 为 Word 正文段，`T2R3C4` 为第 2 个表的第 3 行第 4 个原始单元格。CSV 记录从表头之后的第 1 条开始，字段中有换行时与物理行号不同。所有位置均针对这次冻结的文件。

机器可读报告的 `entries` 每项含 `id,area,code,state,priority,location,title,evidence,impact,recommendation,acceptance,facts,command_argv`。`state` 为 `pass,fail,review,unverified,not_implemented,error` 之一。通过项无优先级。`id` 在单次报告内唯一，跨版本请以规则代码、对象和位置核对。`metrics,estimates,bindings,captions,files,readers,counts,priorities,limits` 分别保留计算、映射、范围和限制。`command_argv` 是带 PROJECT 和可选 MANIFEST 的参数模板，勿把来自研究目录的文字拼进可执行命令。参数解析失败可能只有标准错误，严重输入错误的 JSON 可仅含 `exit_code,error`。
