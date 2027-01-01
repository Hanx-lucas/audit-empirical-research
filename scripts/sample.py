"""Data structure, provenance, explicit sample selection and missing-score bounds."""
from __future__ import annotations
import datetime
import json
import math
import re
from core import (Undefined, Unavailable, Invalid, SHA, digest, display, number, strict_json, require)
from readers import anchor
from crossfields import row_rules

def sample_hash(tab,rows):
    if not tab.key:
        return None
    tab.need(tab.key)
    keys=[tuple(r[c] for c in tab.key) for _,r in rows]
    if len(set(keys))!=len(keys) or any(not tab.valid(v) for k in keys for v in k):
        return None
    payload=json.dumps([tab.key,sorted(keys)],ensure_ascii=False,separators=(",",":"))
    return digest(payload.encode("utf-8"))

def data_receipt(a,path):
    receipt=strict_json(a.read(path,limit=1024*1024))
    fields=("producer","origin","retrieved","version","unit","license","sha256")
    require(isinstance(receipt,dict) and all(isinstance(receipt.get(k),str) and receipt[k].strip()
                                             for k in fields),f"来源回执需含 {fields}")
    require(SHA.fullmatch(receipt["sha256"]),"来源回执 sha256 需为 64 位十六进制")
    try:
        date=datetime.date.fromisoformat(receipt["retrieved"])
        require(date.isoformat()==receipt["retrieved"],"来源回执日期使用 YYYY-MM-DD")
    except ValueError as error:
        raise Invalid("来源回执日期使用有效的 YYYY-MM-DD") from error
    return receipt

def analyze_table(a,d):
    t=a.tables[d["id"]]
    n=len(t.rows)
    loc=t.path
    a.test(n>0 and n==d.get("rows",n),"data","D.ROWS","P0",loc,"记录数与预期",
           f"读入 {n} 条，{len(t.cols)} 列，预期 {d.get('rows','非空')} 条。",
           "样本可能截断或合并扩张。","核查读入、连接基数和筛选日志。","逐步记录数与冻结版本相符。",n=n)
    missing_counts={k:sum(not t.valid(r[k]) for _,r in t.rows) for k in t.cols}
    a.add("data","D.PROFILE","pass",None,loc,"缺失统计已计算",
          f"{len(t.cols)} 列，{sum(missing_counts.values())} 个缺失单元格，按本表缺失码统计。",
          missing_counts=missing_counts)
    if t.key and set(t.key)<=set(t.cols):
        bad,dup=[],[]
        seen={}
        for i,r in t.rows:
            key=tuple(r[k] for k in t.key)
            if any(not t.valid(v) for v in key):
                bad.append(i)
            elif key in seen:
                dup.append((seen[key],i))
            else:
                seen[key]=i
        a.test(not bad,"data","D.KEY_MISSING","P0",t.where(bad[0]) if bad else loc,
               "主键完整性",f"键 {t.key}，空键 {len(bad)} 条，前 5 条记录号 {bad[:5]}。",
               "连接、计数和追踪可能丢失观测。","按来源回填键值或单列无法识别的样本。","主键所有组成列均非空。")
        a.test(not dup,"data","D.DUPLICATE","P0",t.where(dup[0][1]) if dup else loc,
               "主键唯一性",f"键 {t.key}，重复增量 {len(dup)} 条，前 5 对记录号 {dup[:5]}。",
               "同一单位可能被重复计权。","核查观测层级、版本或一对多合并，不要盲目去重。","观测层级明确且复合键唯一。")
    elif not t.key:
        a.gap("data","D.KEY_UNKNOWN",loc,Unavailable("未声明主键，无法判断重复行是否重复观测"))
    else:
        a.gap("data","D.KEY_UNKNOWN",loc,Unavailable("主键列不存在 "+str(sorted(set(t.key)-set(t.cols)))))
    for col,spec in d.get("columns",{}).items():
        if col not in t.cols:
            a.gap("data","D.COLUMN",loc,Unavailable("缺少声明列 "+col))
            continue
        bad=[]
        for i,row in t.rows:
            val=row[col]
            reason=None
            if not t.valid(val):
                if spec.get("required"):
                    reason="必填值缺失"
            elif "levels" in spec and val not in spec["levels"]:
                reason="不在允许类别中"
            elif spec.get("numeric") or "min" in spec or "max" in spec:
                try:
                    x=number(val)
                    if x<spec.get("min",-math.inf) or x>spec.get("max",math.inf):
                        reason="超出声明量程"
                except Undefined:
                    reason="非有限数值或格式不符"
            if reason:
                bad.append((i,reason))
        evidence=f"{col}，单位 {spec.get('unit','未声明')}，异常 {len(bad)}，前 5 条 {bad[:5]}。"
        a.test(not bad,"data","D.DOMAIN","P1",t.where(bad[0][0],col) if bad else f"{loc}/{col}",
               "字段取值与声明",evidence,"缺失码、量纲或极端录入会改变结果。",
               "追溯原记录和单位，记录任何更正或排除的理由。","逐项核对异常，字段满足有依据的取值定义。",
               definition=spec, missing=missing_counts[col])
    row_rules(a,t,d.get("checks",[]))
    if "receipt" not in d:
        a.gap("data","D.PROVENANCE",loc,Unavailable("未提供本表来源回执，无法追溯版本和取得方式"))
        return
    try:
        receipt=data_receipt(a,d["receipt"])
        h=a.files[loc]["sha256"]
        a.test(receipt["sha256"].lower()==h,"data","D.PROVENANCE","P0",d["receipt"],
               "数据与回执指纹",f"数据 {loc}，版本 {receipt['version']}，日期 {receipt['retrieved']}，"
               f"回执 {receipt['sha256']}，本次 {h}。","分析输入可能与登记版本不同。",
               "对照取得记录复原对应原表和转换链。","冻结件的指纹与来源回执一致。")
    except (ValueError,Unavailable,OSError,UnicodeError) as e:
        a.gap("data","D.PROVENANCE",d["receipt"],e)

