#!/usr/bin/env python3
"""CLI for audit-empirical-research. Use python -I -B scripts/audit.py --help."""
import sys
sys.dont_write_bytecode=True
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import argparse
import json

from core import (VERSION, Ledger, RULES, details, require,
                  relative, stat_read, strict_json, digest)
from contract import validate
from engine import execute
from render import markdown,summary

def parse_rules(raw, cfg):
    if raw=="all":
        return RULES
    choice=raw.split(",")
    require(set(choice)<=set(RULES),"--rules 仅支持 "+",".join(RULES)+" 或 all")
    if "results" in choice and cfg.get("datasets"):
        choice.append("data")
    return tuple(r for r in RULES if r in choice)

def parser():
    root=argparse.ArgumentParser(description="本地只读实证研究审计。使用 UTF-8。不会执行项目代码。")
    root.add_argument("--version",action="version",version=VERSION)
    sub=root.add_subparsers(dest="mode",required=True)
    for mode,help_text in (("audit","按项目清单核验"),("validate","核对清单、文件和基础可读性"),
                           ("inspect","单份文档或数据表初筛，无需配置文件")):
        p=sub.add_parser(mode,help=help_text,description=help_text)
        p.add_argument("input",type=Path,help="项目 JSON 文件或项目目录（默认 project.json）" if mode!="inspect" else "单个文件")
        if mode!="inspect":
            p.add_argument("--root",type=Path,help="独立指定输入项目根目录，允许把清单放在项目外")
        if mode=="audit":
            p.add_argument("--rules",default="all",help="all 或 version,data,results,sources,writing 的逗号分隔子集。results 含 data")
        if mode=="inspect":
            p.add_argument("--key",help="数据主键列，逗号分隔")
        if mode!="validate":
            p.add_argument("--fail-on",choices=["P0","P1","P2"],default="P1",help="触发退出码 1 的最低级别")
        p.add_argument("--json",action="store_true",help="将机器可读报告送至 stdout")
        p.add_argument("--out",type=Path,help="项目目录外尚不存在的新文件夹，写入 JSON 和 Markdown")
        p.add_argument("--pdf",action="store_true",help="同时生成打印版，需 --out 与本地 reportlab")
    p=sub.add_parser("upload",help="明确列出附件，自动建档和初筛，无需手写 JSON")
    p.add_argument("files",type=Path,nargs="+",help="首个文稿暂作正文。其余文稿、图表和数据逐个列出")
    p.add_argument("--out",type=Path,help="在输入目录外新建私有工作目录，保留 plan.json 和初筛记录")
    p.add_argument("--json",action="store_true",help="标准输出包含初筛结果、字段概览和内置草案")
    p.add_argument("--fail-on",choices=["P0","P1","P2"],default="P1")
    p.set_defaults(pdf=False)
    return root

def context(args):
    if args.mode=="upload":
        from intake import attachments
        return attachments(args)
    p=args.input
    require(not p.is_symlink(),"入口不能为符号链接")
    if p.is_dir() and args.mode!="inspect":
        p=p/"project.json"
    require(not p.is_symlink() and p.is_file(),"请输入存在的普通文件或包含 project.json 的项目目录")
    p=p.resolve()
    root=p.parent
    name=relative(p.name)
    if args.mode=="inspect":
        cfg={"schema":1,"title":"单文件初筛 · "+name}
        dataset=p.suffix.lower() in (".csv",".rds",".dta",".xlsx")
        if dataset:
            spec={"id":"input","path":name}
            if args.key:
                spec["key"]=[k.strip() for k in args.key.split(",")]
            cfg["datasets"]=[spec]
            rules=("version","data")
        else:
            require(not args.key,"--key 只适用于数据表")
            cfg["documents"]=[{"id":"input","path":name,"role":"main"}]
            rules=("version","writing")
        a=Ledger(root,name,validate(cfg),rules,args.fail_on,"inspect")
        if args.key:
            a.arguments.extend(["--key",args.key])
        a.arguments.extend(["--fail-on",args.fail_on])
        a.notes.append("单文件模式只作初筛。有其他附件时由助手统一建档，并按原始证据完成正式复核。")
    else:
        raw,modified=stat_read(p,2*1024*1024)
        cfg=validate(strict_json(raw))
        rules=parse_rules(args.rules,cfg) if args.mode=="audit" else ()
        if args.root is not None:
            require(args.root.is_dir() and not args.root.is_symlink(),"--root 需指定普通项目目录")
            root=args.root.resolve()
        a=Ledger(root,name,cfg,rules,getattr(args,"fail_on","P1"),args.mode)
        if args.root is not None:
            a.arguments[5:6]=["MANIFEST/"+name,"--root","PROJECT"]
            name="@manifest/"+name
        a.files[name]=dict(path=name,bytes=len(raw),mtime_utc=modified,sha256=digest(raw))
    return a

def save(folder,report,serialized,printed):
    # A new directory is exclusively created. Existing files are never replaced.
    folder.mkdir(mode=0o700,exist_ok=False)
    outputs=[]
    try:
        payloads={"report.json":serialized.encode("utf-8"),"report.md":markdown(report).encode("utf-8")}
        if report["command"]=="upload":
            for key,path in (("draft","plan.json"),("intake","inventory.json")):
                payloads[path]=(json.dumps(report[key],ensure_ascii=False,indent=2,allow_nan=False)+"\n").encode("utf-8")
        if printed:
            from printable import make_pdf
            payloads["report.pdf"]=make_pdf(report)
        for name,content in payloads.items():
            target=folder/name
            with target.open("xb") as f:
                outputs.append(target)
                f.write(content)
    except Exception:
        for f in outputs:
            f.unlink(missing_ok=True)
        folder.rmdir()
        raise

def main(argv=None):
    args=parser().parse_args(argv)
    try:
        require(not args.pdf or args.out is not None,"--pdf 需同时指定 --out")
        a=context(args)
        target=None
        if args.out is not None:
            target=args.out.resolve()
            require(not target.is_relative_to(a.root),"输出必须位于项目目录之外")
            require(not args.out.is_symlink() and not target.exists() and target.parent.is_dir(),
                    "输出目录必须尚不存在，且父目录必须存在")
        if args.mode=="upload":
            from intake import profile
            r=profile(a)
        else:
            r=execute(a)
        payload=json.dumps(r,ensure_ascii=False,indent=2,allow_nan=False)+"\n"
        if target is not None:
            save(target,r,payload,args.pdf)
        if args.json:
            sys.stdout.write(payload)
        elif target is not None:
            print(summary(r))
            print("已写入",target)
            if args.mode=="upload":
                print("输入根目录",a.root)
                print("初筛草案已生成。由助手按证据补足口径并继续审计，无需用户填写清单。")
        else:
            sys.stdout.write(markdown(r))
        return r["exit_code"]
    except Exception as e:
        info=details(e)
        if args.json:
            print(json.dumps(dict(exit_code=2,error=info),ensure_ascii=False))
        print("输入或执行失败 ·",info,file=sys.stderr)
        return 2

if __name__=="__main__":
    for stream in (sys.stdout,sys.stderr):
        if hasattr(stream,"reconfigure"):
            stream.reconfigure(encoding="utf-8")
    raise SystemExit(main())
