"""Strict versioned project format. No expression language or executable fields."""
from __future__ import annotations
import re
from core import SHA, finite, relative, require

SECTIONS = ("documents", "datasets", "samples", "bounds", "breaks", "metrics",
            "identities", "models", "families", "bindings", "citations", "claims", "artifacts")
MODEL_FIELDS = ("n", "coef", "se", "df", "p", "low", "high", "groups", "adj")
CLAIMS = ("reported", "independent", "forecast", "causal", "association", "accounting",
          "no_difference", "bias_up", "bias_down", "fact", "bibliographic")
SAMPLE_OPS = ("count", "mean", "sum", "ratio", "mean_ratio", "group_mean", "contribution")
OPS = SAMPLE_OPS + ("add",
       "difference", "quotient", "pct_change", "pp", "log_change", "exp_pct")
ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,62}")

def string(x):
    return isinstance(x, str) and bool(x.strip()) and x.strip() == x and not re.search(r"[\x00-\x1f]", x)

def names(x, empty=False):
    return isinstance(x, list) and (bool(x) or empty) and all(map(string,x)) and len(x)==len(set(x))

def integer(x, lower=0):
    return type(x) is int and x>=lower

def fields(d, required, optional, loc):
    require(isinstance(d, dict), f"{loc} 应为 JSON 对象")
    keys = set(required.split())
    unknown = set(d) - keys - set(optional.split())
    require(not unknown, f"{loc} 未知字段 {sorted(unknown)}")
    require(not (keys-set(d)), f"{loc} 缺少字段 {sorted(keys-set(d))}")

def strings(d, keys, loc):
    for k in keys.split():
        if k in d:
            require(string(d[k]), f"{loc}.{k} 应为无首尾空格的单行非空字符串")

def options(d, key, allowed, loc):
    require(d[key] in allowed, f"{loc}.{key} 仅支持 {', '.join(sorted(allowed))}")

