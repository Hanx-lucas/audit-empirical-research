"""Transparent arithmetic, model re-estimation, and comparison with exported results."""
from __future__ import annotations
import csv
import math
from collections import defaultdict
from core import (Invalid, Unavailable, Undefined, close, display, number)
from readers import read_csv
from regression import fit,adjust

def divide(num,den):
    if den==0:
        raise Undefined("分母为零")
    return num/den

def metric(a,d):
    op=d["op"]
    unit=d["unit"]
    method=op
    facts={}
    if "args" in d:
        args=d["args"]
        if any(k not in a.values for k in args):
            raise Unavailable("上游指标不可用 "+str(args))
        x=[a.values[k]["value"] for k in args]
        units=[a.values[k]["unit"] for k in args]
        if op in ("add","difference","pct_change","log_change","pp") and len(set(units))!=1:
            raise Undefined("输入量纲不同，请说明换算")
        if op in ("add","difference") and unit!=units[0]:
            raise Undefined("加减运算应保留量纲")
        facts.update(inputs=args,values=x)
        if op=="add":
            value=math.fsum(x)
        elif op=="difference":
            value=x[0]-x[1]
        elif op=="quotient":
            value=divide(x[0],x[1])
        elif op=="pp":
            if units[0]!="fraction" or unit!="pp" or any(not 0<=v<=1 for v in x):
                raise Undefined("百分点差要求两个 0 至 1 的 fraction，输出 pp")
            value=100*(x[0]-x[1])
        elif op=="pct_change":
            if unit!="percent":
                raise Undefined("相对变化的输出单位应为 percent")
            value=100*divide(x[0]-x[1],x[1])
        elif op=="log_change":
            if min(x)<=0 or unit!="log":
                raise Undefined("对数差要求正值和 log 单位")
            value=math.log(x[0])-math.log(x[1])
        else:
            if units[0]!="log" or unit!="percent":
                raise Undefined("指数还原要求 log 输入和 percent 输出")
            value=100*math.expm1(x[0])
    else:
        if d["sample"] not in a.samples:
            raise Unavailable("未取得样本 "+d["sample"])
        tab,rows,_=a.samples[d["sample"]]
        if not rows:
            raise Undefined("样本为空")
        facts.update(sample=d["sample"],path=tab.path,n=len(rows))
        if op=="count":
            if unit!="count":
                raise Undefined("计数单位需为 count")
            return len(rows),method,facts
        fields=[d[k] for k in ("field","denom","weight","group") if k in d]+list(d.get("where",{}))
        tab.need(fields)
        if op in ("mean","group_mean","contribution") and tab.units.get(d["field"]) not in (None,unit):
            raise Undefined("输出与原始字段声明单位不同")
        if op in ("ratio","mean_ratio") and ((unit=="percent" and d.get("scale",1)!=100) or
                            (unit=="fraction" and d.get("scale",1)!=1)):
            raise Undefined("百分比使用 scale=100，比例使用 scale=1")
        weights,nums,dens=[],[],[]
        groups=defaultdict(list)
        selected=0
        for i,r in rows:
            if any(not tab.valid(r[k]) for k in fields):
                raise Undefined(f"{tab.where(i)} 有缺失，请显式指定完整样本")
            try:
                w=number(r[d["weight"]]) if "weight" in d else 1.0
                if w<0:
                    raise Undefined("权重为负，通用均值不适用于净头寸")
                value=number(r[d["field"]])
                den=number(r[d["denom"]]) if op in ("ratio","mean_ratio") else 1
                if op=="mean_ratio":
                    value=divide(value,den)
                    den=1
            except Undefined as e:
                raise Undefined(f"{tab.where(i)} {e}") from e
            weights.append(w)
            match=tab.matches(r,d.get("where",{}))
            selected+=int(match)
            nums.append(w*value if match else 0)
            dens.append(w*den)
            if op=="group_mean":
                groups[r[d["group"]]].append((w*value,w))
        sw=math.fsum(weights)
        if not sw:
            raise Undefined("权重总和为零")
        total=math.fsum(nums)
        denominator=math.fsum(dens)
        facts.update(weight=d.get("weight"),weight_sum=sw,field=d["field"])
        if "denom" in d:
            facts.update(denom_field=d["denom"],aggregation=op)
        if op=="sum":
            value=total
            if "weight" in d:
                method="weighted_sum"
        elif op=="group_mean":
            group_values=[divide(math.fsum(v for v,w in items),math.fsum(w for v,w in items))
                          for items in groups.values()]
            value=math.fsum(group_values)/len(groups)
            facts.update(groups=len(groups),between="equal")
        else:
            if op=="contribution" and not selected:
                raise Undefined("贡献项未选中任何记录")
            if op=="mean" and "weight" in d:
                method="weighted_mean"
            facts.update(numerator=total,denominator=denominator,scale=d.get("scale",1),selected=selected)
            value=divide(total,denominator)*d.get("scale",1)
    if not math.isfinite(value) or any(isinstance(v,float) and not math.isfinite(v) for v in facts.values()):
        raise Undefined("运算出现非有限结果")
    return value,method,facts

