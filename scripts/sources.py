"""Offline comparison of citation records, primary locators and claim scope."""
from __future__ import annotations
import datetime
import re
from core import Invalid, Unavailable, Unsupported, canonical, close, display, require, strict_json, SHA
from readers import anchor

DOI=re.compile(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+",re.I)
def norm_doi(s):
    return re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)","",s.strip(),flags=re.I).lower()

def receipt(a,path):
    obj=strict_json(a.read(path,limit=1024*1024))
    fields=("author","year","title","access","origin","retrieved","version","locator")
    require(isinstance(obj,dict) and all(isinstance(obj.get(k),str) and obj[k].strip() for k in fields),
            f"书目回执需含 {fields}")
    require(obj["access"] in ("index","abstract","table","fulltext"),"未知证据级别")
    require(obj["origin"] in ("reprint","independent","unknown"),"未知数据归属")
    require(isinstance(obj.get("doi",""),str),"回执 DOI 应为字符串")
    if "source_sha256" in obj:
        require(isinstance(obj["source_sha256"],str) and SHA.fullmatch(obj["source_sha256"]),"原件 SHA-256 无效")
    try:
        date=datetime.date.fromisoformat(obj["retrieved"])
        require(date.isoformat()==obj["retrieved"],"书目回执日期使用 YYYY-MM-DD")
    except ValueError as e:
        raise Invalid("书目回执日期使用有效的 YYYY-MM-DD") from e
    return obj

def in_entry(key,value,text):
    # The common-format DOI and year must not match prefixes of other identifiers.
    if key=="doi":
        ident=norm_doi(value)
        return bool(re.search(r"(?<![a-z0-9])"+re.escape(ident)+
                              r"(?![a-z0-9/_-]|[.][a-z0-9])",text.casefold()))
    if key=="year" and value.isdigit():
        return bool(re.search(r"(?<!\d)"+re.escape(value)+r"(?!\d)",text))
    return canonical(value) in canonical(text)

def citation(a,d):
    k=d["id"]
    loc="citations."+k
    try:
        loc=anchor(a,d["doc"],d["anchor"]).loc
    except Unavailable:
        pass
    if d.get("doi"):
        doi=norm_doi(d["doi"])
        a.test(bool(DOI.fullmatch(doi)),"sources","S.DOI","P1",loc,"DOI 常见格式筛查",
               f"登记文本 {doi}，未联网解析。","录入可能有误，历史 DOI 也可能超出常用模式。",
               "对照出版社或注册机构的正式元数据，保留少见但有效的标识。",
               "标识可由权威元数据核实，或有明确的无 DOI 说明。",uncertain=True)
    line=None
    try:
        line=anchor(a,d["doc"],d["anchor"])
        loc=line.loc
        absent=[f for f in ("author","year","title","doi") if f in d and
                not in_entry(f,d[f],line.text)]
        a.test(not absent,"sources","S.ENTRY","P1",loc,"书目字段在稿件中的位置 "+k,
               f"同一定位行未匹配的声明字段 {absent}。","清单与送审稿可能对应不同条目，换行也会影响匹配。",
               "核对条目全文、卷期、姓名顺序与换行。","稿内条目与引文台账一致。",uncertain=True)
    except Unavailable as e:
        a.gap("sources","S.ENTRY",loc,e)
    if "receipt" not in d:
        a.gap("sources","S.NO_RECEIPT",loc,Unavailable("无可比书目回执，无法核验该条。不能据此断言文献不存在。"))
        return
    try:
        record=receipt(a,d["receipt"])
    except (Invalid,ValueError,OSError,Unavailable,UnicodeError) as e:
        a.gap("sources","S.RECEIPT",d["receipt"],e)
        return
    a.receipts[k]=record
    diffs={}
    for f in ("author","year","title","doi"):
        fmt=norm_doi if f=="doi" else canonical
        if fmt(record.get(f,""))!=fmt(d.get(f,"")):
            diffs[f]=[d.get(f),record.get(f)]
    a.test(not diffs,"sources","S.METADATA","P1",loc+" ↔ "+d["receipt"],"书目与本地回执 "+k,
           f"层级 {record['access']}，版本 {record['version']}，差异 {diffs}。",
           "文献可能错配，也可能是不同版本、译名或网络首发年份。","比对正式题名、出版年、作者次序、标识和版本。",
           "差异逐项有出版社或正式索引依据。",uncertain=True,differences=diffs,access=record["access"])

