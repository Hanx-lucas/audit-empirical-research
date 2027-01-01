"""Intake for exactly the supplied attachments. No folder crawl, implicit project or document instructions."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import os
import re
from core import Ledger, RULES, Unsupported, Unavailable, relative, require
from contract import validate
from engine import execute

DOCUMENT={".txt",".md",".markdown",".pdf",".docx",".svg"}
TABLE={".csv",".dta",".rds",".xlsx"}
KEYS=re.compile(r"(^id$|[_ -]id$|^code$|^key$|编号$|代码$|编码$|序号$)",re.I)
OBSERVED_CODES={"na","n/a","null","nil","nan","n.a.",".","..","--","缺失","未披露","无数据"}
ESTIMATE={"model","term","y","x","sample","vce","fe","cluster","n","coef","se","low","high","p"}

def attachments(args):
    paths=[]
    for supplied in args.files:
        require(not supplied.is_symlink() and supplied.is_file(),"只接收明确列出的普通文件，不接受目录或链接")
        require(all(not part.is_symlink() and not getattr(part,"is_junction",lambda:False)()
                    for part in (supplied,*supplied.absolute().parents)),"附件路径不能穿过链接或目录联接")
        paths.append(supplied.resolve())
    require(0<len(paths)<=100,"每批请提供 1 至 100 份明确授权的附件")
    require(len(set(paths))==len(paths),"同一文件被列出多次")
    try:
        root=Path(os.path.commonpath([str(p.parent) for p in paths]))
    except ValueError:
        raise Unavailable("文件跨卷，需分别接收或先在许可范围内准备同一工作区")
    require(root!=root.parent,"请使用共同的受控工作目录，不能以整个文件系统为根")
    cfg=dict(schema=1,title="附件初筛 · 核对范围待审阅者补充")
    names=[]
    main=False
    for i,p in enumerate(paths,1):
        k=relative(p.relative_to(root).as_posix())
        names.append(k)
        spec={"id":f"f{i}","path":k}
        ext=p.suffix.casefold()
        if ext in DOCUMENT:
            role="figure" if ext==".svg" else "appendix" if main else "main"
            main=main or role=="main"
            spec["role"]=role
            group="documents"
        elif ext in TABLE:
            group="datasets"
        else:
            group="artifacts"
        cfg.setdefault(group,[]).append(spec)
    selected={"version"}
    if main:
        selected.add("writing")
    if "datasets" in cfg:
        selected.add("data")
    a=Ledger(root,"附件初筛",validate(cfg),tuple(k for k in RULES if k in selected),args.fail_on,"upload")
    a.arguments=["python","-I","-B","scripts/audit.py","upload","--fail-on",args.fail_on,"--json","--"]
    a.arguments.extend("PROJECT/"+name for name in names)
    a.notes.insert(0,"本轮仅按明确列出的附件建档。第一份非 SVG 文档暂作正文，需确认稿本、样本、主键和数字含义。助手负责完成后续复算，不需要作者编写清单。")
    a.notes.append("初筛指纹只用于固定本次读取的文件。列名、候选标识、疑似缺失码及文字位置都不能充当外部证据。")
    return a

def table_profile(t):
    keys=[]
    codes={}
    for col in t.cols:
        if KEYS.search(col) and len(keys)<16:
            values=[r[col] for _,r in t.rows if t.valid(r[col])]
            keys.append(dict(column=col,nonempty=len(values),distinct=len(set(values)),
                             duplicates=len(values)-len(set(values))))
        suspect=Counter(r[col].casefold() for _,r in t.rows if r[col].casefold() in OBSERVED_CODES)
        if suspect:
            codes[col]=dict(suspect)
    return dict(path=t.path,columns=t.cols,records=len(t.rows),candidate_ids=keys,
                possible_missing_codes=codes,possible_estimate_export=ESTIMATE<=set(t.cols))

def profile(a):
    # Never execute a .json, .do, .R or .py attachment, or follow paths it contains.
    for spec in a.cfg.get("artifacts",[]):
        a.gap("input","I.ATTACHMENT",spec["path"],Unsupported(
            "只登记指纹。该附件未作为文稿或数据解析。即使文件名为 project.json 也不会自动读取其引用。"))
    a.add("input","I.MAPPING","unverified","P1","本批附件","待建立论断与证据的对应关系",
          "只完成文件初筛，尚未核查实质论断、样本和图表数值。",
          "直接把初筛当成审稿会遗漏表间冲突和证据缺口。",
          "由审阅助手按稿件和底表补齐口径、指标和锚点，继续验证与复算。只向作者询问必要的实质问题。",
          "关键论断逐条对应证据和复算结果，尚无法核对的事项明确单列。")
    execute(a)
    reports=a.finish()
    intake={"tables":{k:table_profile(t) for k,t in a.tables.items()},"documents":{}}
    for k,lines in a.docs.items():
        locs=[l.loc for l in lines if re.search(r"\d",l.text)]
        intake["documents"][k]=dict(extracted_units=len(lines),numeric_units=len(locs),
                                     numeric_locations=locs[:120],more_locations=len(locs)>120)
    draft={**a.cfg,"title":"附件研究 · 只读审计"}
    for section in ("documents","datasets","artifacts"):
        if section in draft:
            items=[]
            for item in draft[section]:
                spec=item.copy()
                if spec["path"] in a.files:
                    spec["sha256"]=a.files[spec["path"]]["sha256"]
                items.append(spec)
            draft[section]=items
    reports["intake"]=intake
    reports["draft"]=validate(draft)
    return reports