def compute_metrics(a):
    for d in a.cfg.get("metrics",[]):
        k=d["id"]
        loc=f"metrics.{k}"
        try:
            value,method,facts=metric(a,d)
            a.values[k]=dict(value=value,unit=d["unit"],method=method,**facts)
            if "path" in facts:
                loc+=f" / {facts['path']}"
            info=f"{method} = {display(value)} {d['unit']}"
            if "denominator" in facts:
                info+=f"，分子 {display(facts['numerator'])}，分母 {display(facts['denominator'])}，倍数 {facts['scale']}"
            if "expected" in d:
                info+=f"，声明值 {display(d['expected'])}"
            a.test("expected" not in d or close(value,d["expected"],d.get("digits",6)),
                   "results","R.METRIC","P0",loc,"指标复算 "+k,info,
                   "公布值与规定的权重或分母不一致。","重建分子、分母和计量单位，核查筛选和取整位置。",
                   "未取整输入在声明精度下重现报告值。",**facts)
        except (Undefined,OverflowError,ValueError) as e:
            a.add("results","R.UNDEFINED","fail","P0",loc,"指标无法定义",str(e),
                  "现有数字缺少有效的运算基础。","核对输入、分母、缺失、量纲和权重定义。","在有效样本上得到有限复算值。")
        except Unavailable as e:
            a.gap("results","R.UPSTREAM",loc,e)
    for d in a.cfg.get("identities",[]):
        loc="identities."+d["id"]
        terms=[d["total"],*d["parts"]]
        if any(k not in a.values for k in terms):
            a.gap("results","R.IDENTITY_INPUT",loc,Unavailable("参与加总的指标不全 "+str(terms)))
            continue
        unit={a.values[k]["unit"] for k in terms}
        total=a.values[d["total"]]["value"]
        observed=math.fsum(a.values[k]["value"] for k in d["parts"])
        a.test(len(unit)==1 and close(total,observed,d.get("digits",6)),"results","R.IDENTITY","P0",loc,
               "加总恒等式",f"{d['total']} = {display(total)}，分项 {d['parts']} 合计 {display(observed)}，"
               f"差 {display(total-observed)}，单位 {sorted(unit)}。",
               "分解可能遗漏抵消项、重复计算或混用单位。",
               "按同一权重和分母保留全部正负项，使用未取整结果重新加总。",
               "分项量纲一致且与总量之差在取整容差内。")

def report_columns(loc,cols,adjusted):
    required={"model","term","y","x","sample","vce","fe","cluster","n","groups","df",
              "level","coef","se","low","high","p"}
    if adjusted:
        required.update({"adj","method","family"})
    if not required<=set(cols):
        raise Unavailable(f"{loc} 缺少结果列 {sorted(required-set(cols))}")