def verify_source(a,d,line):
    k=d["citation"]
    rec=a.receipts.get(k)
    if not rec:
        a.gap("sources","S.SCOPE",line.loc,Unavailable("没有取得来源回执 "+k))
        return
    if d["kind"]=="bibliographic":
        return
    if rec["access"] in ("index","abstract"):
        a.gap("sources","S.SCOPE",line.loc,Unavailable(f"仅有 {rec['access']}，不足以核对页内数值、脚注或方法结论"))
        return
    if "source_doc" not in d:
        a.gap("sources","S.SCOPE",line.loc,Unavailable("仅有回执，缺原件、原页和表或脚注坐标"))
        return
    doc=d["source_doc"]
    if doc not in a.docs:
        a.gap("sources","S.SCOPE",line.loc,Unavailable("原始证据文件不可读"))
        return
    path=next(x["path"] for x in a.cfg["documents"] if x["id"]==doc)
    if not rec.get("source_sha256"):
        a.gap("sources","S.SOURCE_HASH",path,Unavailable("书目回执未与原件指纹绑定"))
    else:
        a.test(rec["source_sha256"].lower()==a.files[path]["sha256"],"sources","S.SOURCE_HASH","P0",
               path,"原件与回执指纹",f"引文 {k}，回执 {rec['source_sha256']}，本次 {a.files[path]['sha256']}。",
               "核对的原页可能来自另一个版本。","调取对应版本并冻结原件。","原件与书目回执指纹一致。")
    page=d["page"]
    if not any(l.page is not None for l in a.docs[doc]):
        a.gap("sources","S.PAGE",line.loc,Unavailable("该格式没有稳定的物理页，需提供分页文本或 PDF"))
    else:
        for field in ("table","note"):
            if field not in d:
                continue
            query=d[field]
            pattern=re.escape(query)+(r"(?!\d)" if query[-1].isdigit() else "")
            matches=[l for l in a.docs[doc] if re.search(pattern,l.text)]
            at=[l.loc for l in matches if l.page==page]
            loc=f"{line.loc} ↔ {path}:p{page}"
            if not matches:
                a.gap("sources","S.PAGE",loc,Unavailable(f"{field}「{query[:60]}」未在提取文本中出现，需看原页"))
                continue
            a.test(len(at)==1,"sources","S.PAGE","P1",loc,"原表或脚注位置 "+field,
                   f"登记页 {page}，短语「{query[:72]}」命中 {[l.loc for l in matches[:5]]}。",
                   "读者可能无法在所引页面追溯证据。","区分物理页、印刷页和附录页，核对脚注标记与适用列。",
                   "指定物理页唯一命中，人工确认该标记的实际范围。",uncertain=len(at)>1)
    if d["kind"]=="independent":
        if rec["origin"]=="unknown":
            a.gap("sources","S.ORIGIN",line.loc,Unavailable("无法确定数据生产者"))
        else:
            a.test(rec["origin"]=="independent","sources","S.ORIGIN","P0",line.loc,
                   "原始估计与转引归属",f"引文 {k} 的回执注明 {rec['origin']}，稿件标注为独立估计。",
                   "转引被重复计为独立证据。","区分编印机构和原始生产者，在表下列出原始出处与脚注。",
                   "独立估计有独立数据与方法依据，转引按原始出处标注。")

