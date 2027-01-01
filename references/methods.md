# 方法来源和兼容性

以下链接供人工查阅。运行时无需访问。基础资料核对日期为 2026-12-31，XLSX 说明补于 2027-01-01。清单字段、分级、阈值和部分资源上限是本工具的实现选择。

## 设计与方法

- 技能文件结构、名称和触发方式参照 [Agent Skills 规范](https://agentskills.io/specification) 和 [OpenAI Build skills](https://learn.chatgpt.com/docs/build-skills)。[ChatGPT Skills 帮助](https://help.openai.com/en/articles/20001066-skills-in-chatgpt) 说明账号、工作区及上传扫描的差异。[Codex App Server](https://learn.chatgpt.com/docs/app-server) 的 `skills/list` 可检查项目发现。
- [AEA Data Editor 的复现核查说明](https://aeadataeditor.github.io/aea-de-guidance/reproducibility-checks) 区分材料可用性、计算核查和受限条件下的核查。[README 指南](https://aeadataeditor.github.io/aea-de-guidance/preparing-replication-package-finalize) 提示记录软件版本及计算环境。
- [Stata 对 OLS 和聚类方差的说明](https://blog.stata.com/2015/11/17/programming-an-estimation-command-in-stata-using-stata-matrix-commands-and-functions-to-compute-ols-objects/) 给出本文使用的单向聚类修正形式。[R t 分布手册](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/TDist.html) 说明 t 分布与不完全 beta 函数的关系。[R p.adjust](https://stat.ethz.ch/R-manual/R-devel/library/stats/html/p.adjust.html) 说明 Holm、Bonferroni 与 BH 的目标。实现使用自写公式，随包的独立数值对照不依赖原研究代码。
- [美国统计协会关于 p 值的说明](https://www.amstat.org/Asa/Files/pdfs/p-valuestatement.pdf) 涉及完整报告、效应量和阈值判断。[BMJ 论文的 PubMed 条目](https://pubmed.ncbi.nlm.nih.gov/7647644/) 记录了证据不足与无差异的讨论。这里仅以索引标识文献。
- [Crossref DOI 格式说明](https://www.crossref.org/blog/dois-and-matching-regular-expressions/) 提醒存在例外和尾部标点歧义。[官方元数据接口说明](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) 仅供获得许可时查询公开标识。登记信息无法替代全文和表注。

## 支持边界

|输入或输出|已实现|需要另外处理|
|---|---|---|
|CSV|UTF-8 或 UTF-8 BOM，逗号分隔，有表头，保留主键前导零，去字段首尾空白。严格检查列数和重名。|缺失码、引号、时区、小数点和日期的跨软件映射。含千分位、百分号的原始数值应在可追溯导出中先转换。|
|XLSX|按 [SpreadsheetML 的单元格定义](https://learn.microsoft.com/en-us/office/open-xml/spreadsheet/how-to-retrieve-the-values-of-cells-in-a-spreadsheet) 读取一个可见工作表，自 A1 起连续的单层表头和静态明细。支持内联或共享字符串、布尔值和原始数字，记录号加 1 对应表内行号。|不重算公式。拒绝多表、公式、隐藏行列、合并单元格、外接工作簿和非标准路径。不按样式转换日期、百分比或前导零，某些带格式的数值会单列待核。|
|DTA|可选 [pandas.read_stata](https://pandas.pydata.org/docs/reference/api/pandas.read_stata.html)，保留日期与分类的底层数值。|值标签、时间原点、扩展缺失、极长字符串和编码。不同缺失原因有意义时先分列。|
|RDS|可选 [pyreadr](https://pypi.org/project/pyreadr/) 与 pandas，仅限支持的单张普通数据框。|列表、模型对象、嵌套列、行名及日期因子等属性。参照 [R 说明](https://stat.ethz.ch/R-manual/R-devel/library/base/html/readRDS.html)，仅处理受信任文件。|
|TXT、MD|UTF-8 逐行。可用换页符标记物理页。|复杂 Markdown、LaTeX、表格渲染、图片和自定义宏。|
|DOCX|直接读标准 OOXML 正文段、顶层表格、脚注和尾注。|修订接受状态、页眉、文本框、公式、浮动图层和页码需核对成稿。|
|PDF|可选 [pypdf 文本抽取](https://pypdf.readthedocs.io/en/stable/user/extract-text.html)，物理页与提取行定位。|加密件、扫描件、残缺字库、分栏顺序和图形需人工处理。没有 OCR。|
|SVG|提取 text 结点的字面标签，不加载外链。|条形长度、路径化文字、图轴、隐藏层和像素图。|
|报告|标准库 JSON、Markdown。ReportLab 可生成中文 PDF 阅读版。|PDF 使用标准 STSong-Light CID 字体，部分阅读器可能需要中文字体支持。完整字段以 JSON 为准。|

建议从可信软件导出。Stata 使用 `export delimited using "analysis.csv", nolabel` 并记录变量标签与格式。R 用 `write.csv(df, "analysis.csv", row.names=FALSE, na="NA", fileEncoding="UTF-8")`。Python 用 `df.to_csv("analysis.csv", index=False, na_rep="NA", encoding="utf-8")`。这些是作者在独立导出目录使用的示例，不应自动对原项目执行。把 `"NA"` 加入 `missing` 前确认该值确实表示缺失。保留原始指纹、转换代码、键、单位、精度、时区和差异记录。

只在适合的受控环境中解析可信导出，程序不提供恶意文件隔离。每个常规文件上限 64 MiB，清单 2 MiB，回执 1 MiB，表格约 300 万单元格。DOCX 和 XLSX 解压后不超过 64 MiB 和 3000 个部件，单件 XML 不超过 16 MiB。PDF 最多 500 页。压缩文件解码仍可能消耗较多内存。大型面板在原软件按预先声明的规则计算，核对独立摘要和成员签名。不要只挑能通过的小样本。

## 示例归属

两个例子的业务数字、档案、题注和研究对象均为合成。测试故意把部分结果、版本和书目字段写错。归档模拟页不对应现实机构。示例中的两个公开条目仅使用书目元数据，未复制文章内容或数据集。

- World Bank, IFC, MIGA (2016), [World Bank Group Climate Change Action Plan 2016-2020](https://openknowledge.worldbank.org/entities/publication/a8961e4e-ec3f-553d-b784-0de1db5c1c63)。机构库标识 `10.1596/K8860`，来源注明 [CC BY 3.0 IGO](https://creativecommons.org/licenses/by/3.0/igo/)。练习 B 用 `INVALID/FORMAT` 替换 DOI，故意制造转录错误。该书目不支持模拟业务数据。
- American Statistical Association (2016), [American Statistical Association Releases Statement on Statistical Significance and P-Values](https://www.amstat.org/Asa/Files/pdfs/p-valuestatement.pdf)。练习 B 刻意不提供本地回执，测试真实文献在本轮证据不足时能否正确标为待核。该状态只适用于模拟项目。

原创代码和模拟材料见 [MIT 许可](../LICENSE)。第三方库不随包分发，各自许可和外部文献权利不因本包而变更。
