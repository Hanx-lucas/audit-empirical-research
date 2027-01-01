# 复算定义

## 指标、分母与单位

`metrics` 每项需 `id,op,unit`。可给 `expected`（独立于本程序取得的公布值）及 `digits`。未给预期值时，通过只表示算得有限结果。字段写原始列名。下表的 `x` 代表 `field`，`w` 代表 `weight`，未给权重取 1。

|`op`|另需字段|实际算法|
|---|---|---|
|`count`|`sample`|记录数，单位 `count`|
|`sum`|`sample,field`，可加 `weight`|Σwx，权重不作归一化|
|`mean`|`sample,field`，可加 `weight`|Σwx / Σw|
|`ratio`|`sample,field,denom`，可加 `weight,scale`|Σwx / Σw·denom 后乘 `scale`，两个求和在相同样本中独立完成。`percent` 需倍数 100，`fraction` 需倍数 1。|
|`mean_ratio`|`sample,field,denom`，可加 `weight,scale`|先逐行算 x / denom，再以 Σw 作分母求加权平均并乘 `scale`。逐行分母为零则报告无法定义。百分比和比例的倍数与 `ratio` 相同。|
|`group_mean`|`sample,field,group`，可加 `weight`|组内按权重求均值，再对出现的各组等权。若要按组权重总和汇总，直接用全体 `mean`。|
|`contribution`|`sample,field,weight,where`|筛选组的 Σwx / 全样本 Σw。分母包含未选中组。|
|`add`|`args` 引用两个或更多在前指标|同单位求和|
|`difference,quotient`|`args` 中两个指标|第一项减或除以第二项。差值需保持同单位。|
|`pct_change`|`args` 依次为新值、旧值|100 × (新值 − 旧值) / 旧值，输出 `percent`。旧值为负时人工核查解释。|
|`pp`|`args` 依次为新旧比例，取值在 0 至 1|100 × (新比例 − 旧比例)，输入 `fraction`，输出 `pp`。从 0.2 到 0.3 等于 10 个百分点，相对增长 50%。|
|`log_change`|`args` 两个同单位正数|自然对数之差，单位 `log`。零或负值不擅自加一。|
|`exp_pct`|`args` 一个 `log` 指标|100 × expm1(x)，输出 `percent`。变换系数的经济含义依赖模型。|

示例。把以下对象放入 `metrics`，并先声明样本 `panel`。单位名称仅作明确标签。

```json
[
  {"id":"base","sample":"panel","op":"mean","field":"price0","unit":"yuan"},
  {"id":"now","sample":"panel","op":"mean","field":"price1","unit":"yuan"},
  {"id":"change","op":"pct_change","args":["now","base"],"unit":"percent","expected":12.4,"digits":1}
]
```

`identities` 需要 `id,total,parts`，`total` 为总量指标 id，`parts` 为分项指标 id 数组，可指定 `digits`。按未取整结果核对，不允许自动补残差。单位冲突、零分母或负权重需要另核。核心不处理净空头权重、复杂调查权重或回归加权。将口径想成“分项/净额”时，分项可以超过 100%，另有负抵消项即可。占比大于一不能单独判断为异常。

**合成分解**。四个网点的路径成本增量依次为 −40、−40、228、228 元，每点净额均为 100 元。等权得 376/400 = 94%。权重改用 1、1、3、3 后得 1288/800 = 161%，包装分项为 −61%，加起来 100%。这些比率随口径改变，不能据此推断行为反应。单价 10、10、30、30 元的简单均价为 20 元，件数加权均价为 25 元，最后一家对加权均价的贡献为 3×30/8 = 11.25 元。

**有界缺失**。已观测合计 S，缺失 m 个，总数 N，评分界为 L 到 H。全体等权均值的可行范围为 [(S+mL)/N, (S+mH)/N]。模拟中 S=100，m=2，N=4，量程 0 到 100，范围为 25 到 75。这一范围由支持集决定，无法替代置信区间或选择模型估计。

