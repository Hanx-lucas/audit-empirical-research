"""Run only selected checks, preserve gaps, and never execute project code."""
from __future__ import annotations
import csv
from contract import files
from core import Unavailable
from readers import read_document,read_table
from manuscript import versions,bindings
from sample import prepare, data_receipt
from crossfields import fields as check_fields
from results import compute_metrics,compute_models, report_columns
from sources import citation,claims
from writing import editorial

def filecheck(a):
    for path,sha in files(a.cfg):
        try:
            a.read(path,sha)
        except (Unavailable,OSError) as error:
            a.gap("input","I.FILE",path,error)

def load(a,sec,reader,dest,filter_fn):
    for d in a.cfg.get(sec,[]):
        if not filter_fn(d):
            continue
        if ("version" in a.rules or a.mode=="validate") and d["path"] not in a.files:
            continue
        try:
            dest[d["id"]]=reader(a,d)
        except Exception as error:
            # Third-party readers use several unrelated error types.
            a.gap("input","I.READ",d["path"],error,"文件读取未完成")

def validate_inputs(a):
    filecheck(a)
    load(a,"documents",read_document,a.docs,lambda d:True)
    load(a,"datasets",read_table,a.tables,lambda d:True)
    from readers import read_csv
    from sources import receipt
    parents={d["id"]:d["dataset"] for d in a.cfg.get("samples",[])}
    adjusted={k for d in a.cfg.get("families",[]) for k in d["members"]}
    reports={}
    for sec in ("datasets","samples","bounds","breaks","metrics","models","citations"):
        for d in a.cfg.get(sec,[]):
            try:
                parent=d["id"] if sec=="datasets" else d.get("dataset",parents.get(d.get("sample")))
                if parent in a.tables:
                    needed=[*d.get("key",[]),*d.get("columns",{}),*d.get("where",{}),
                            *d.get("complete",[]),*d.get("x",[]),*d.get("fe",[])]
                    needed.extend(d[k] for k in ("field","weight","denom","group","y","cluster") if k in d)
                    for check in d.get("checks",[]):
                        needed.extend(check_fields(check))
                    a.tables[parent].need(needed)
                if sec=="models" and d["report"] in a.files:
                    path=d["report"]
                    if path not in reports:
                        reports[path]=read_csv(a.read(path))
                    report_columns(path,reports[path][0],d["id"] in adjusted)
                elif "receipt" in d and d["receipt"] in a.files:
                    if sec=="citations":
                        receipt(a,d["receipt"])
                    else:
                        data_receipt(a,d["receipt"])
            except (OSError,ValueError,Unavailable,csv.Error) as e:
                a.gap("input","I.STRUCTURE",sec+"."+d["id"],e)
    if not a.entries:
        a.add("input","I.VALID","pass",None,a.name,"清单与基础输入可读取",
              f"已登记 {len(a.files)} 份文件。尚未检验业务规则、统计结果或证据支持程度。")
    return a.finish()

def execute(a):
    a.bound_values={}
    if a.mode=="validate":
        return validate_inputs(a)
    rules=set(a.rules)
    if "version" in rules:
        filecheck(a)
    wanted=set()
    if "data" in rules:
        wanted.update(d["doc"] for d in a.cfg.get("breaks",[]))
    if "results" in rules:
        wanted.update(d["doc"] for d in a.cfg.get("bindings",[]))
    if "sources" in rules:
        for sec in ("citations","claims"):
            for d in a.cfg.get(sec,[]):
                wanted.add(d["doc"])
                if "source_doc" in d:
                    wanted.add(d["source_doc"])
    load(a,"documents",read_document,a.docs,
         lambda d:"version" in rules or d["id"] in wanted or ("writing" in rules and d["role"]=="main"))
    if "data" in rules:
        load(a,"datasets",read_table,a.tables,lambda d:True)
    for d in a.cfg.get("documents",[]):
        if d["id"] in a.docs and "version" in rules:
            versions(a,d)
    if "data" in rules:
        prepare(a)
    if "results" in rules:
        compute_metrics(a)
        compute_models(a)
        bindings(a)
    if "sources" in rules:
        for d in a.cfg.get("citations",[]):
            citation(a,d)
        claims(a)
    if "writing" in rules:
        for d in a.cfg.get("documents",[]):
            if d["id"] in a.docs and d["role"]=="main":
                editorial(a,d)
    covered={"version":True,"data":bool(a.cfg.get("datasets")),
             "results":any(a.cfg.get(k) for k in ("metrics","models","bindings")),
             "sources":bool(a.cfg.get("citations") or a.cfg.get("claims")),
             "writing":any(d["role"]=="main" for d in a.cfg.get("documents",[]))}
    for area in a.rules:
        if not covered[area]:
            a.gap(area,"I.NO_SCOPE",a.name,Unavailable("本轮已选择 "+area+"，但清单未声明可检查对象"))
    if "version" in rules:
        a.add("version","V.INVENTORY","pass",None,a.name,"对可读取文件登记指纹",
              f"实际登记 {len(a.files)} 个文件。未给定外部基线时，仅记录本次状态。")
    return a.finish()