def validate(cfg):
    fields(cfg, "schema title", " ".join(SECTIONS), "project")
    require(type(cfg["schema"]) is int and cfg["schema"] == 1, "仅支持 schema 1")
    strings(cfg, "title", "project")
    require(cfg.get("documents") or cfg.get("datasets") or cfg.get("artifacts"),
            "至少声明一份文档、数据或待登记文件")
    ids = {}
    for sec in SECTIONS:
        require(isinstance(cfg.get(sec, []), list), f"{sec} 应为列表")
        ids[sec] = set()
        for i,d in enumerate(cfg.get(sec, [])):
            loc = f"{sec}[{i}]"
            require(isinstance(d,dict) and string(d.get("id")) and ID.fullmatch(d["id"]),
                    f"{loc} 需要英文开头的短 id")
            require(d["id"] not in ids[sec], f"{loc}.id 重复")
            ids[sec].add(d["id"])
    docs, sets, samples = ids["documents"], ids["datasets"], ids["samples"]
    models, computed, paths = ids["models"], set(), set()
    for sec in SECTIONS:
        for d in cfg.get(sec, []):
            loc = f"{sec}.{d['id']}"
            if sec in ("documents", "datasets", "artifacts"):
                relative(d.get("path"))
                require(d["path"] not in paths, f"{loc} 文件已重复声明")
                paths.add(d["path"])
            if "sha256" in d:
                require(string(d["sha256"]) and SHA.fullmatch(d["sha256"]), f"{loc}.sha256 格式错误")
            if "digits" in d:
                require(integer(d["digits"]) and d["digits"]<=12, f"{loc}.digits 应为 0 至 12")
            if "where" in d:
                require(isinstance(d["where"],dict) and d["where"] and
                        all(string(k) and string(v) for k,v in d["where"].items()),
                        f"{loc}.where 应为字段与精确字符串的映射")
            for k,allowed in (("doc",docs),("dataset",sets),("sample",samples),("source_doc",docs),
                              ("citation",ids["citations"]),("metric",ids["metrics"]),
                              ("model",models),("bound",ids["bounds"])):
                if k in d:
                    require(string(d[k]) and d[k] in allowed, f"{loc}.{k} 未找到引用")
            strings(d, "anchor field unit group weight denom as column suffix term y cluster caption "
                       "note table author title doi year label handling", loc)
            if sec == "artifacts":
                fields(d, "id path", "sha256 label", loc)
            elif sec == "documents":
                fields(d, "id path role", "sha256 compare captions version", loc)
                options(d, "role", ("main","edition","figure","source","appendix"),loc)
                if "compare" in d:
                    require(string(d["compare"]) and d["compare"] in docs-{d["id"]}, f"{loc}.compare 无效")
                if "version" in d:
                    strings(d, "version", loc)
                if "captions" in d:
                    require(names(d["captions"]), f"{loc}.captions 应为有序且唯一的编号列表")
            elif sec == "datasets":
                fields(d,"id path","sha256 key rows missing columns receipt checks",loc)
                if "receipt" in d:
                    relative(d["receipt"])
                if "key" in d:
                    require(names(d["key"]), f"{loc}.key 需要唯一字段名")
                if "rows" in d:
                    require(integer(d["rows"]), f"{loc}.rows 无效")
                if "missing" in d:
                    require(names(d["missing"],True),f"{loc}.missing 只声明额外缺失码")
                require(isinstance(d.get("checks",[]),list),f"{loc}.checks 应为数组")
                check_ids=set()
                for i,check in enumerate(d.get("checks",[])):
                    pos=f"{loc}.checks[{i}]"
                    fields(check,"id left op","right parts digits",pos)
                    strings(check,"id left right",pos)
                    require(ID.fullmatch(check["id"]) and check["id"] not in check_ids,f"{pos} 标识无效或重复")
                    check_ids.add(check["id"])
                    options(check,"op",("le","lt","sum","before","by"),pos)
                    if check["op"]=="sum":
                        require("right" not in check and names(check.get("parts")) and len(check["parts"])>=2
                                and check["left"] not in check["parts"],f"{pos} 需互异的分项及总量")
                        require(integer(check.get("digits",6)) and check.get("digits",6)<=12,
                                f"{pos} 小数位需为 0 至 12")
                    else:
                        require("right" in check and check["left"]!=check["right"]
                                and "digits" not in check and "parts" not in check,f"{pos} 需不同左右字段，不接收分项或精度")
                require(isinstance(d.get("columns",{}),dict), f"{loc}.columns 应为对象")
                for k, spec in d.get("columns",{}).items():
                    col = loc+"."+k
                    require(string(k),f"{loc} 空列名")
                    fields(spec,"","unit required numeric min max levels",col)
                    strings(spec,"unit",col)
                    for flag in ("required","numeric"):
                        if flag in spec:
                            require(type(spec[flag]) is bool, f"{col}.{flag} 需要布尔值")
                    for flag in ("min","max"):
                        if flag in spec:
                            require(finite(spec[flag]),f"{col}.{flag} 需要有限数")
                    require(spec.get("min",float("-inf"))<=spec.get("max",float("inf")), f"{col} 范围倒置")
                    if "levels" in spec:
                        require(names(spec["levels"]), f"{col}.levels 应为非空字符串列表")
            elif sec == "samples":
                fields(d, "id dataset", "complete where n fingerprint",loc)
                if "complete" in d:
                    require(names(d["complete"]), f"{loc}.complete 应指定列名")
                if "n" in d:
                    require(integer(d["n"]),f"{loc}.n 需要非负整数")
                if "fingerprint" in d:
                    require(string(d["fingerprint"]) and SHA.fullmatch(d["fingerprint"]),f"{loc} 样本签名无效")
            elif sec == "bounds":
                fields(d,"id sample field low high","",loc)
                require(finite(d["low"]) and finite(d["high"]) and d["low"]<d["high"],f"{loc} 取值界无效")
            elif sec == "breaks":
                fields(d,"id dataset field at doc anchor handling","",loc)
                require(integer(d["at"]),f"{loc}.at 应为年份整数")
                options(d,"handling",("split","bridge","sensitivity","unaddressed"),loc)
            elif sec == "metrics":
                options_d = d.get("op")
                require(options_d in OPS,f"{loc}.op 不支持")
                op = d["op"]
                base = "id op unit "
                opt = "digits expected"
                if op in SAMPLE_OPS:
                    extra = {"count":"","mean":"field","sum":"field","ratio":"field denom",
                             "mean_ratio":"field denom","group_mean":"field group","contribution":"field weight where"}[op]
                    if op in ("mean","sum","ratio","mean_ratio","group_mean"):
                        opt += " weight"
                    if op in ("ratio","mean_ratio"):
                        opt += " scale"
                    fields(d,base+"sample "+extra,opt,loc)
                else:
                    fields(d,base+"args",opt,loc)
                    args = d["args"]
                    require(isinstance(args,list) and all(string(k) and k in computed for k in args)
                            and (len(args)>=2 if op=="add" else len(args)==(1 if op=="exp_pct" else 2)),
                            f"{loc}.args 必须按顺序引用已声明的指标，核对参数个数")
                if "scale" in d:
                    require(finite(d["scale"]) and d["scale"]>0,f"{loc}.scale 需要正数")
                if "expected" in d:
                    require(finite(d["expected"]),f"{loc}.expected 需有限数")
                computed.add(d["id"])
            elif sec == "identities":
                fields(d,"id total parts","digits",loc)
                require(names(d["parts"]) and set(d["parts"])<=computed and string(d["total"])
                        and d["total"] in computed-set(d["parts"]),f"{loc} 需要不同的总量和分项指标")
            elif sec == "models":
                fields(d, "id sample y x term vce report", "fe cluster digits level",loc)
                relative(d["report"])
                require(names(d["x"]) and d["term"] in d["x"] and d["y"] not in d["x"],f"{loc} 核对变量和目标系数")
                require(names(d.get("fe",[]),True),f"{loc}.fe 应为分类字段列表")
                options(d,"vce",("classical","hc1","cluster"),loc)
                require(("cluster" in d)==(d["vce"]=="cluster"),f"{loc} 聚类变量与协方差估计不一致")
                require(finite(d.get("level",.95)) and 0<d.get("level",.95)<1,f"{loc}.level 应在 (0,1)")
            elif sec == "families":
                fields(d,"id members method","",loc)
                options(d,"method",("holm","bh","bonferroni"),loc)
                require(names(d["members"]) and set(d["members"])<=models, f"{loc} 模型引用无效")
            elif sec == "bindings":
                fields(d,"id doc","anchor cell metric model column value digits suffix as page",loc)
                require(("anchor" in d)!=("cell" in d),f"{loc} 请选择 anchor 或 cell 唯一定位")
                if "cell" in d:
                    file=next(doc["path"] for doc in cfg["documents"] if doc["id"]==d["doc"])
                    require(file.casefold().endswith(".docx"),f"{loc}.cell 仅用于 DOCX 文档")
                    require(string(d["cell"]) and re.fullmatch(r"T[1-9]\d*R[1-9]\d*C[1-9]\d*",d["cell"]) and
                            "page" not in d,f"{loc}.cell 使用 T1R1C1 形式，不能同时给页码")
                require(sum(k in d for k in ("metric","model","value"))==1,f"{loc} 只能绑定一个指标、系数或字面数值")
                if "model" in d:
                    require(d.get("column") in MODEL_FIELDS,f"{loc} 回归列无效")
                else:
                    require("column" not in d,f"{loc} 只有模型可指定 column")
                if "value" in d:
                    require(finite(d["value"]),f"{loc}.value 需要数值")
                if "as" in d:
                    require("metric" in d, f"{loc}.as 仅供指标使用")
                    options(d,"as",OPS+("weighted_mean","weighted_sum",),loc)
            elif sec == "citations":
                fields(d,"id doc anchor author year title","doi receipt",loc)
                if "receipt" in d:
                    relative(d["receipt"])
            elif sec == "claims":
                fields(d,"id doc anchor kind","citation source_doc page table note metric model bound design "
                       "same_series original printed decimals",loc)
                options(d,"kind",CLAIMS,loc)
                if "design" in d:
                    options(d,"design",("descriptive","identification","out_of_sample","equivalence"),loc)
                if any(k in d for k in ("page","table","note")):
                    require("source_doc" in d,f"{loc} 原页核对需要 source_doc")
                if "source_doc" in d:
                    require("page" in d and "citation" in d and ("table" in d or "note" in d),
                            f"{loc} 请给出文献、原页和表号或脚注短语")
                if "same_series" in d:
                    require(type(d["same_series"]) is bool,f"{loc}.same_series 必须为布尔值")
                if any(k in d for k in ("original","printed","decimals")):
                    require(finite(d.get("original")) and finite(d.get("printed"))
                            and integer(d.get("decimals")) and d["decimals"]<=12,
                            f"{loc} 请声明原值、印刷值和小数位数")
            if "page" in d:
                require(integer(d["page"],1),f"{loc}.page 从 1 开始")
    members = [m for f in cfg.get("families",[]) for m in f["members"]]
    require(len(members)==len(set(members)), "每个模型只支持一个检验族")
    return cfg

def files(cfg):
    listing = {}
    for sec in SECTIONS:
        for d in cfg.get(sec, []):
            for field in ("path","report","receipt"):
                if field in d:
                    path=d[field]
                    # A later artifacts record can pin a report first referenced by a model.
                    if field=="path" and "sha256" in d:
                        listing[path]=d["sha256"]
                    else:
                        listing.setdefault(path,None)
    yield from listing.items()