## 小型 OLS 与导出结果

`models` 每项包括 `id,sample,y,x,term,vce,report`。`x` 为解释变量名的有序数组，`term` 从中选一个目标系数。可给 `fe` 分类字段数组，`vce` 为 `classical`、`hc1`、`cluster`。只有后者另给 `cluster` 字段。`level` 默认 0.95，`digits` 默认 6。每个不同的系数检验使用独立 id，可共享同一数据与结果表。

```json
{"id":"m1","sample":"panel","y":"minutes","x":["km","grade"],"term":"km","fe":["wave"],"vce":"cluster","cluster":"site","report":"estimates.csv","digits":6}
```

- 估计含截距，固定效应逐维展开虚拟变量，按原始字符串排序略去第一类。使用两轮正交化的 QR 分解。所有字段应显式筛到完整样本。不会自动删缺失、单例、共线列或按显著性更换模型。
- N 是观测数，K 包含截距和展开的固定效应，G 是聚类数。常规方差用残差平方和除以 N−K。HC1 将逐观测稳健方差乘 N/(N−K)。单向 CR1 先在聚类内汇总得分，再做外积求和，并乘 G/(G−1) × (N−1)/(N−K)。该设定可能不同于吸收固定效应或嵌套固定效应的软件默认值。
- 目标为双侧 t 检验 零假设 β=0。常规与 HC1 使用 N−K 自由度，聚类使用 G−1。区间用相应 t 分位数。少簇、弱识别、抽样设计或多向聚类均须回到适用方法。数值上限为 K≤96 且 N×K²≤40,000,000。IV、GLM、事件研究估计器、复杂抽样、HAC 和自助法均未实现。
- `families` 每项含 `id,members,method`。`members` 列出事先确定的全部模型 id，每个 id 只进一个族。`method` 可选 `holm,bonferroni,bh`。用未取整双侧 p 值。任一成员缺失，全族不算。需人工核对族定义、依赖假设、完整披露和错误率目标。调整后 p 与普通区间不能混称为同步置信区间。
- `report` 是相对路径的 UTF-8 CSV。每个 `model,term` 组合应唯一。列 `model,term,y,x,sample,vce,fe,cluster,n,groups,df,level,coef,se,low,high,p` 必需。`x,fe` 的值用竖线连接字段名（如 `km|grade`），无固定效应或聚类留空，非聚类 `groups` 填 0。加入 `fingerprint` 以核对成员，仅有 n 会报告待核。声明检验族还需 `adj,method,family`。导出 CSV 时确保每一列按上述定义命名。保留原表，必要的列名映射单独记录。
- 保留完整精度。一般比对容差为 0.5 × 10 的负 `digits` 次方，另留两个浮点末位。计数、自由度和置信水平精确比较。极小 p 值应在导出表用科学计数法，正文可写阈值。不要报“概率为零”。不同列精度差异大时以完整导出表核对，再用 `bindings` 为稿内各项设置各自精度。

## 记录实际估计样本

成员签名使用实际纳入回归的主键，不得取全表冒充。在 Stata 完成估计后单独保存 `e(sample)` 对应的键，在 R 明确保留删失后的模型行标识，在 Python 对照建模矩阵行索引。顺序和包含前导零的 ID 都要核实。签名只检查名单，数据值另验文件哈希。以下伪输入 `key` 和 `rows` 分别表示有序键名和仅含真实纳入记录的字典列表。

```python
import hashlib, json
keys = sorted([[str(row[c]).strip() for c in key] for row in rows])
assert keys and all(all(r) for r in keys)
assert len(set(map(tuple, keys))) == len(keys)
payload = json.dumps([key, keys], ensure_ascii=False, separators=(",", ":"))
fingerprint = hashlib.sha256(payload.encode("utf-8")).hexdigest()
```

先按同一缺失码处理扩展缺失。不要向外公开包含保密标识的键清单或哈希。不能复跑原程序时要注明仅执行了上述替代核对。