def select(a,d):
    tab=a.tables.get(d["dataset"])
    if tab is None:
        raise Unavailable("数据表不可用 "+d["dataset"])
    filters,complete=d.get("where",{}),d.get("complete",[])
    tab.need([*filters,*complete])
    kept=[(i,r) for i,r in tab.rows if tab.matches(r,filters)]
    final=[(i,r) for i,r in kept if all(tab.valid(r[k]) for k in complete)]
    fp=sample_hash(tab,final)
    a.samples[d["id"]]=(tab,final,fp)
    n=len(final)
    loc=f"{tab.path} / samples.{d['id']}"
    a.test(n>0 and n==d.get("n",n),"data","D.FLOW","P0",loc,"样本筛选与分母",
           f"原始 {len(tab.rows)}，条件后 {len(kept)}，完整性筛选后 {n}，声明 {d.get('n','非空')}。",
           "估计量和缺失率可能用了不同的样本。","逐步列出排除数，统一表注和回归分母。",
           "每一步筛选均可复算，最后样本量与声明一致。",n=n,eligible=len(kept),raw=len(tab.rows),fingerprint=fp)
    if "fingerprint" in d:
        if fp is None:
            raise Unavailable("样本主键缺失或不唯一，不能比较成员签名")
        a.test(fp==d["fingerprint"].lower(),"data","D.MEMBERS","P0",loc,"样本成员签名",
               f"预期 {d['fingerprint']}，实得 {fp}。","同样本量也可能包含不同单位。",
               "按主键比较纳入清单并核查过滤条件。","冻结的成员名单与本次签名一致。")

def bounds(a,d):
    if d["sample"] not in a.samples:
        raise Unavailable("样本不可用")
    tab,rows,_=a.samples[d["sample"]]
    field=d["field"]
    tab.need([field])
    vals=[number(r[field]) for _,r in rows if tab.valid(r[field])]
    n,m=len(rows),len(rows)-len(vals)
    if not vals or min(vals)<d["low"] or max(vals)>d["high"]:
        raise Undefined("无已观测值，或观测值超出预设支持集")
    mean=math.fsum(vals)/len(vals)
    lo=(math.fsum(vals)+m*d["low"])/n
    hi=(math.fsum(vals)+m*d["high"])/n
    if not all(map(math.isfinite,(mean,lo,hi))):
        raise Undefined("数值超出可用浮点范围")
    a.bound_values[d["id"]]=dict(low=lo,high=hi,observed=mean,missing=m,n=n)
    a.add("data","D.BOUNDS","pass",None,f"{tab.path}/{field} / bounds.{d['id']}","有界缺失的均值情景",
          f"等权观测均值 {display(mean)}，缺失 {m}/{n}，全样本均值可在 [{display(lo)}, {display(hi)}]。"
          "只用给定支持集，未估计缺失机制。", **a.bound_values[d["id"]])

def check_break(a,d):
    t=a.tables.get(d["dataset"])
    if t is None:
        raise Unavailable("数据表不可用")
    field=d["field"]
    t.need([field])
    values=[number(row[field]) for _,row in t.rows if t.valid(row[field])]
    if not values or not all(v.is_integer() for v in values):
        raise Undefined("制度变更的时间列需要整数年份")
    year=d["at"]
    if not min(values)<year<=max(values):
        a.add("data","D.BREAK_OUTSIDE","pass",None,t.path,"检查区间未跨指定断点",f"断点 {year}。")
        return
    try:
        line=anchor(a,d["doc"],d["anchor"])
        loc=line.loc
        found=bool(re.search(r"(?<!\d)"+str(year)+r"(?!\d)",line.text))
    except Unavailable as e:
        a.gap("data","D.BREAK_ANCHOR",f"breaks.{d['id']}",e)
        return
    a.test(found and d["handling"]!="unaddressed","data","D.BREAK","P1",loc,
           "跨越声明的统计或制度断点",f"{t.path}/{field} 覆盖 {min(values):g} 至 {max(values):g}，"
           f"断点 {year}，处理 {d['handling']}，定位行含年份 {found}。",
           "跨期比较可能混入定义变化。","列出变更前后定义，分段、提供桥接依据或做敏感性分析。",
           "断点处有可定位的说明，人工核对映射表和分段结果。",uncertain=True)

def prepare(a):
    a.bound_values={}
    for sec,func in (("datasets",analyze_table),("samples",select),("bounds",bounds),("breaks",check_break)):
        if sec=="breaks" and "data" not in a.rules:
            continue
        for d in a.cfg.get(sec,[]):
            if sec=="datasets" and (d["id"] not in a.tables or "data" not in a.rules):
                continue
            try:
                func(a,d)
            except Undefined as e:
                a.add("data","D.UNDEFINED","fail","P1",f"{sec}.{d['id']}","样本计算无定义",str(e),
                      "分母或取值界无法使用。","检查缺失码、筛选、量程与年份。","样本计算有意义且可复算。")
            except (Unavailable,ArithmeticError) as e:
                a.gap("data","D.INPUT",f"{sec}.{d['id']}",e)
