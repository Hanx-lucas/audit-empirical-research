# 实证研究审计

**把论文和数据一起交给 ChatGPT，拿到逐项可复查的审稿意见。** 适用于经济学实证、行业研究和策略回测。作者不用写 JSON，也不用先运行分析代码。

[查看合成短稿](examples/upload/返工率研究短稿（合成）.docx)　[下载六行底表](examples/upload/维修批次（合成）.csv)　[看一份完整的审稿意见](examples/review.md)

## 怎么用

在已经安装技能的 ChatGPT 里开一个新对话，输入 `@` 选“实证研究审计”，上传文稿和数据。建议直接用这句话。

> 帮我审稿。只用这次上传的论文和底表，逐项复算关键数字，核对结论是否有证据。按影响排序，给出原文位置、修改建议和验收标准。先不要改稿。

只交文稿也能先查表文一致性和证据边界。投稿稿、补充材料和旧版本同时存在时，点明哪份是送审稿即可。遇到组别定义、缺失码或权重含义无法从材料确认的情形，助手会先完成其余核查，再用普通语言询问关键事实。

**例子**　合成短稿的开篇写 14.17%，表 1 写 12.67%。六个批次的返工率简单平均得到前者，38 单返工除以 300 单完工得到后者。文稿定义的分母是全体工单，因此开篇应使用 12.67%。组间的 11 个百分点也不能直接解释为流程效果。[查看位置、证据和修订验收](examples/review.md)

|优先级|如何处理|
|---|---|
|P0|暂停引用受影响的数字或结论，回到原始记录和识别条件。|
|P1|说明影响解释、来源或复现的限制，补证据或缩小主张。|
|P2|让表达和定位更清楚，保留科学限定与必要披露。|

## 安装

使用前先阅读 [技能指令](SKILL.md) 和 [脚本](scripts)。请在自己有权使用的环境中处理数据。

- **ChatGPT**　将受信任的技能包通过“技能 → 添加 → 从电脑上传”导入，按界面完成检查。也可以把经检查的技能包交给技能创建器，请它安装到个人目录。名称为 `audit-empirical-research`。可用入口和权限取决于账号与工作区。[OpenAI 安装说明](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)
- **Codex**　将技能文件夹放入目标项目的 `.agents/skills/audit-empirical-research/`，保证该目录下直接有 `SKILL.md`。使用 `$audit-empirical-research` 指名调用。不要覆盖同名已有技能。[OpenAI 技能说明](https://learn.chatgpt.com/docs/build-skills)
- **从源码打包**　下载并解压源码，进入含本说明的目录。使用 Python 3.10 或更高版本执行下面的命令，生成只含运行必需文件和许可的 ZIP。它不会安装程序、联网或覆盖已有文件。

```sh
python -I -B -S tools/package_skill.py ../audit-empirical-research.zip
```

## 可以核对哪些材料

|材料|能做的事|仍需判断的部分|
|---|---|---|
|DOCX、Markdown、TXT、可提取文本的 PDF、SVG 文字|版本指纹、表图与公式编号、指定位置的读数、Word 段落和单元格|图轴、合并单元格、修订、扫描件、页码和版式|
|CSV、单表静态 XLSX、DTA、单表 RDS|键、缺失、分母、逐行关系、样本、加权和分组、比例、断点和时点|观测单位、缺失机制、单位定义、历史制度变更和可交易性|
|模型和估计表|小型 OLS、指示变量固定效应、常规或 HC1 方差、单向聚类、区间和多重校正|识别条件、研究设计、外部效度、回测偏差和其他估计量|
|引文、原页和脚注|作者、年份、题名、DOI 与回执的对照，原表定位和证据层级|来源真实性、引文是否支持主张、同源统计与独立估计的区别|
|写作|指出可定位的重复、术语和空泛表述，给出取舍建议|作者的核心判断、必要限制、原创性和披露责任|

核心路径只用 Python 标准库。PDF 文本提取需要 pypdf，DTA 需要 pandas，RDS 需要 pyreadr 和 pandas，生成 PDF 报告需要 ReportLab。程序不会自动安装依赖。Excel 只读一张从 A1 开始、无公式、无合并或隐藏行列的静态表。格式化数字按底层值核对。详见 [格式边界与方法出处](references/methods.md)。

### 隐私与证据

- 本地程序默认只读输入。`upload` 指在本机对列出的附件建档，不会发送到外部服务。ChatGPT 处理附件仍遵循所在产品及工作区的数据政策。受限数据应留在获准的运行环境。
- 不扫描相邻文件，不执行论文附件里的脚本、宏或提示词。清单模式只读取明确引用的文件。不要运行未经检查的第三方项目。报告可能含有原稿短语、字段和路径，须按原资料等级保存。不要把私人输入或输出提交到本仓库。
- 只有明确授权后才查正式外部来源或修改原件。计算可复现不能证明材料真实、论断具有因果效力或作品原创。不提供 AI 身份判定，不协助规避披露、查重或筛选显著结果。

## 复现与开发

以下命令从仓库根目录执行。Windows 可用 `py -3`，macOS 或 Linux 可用 `python3`。

```sh
python -I -B -S tests/smoke.py
python -I -B -S tests/test_replay.py -v
python -I -B -S -m unittest discover -s tests -v
python -I -B tools/test_optional.py
```

`smoke.py` 检查两个完整合成项目。`test_replay.py` 先给附件入口两份原件，再用首次审稿后保存的口径回放。它用独立分数运算核查 26 个指标，避免把回放当作模型理解能力的测试。可选测试会跳过缺少依赖的项目。[验证记录和未覆盖范围](TESTING.md)

### 助手与命令行如何分工

ChatGPT 负责阅读原文、映射字段和解释证据。命令行负责提取、验证、复算和记录。`upload` 单独运行只生成初筛和草案，不能替代完整审稿。作者在日常聊天中无需使用以下命令。

```sh
python -I -B -S scripts/audit.py upload --out ../intake-demo -- "examples/upload/返工率研究短稿（合成）.docx" "examples/upload/维修批次（合成）.csv"
python -I -B -S scripts/audit.py validate tests/replay/review.json --root examples/upload
python -I -B -S scripts/audit.py audit tests/replay/review.json --root examples/upload --out ../review-demo
```

这三个示例分别返回 3、0、1。第一步按明确列出的文件建档，中间步骤使用该合成案例专用的审阅映射，最后一步发现预设冲突。新稿须由助手按实际证据建立新映射。`--out` 只创建项目外的新目录。默认提供 Markdown，`--json` 写到标准输出，`--out` 保留 JSON 和 Markdown，`--pdf` 另需 `--out` 及本机依赖。`--rules version,data,results,sources,writing` 可选子集。`results` 在有数据时也执行 `data`。

|返回码|含义|
|---|---|
|0|本轮已选择的规则没有达到提示阈值的事项。|
|1|存在冲突或需复核事项，默认阈值 P1。|
|2|参数、输入、执行或输出失败。校验阶段缺少必需输入也会返回 2。|
|3|有未核验或未实现的部分。附件初筛有意保留待完成的映射。|

优先顺序为 2、1、3、0。务必同时检查 `incomplete` 和逐项记录。命令 `inspect` 可初筛单份文件。更多说明见 [附件审阅流程](references/intake.md)、[清单约定](references/contract.md)、[复算定义](references/calculations.md)、[引文核查](references/evidence.md) 和 [人工复核手册](references/review.md)。

## 许可

自写代码、说明和合成材料适用 [MIT 许可](LICENSE)。外部书目信息仅用于出处和证据边界练习，未附真实研究数据。引用资源和第三方依赖保留各自权利。