def claims(a):
    for d in a.cfg.get("claims",[]):
        kind=d["kind"]
        try:
            line=anchor(a,d["doc"],d["anchor"])
        except Unavailable as e:
            a.gap("sources","S.CLAIM","claims."+d["id"],e)
            continue
        loc=line.loc
        if "citation" in d:
            verify_source(a,d,line)
        elif kind in ("reported","independent","fact","bibliographic"):
            a.gap("sources","S.SCOPE",loc,Unavailable("没有引用标识，尚不能核对出处"))
        if kind=="forecast":
            if d.get("same_series"):
                detail="台账标明来自同一序列。"
                if "original" in d:
                    compatible=close(d["original"],d["printed"],d["decimals"])
                    detail+=f"原值 {d['original']}，印刷值 {d['printed']}，与所给舍入精度相容 {compatible}。"
                a.add("sources","S.SAME_SERIES","fail","P0",loc,"同源读数被当作预测检验",detail,
                      "同一观测的再次刊载不能提供独立的样本外准确性证据。",
                      "把差值归入版本或舍入核对。另列预测形成时点、留出期、实际值和基准模型。",
                      "预测误差由事前冻结的预测和之后观察到的独立实现值计算。")
            elif d.get("design")!="out_of_sample":
                a.gap("sources","S.FORECAST",loc,Unavailable("缺预测时点、留出期与样本外设计"))
            else:
                a.gap("sources","S.FORECAST",loc,Unavailable("已声明样本外设计，仍需人工核查信息可得时间、滚动验证、预测基准与前视偏差"))
        if kind=="causal":
            via=d.get("metric")
            if d.get("design")!="identification":
                a.add("sources","S.CAUSAL","review","P0",loc,"因果措辞缺少识别依据",
                      f"登记设计 {d.get('design','未提供')}，关联 {via or d.get('model','未给定')}。",
                      "会计比值或条件相关可能被解释为行为机制。","按分解公式解释量级和抵消项，单列反事实与识别证据。",
                      "因果判断有可辩护的设计与假设，或改为可直接支持的描述。")
            else:
                a.gap("sources","S.IDENTIFICATION",loc,Unavailable("已声明识别设计，反事实、排除限制和稳健性仍须人工核验"))
        if kind=="no_difference" and d.get("design")=="descriptive" and "metric" in d:
            m=a.values.get(d["metric"])
            if not m or m["method"] not in ("difference","pp"):
                a.gap("sources","S.DESCRIPTIVE_GAP",loc,Unavailable("需要用 difference 或 pp 绑定样本描述差，并执行 results"))
                continue
            delta=m["value"]
            precision=next(x.get("digits",6) for x in a.cfg["metrics"] if x["id"]==d["metric"])
            a.test(close(delta,0,precision),"sources","S.DESCRIPTIVE_GAP","P0",loc,
                   "样本中声称完全相等的两项读数",f"{d['metric']} = {display(delta)} {m['unit']}，"
                   f"在小数 {precision} 位比较与零的差。仅核对样本内描述值。",
                   "可直接复算的样本差与完全相等的描述冲突，无法据此推断总体差异。",
                   "分别列出两组的分子、分母和实际差，若需总体推断应另做适用检验。",
                   "样本描述与实际差一致，推断和等效性另附依据。",computed=delta)
            continue
        if kind=="no_difference" and d.get("design")=="equivalence":
            a.gap("sources","S.EQUIVALENCE",loc,Unsupported("等效性检验未实现，需人工查证事前界值、区间和检验结果"))
        if kind=="no_difference" and d.get("design")!="equivalence":
            estimate=a.output.get(d.get("model"),{})
            detail=("双侧 p = "+display(estimate["p"])+f"，区间 [{display(estimate['low'])}, {display(estimate['high'])}]。"
                    if estimate else "未取得模型区间。")
            a.add("sources","S.NULL","review","P1",loc,"无差异结论需要单独证据",detail,
                  "未拒绝零假设不能证明相等。","报告点估计、区间、可辨识量级和事先指定的等效界值。",
                  "措辞符合区间与检验设计，等效结论有相应检验。")
        if kind in ("bias_up","bias_down"):
            b=a.bound_values.get(d.get("bound"))
            if not b:
                a.gap("sources","S.MISSING_DIRECTION",loc,Unavailable("没有对应的缺失取值界"))
            elif b["low"]<b["observed"]<b["high"]:
                a.add("sources","S.MISSING_DIRECTION","review","P1",loc,"缺失偏差方向没有被限定",
                      f"已观测均值 {display(b['observed'])}，可行范围 [{display(b['low'])}, {display(b['high'])}]。",
                      "未观测样本可能把全体均值推向任一方向。",
                      "列出低值和高值情景，说明方向判断依赖的额外假设。","结论覆盖双向情景或给出可验证的选择机制。")
            else:
                a.add("sources","S.MISSING_DIRECTION","review","P1",loc,"缺失方向和边界情形",
                      f"已观测均值 {display(b['observed'])}，缺失 {b['missing']}，可行范围 [{display(b['low'])}, {display(b['high'])}]。",
                      "均值在边界上或没有缺失时，严格升降断言可能与取值界不符。",
                      "列明比较方向、缺失数量与端点，保留不变情景。","方向、比较基准与支持集一致，并披露额外假设。")
        if kind in ("accounting","association"):
            links=[(k,d[k]) for k in ("metric","model") if k in d]
            if not links:
                a.gap("sources","S.LINK",loc,Unavailable("没有引用可核对的指标或模型"))
            for field,ref in links:
                known=a.values if field=="metric" else a.output
                if ref in known:
                    a.add("sources","S.LINK","pass",None,loc,"论断已关联复算值",f"{kind} 对应 {ref}，语义仍需人工审阅。")
                else:
                    a.gap("sources","S.LINK",loc,Unavailable(f"{ref} 未得到复算值，请同时运行 results 并检查上游证据"))