def compare_model(a,d,report):
    k=d["id"]
    loc=d["report"]
    cols,rows=report
    report_columns(loc,cols,"adj" in a.output[k])
    selected=[(i,r) for i,r in rows if r["model"]==k and r["term"]==d["term"]]
    if len(selected)!=1:
        raise Unavailable(f"结果表 {k} / {d['term']} 命中 {len(selected)} 条")
    i,r=selected[0]
    loc=f"{loc}:记录{i}"
    fields={s:d[s] for s in ("y","vce","sample")}
    fields.update(cluster=d.get("cluster",""),fe="|".join(d.get("fe",[])),x="|".join(d["x"]))
    estimate=a.output[k]
    if "adj" in estimate:
        fields.update(method=estimate["method"],family=estimate["family"])
    mismatch=[f"{f} 表中为 {r[f]!r}，设定为 {expect!r}" for f,expect in fields.items() if r[f]!=expect]
    a.test(not mismatch,"results","R.SPEC","P0",loc,"回归设定 "+k,
           "，".join(mismatch) if mismatch else f"被解释变量、协变量、样本标签、固定效应与方差设定相符。{fields}",
           "表注和复算可能对应不同模型或检验族。","核查实际命令、因变量、固定效应、聚类层级和样本标签。",
           "结果表元数据与预先声明、原始日志逐项一致。")
    fp=a.samples[d["sample"]][2]
    if fp is None or not r.get("fingerprint"):
        a.gap("results","R.SAMPLE_UNKNOWN",loc,Unavailable("结果表或原样本缺少可比成员签名，不能只比较 n"))
    else:
        a.test(fp==r["fingerprint"].lower(),"results","R.SAMPLE","P0",loc+"/fingerprint",
               "回归样本成员 "+k,f"导出签名 {r['fingerprint']}，复算签名 {fp}。",
               "样本个数相同仍可能换了观测。","用实际估计样本导出主键，逐条核对纳入原因。","两边成员签名相同。")
    for f in ("n","groups","df","level","coef","se","low","high","p","adj"):
        if f not in estimate:
            continue
        val=estimate[f]
        try:
            read=number(r[f])
            ok=(read==val if f in ("n","groups","df","level") else close(read,val,d.get("digits",6)))
            if f in ("p","adj"):
                ok=ok and 0<=read<=1
            if ok and f in ("p","adj") and read==0 and val>0:
                a.add("results","R.P_ROUNDED","review","P1",f"{loc}/{f}","极小概率被打印为零",
                      f"{k} 的 {f} 显示为零，复算 {display(val)}，与舍入精度相容。",
                      "读者可能把打印精度误解为精确零值。","导出未取整 p 值，正文可报告有依据的上界。",
                      "原始结果保留有效数字且正文不把 p 值解释为零。")
                continue
            if f=="se":
                ok=ok and read>0
        except Undefined:
            ok=False
        a.test(ok,"results","R."+f.upper(),"P0" if f in ("coef","n") else "P1",f"{loc}/{f}",
               f"{k} · {f} 复算",f"表内 {r[f][:50]}，复算 {display(val)}。",
               "报告值与指定估计方法不一致，影响量级或推断。","从完整估计日志重导出，检查样本、自由度、双侧检验及校正族。",
               "计数、置信水平精确相等，统计量在声明小数位的半个末位内相符。",model=k,field=f,computed=val)
    try:
        ordered=number(r["low"])<=number(r["coef"])<=number(r["high"])
    except Undefined:
        ordered=False
    a.test(ordered,"results","R.CI_ORDER","P1",loc,"区间方向与点估计",
           f"下限 {r['low']}，估计 {r['coef']}，上限 {r['high']}。","区间排版或列映射可能颠倒。",
           "重导出本模型的对称 t 区间。","下限不高于点估计，点估计不高于上限。")

def compute_models(a):
    for d in a.cfg.get("models",[]):
        k=d["id"]
        loc="models."+k
        try:
            if d["sample"] not in a.samples:
                raise Unavailable("回归样本不可用")
            tab,rows,fp=a.samples[d["sample"]]
            result=fit(tab,rows,d)
            a.output[k]=dict(result,fingerprint=fp,term=d["term"],sample=d["sample"],
                             vce=d["vce"],fe=d.get("fe",[]),cluster=d.get("cluster"))
            if d["vce"]=="cluster":
                a.notes.append(f"{k} 使用 {result['groups']} 个聚类，CR1 与 t(G-1)。独立性和小簇推断需人工评估。")
            a.add("results","R.FIT","pass",None,loc+" / "+tab.path,"小型 OLS 已重估 "+k,
                  f"{d['term']} = {display(result['coef'])}，SE = {display(result['se'])}，n = {result['n']}。",**result)
        except (Undefined,ArithmeticError) as e:
            a.add("results","R.FIT","fail","P0",loc,"无法计算声明的估计",str(e),
                  "无法据此检验报告中的统计显著性。","核对样本、秩、聚类数及估计方法，保留失败日志。",
                  "原定模型有有效自由度和可重复的估计。")
        except Unavailable as e:
            a.gap("results","R.FIT_INPUT",loc,e)
    for d in a.cfg.get("families",[]):
        ids=d["members"]
        if any(k not in a.output for k in ids):
            a.gap("results","R.FAMILY","families."+d["id"],Unavailable("检验族存在未完成模型，不缩小检验族"))
            continue
        pvals=[a.output[k]["p"] for k in ids]
        corrected=adjust(pvals,d["method"])
        for k,p in zip(ids,corrected):
            a.output[k].update(adj=p,method=d["method"],family=d["id"])
        a.add("results","R.FAMILY","pass",None,"families."+d["id"],"重新计算多重比较",
              f"{d['method']}，成员 {ids}，使用未取整的双侧 p 值。",raw=pvals,adjusted=corrected)
    reports={}
    for d in a.cfg.get("models",[]):
        if d["id"] not in a.output:
            continue
        path=d["report"]
        try:
            if path not in reports:
                reports[path]=read_csv(a.read(path))
            compare_model(a,d,reports[path])
        except (Invalid,Unavailable,OSError,UnicodeError,csv.Error) as e:
            a.gap("results","R.REPORT",path+" / "+d["id"],e)
