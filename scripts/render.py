"""Local Markdown and optional printable PDF. JSON is the complete record."""
from __future__ import annotations
import html
import re
import shlex
from core import STATE,display

def findings(report):
    return sorted((e for e in report["entries"] if e["priority"]), key=lambda e:(e["priority"],e["id"]))

def human(s):
    s=re.sub(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", " ",str(s))
    return html.escape(s,quote=False)

def md(s):
    return re.sub(r"([\\\x60\[\]\*\|_!~#])",r"\\\1",human(s))

def command(report):
    return shlex.join(report["command_argv"])

def summary(r):
    p=r["priorities"]
    c=r["counts"]
    return (f"P0 {p['P0']}  ·  P1 {p['P1']}  ·  P2 {p['P2']}  |  冲突 {c['fail']}  "
            f"人工复核 {c['review']}  待核 {c['unverified']}  未实现 {c['not_implemented']}  "
            f"失败 {c['error']}  |  退出码 {r['exit_code']}")

def markdown(r):
    lines=["# "+md(r["project"])+" · "+("输入验证" if r["command"]=="validate" else "审计记录"),"",
           "**"+summary(r)+"**","",
           f"范围 {', '.join(r['rules']) or '基础输入'}。跳过 {', '.join(r['skipped_rules']) or '无'}。"
           f"本次核对或计算完成 {r['counts']['pass']} 项。退出码 0 只表示当前检查没有达到报告阈值的事项。","",
           f"引擎 {r['engine']} · Python {r['python']} · {r['timestamp_utc']}","",
           "## 复算命令 C1","",
           "在技能根目录运行。用项目目录替换 PROJECT，用清单目录替换 MANIFEST（如有），按本机 shell 引号规则调整。JSON 中保存参数数组。","",
           "    "+command(r),"",
           "## 判断边界",""]+["- "+md(s) for s in dict.fromkeys(r["limits"])]
    for priority in ("P0","P1","P2"):
        items=[e for e in findings(r) if e["priority"]==priority]
        if not items:
            continue
        lines.extend(["",f"## {priority} · "+{"P0":"优先停止引用并复核","P1":"影响解释或复现","P2":"表达与可读性"}[priority],""])
        for e in items:
            lines.extend([f"### {e['id']} · {md(e['title'])}","",
                          f"{STATE[e['state']]} · {e['code']} · {md(e['location'])} · C1","",
                          "- **证据**　"+md(e["evidence"]),"- **影响**　"+md(e["impact"]),
                          "- **建议**　"+md(e["recommendation"]),"- **验收**　"+md(e["acceptance"]),""])
    if not findings(r):
        lines.extend(["","## 分级清单","","本轮没有记录冲突、待核或修订提示。仍需完成人工判断。"])
    if r["metrics"]:
        lines.extend(["","## 复算指标","","|标识|值|单位|算法|","|---|---:|---|---|"])
        for k,v in r["metrics"].items():
            lines.append(f"|{md(k)}|{display(v['value'])}|{md(v['unit'])}|{md(v['method'])}|")
    if r["estimates"]:
        lines.extend(["","## 重估结果","","|标识|n|项|系数|SE|双侧 p|区间|校正 p|","|---|---:|---|---:|---:|---:|---|---:|"])
        for k,v in r["estimates"].items():
            lines.append(f"|{md(k)}|{v['n']}|{md(v['term'])}|{display(v['coef'])}|{display(v['se'])}|"
                         f"{display(v['p'])}|{v['level']*100:g}% [{display(v['low'])}, {display(v['high'])}]|{display(v.get('adj','-'))}|")
    if r["captions"]:
        lines.extend(["","## 提取的编号",""])
        lines.extend("- "+md(c["label"])+" · "+md(c["location"]) for c in r["captions"])
    lines.extend(["","## 计算与字段核对记录",""])
    for e in r["entries"]:
        if e["state"]=="pass":
            lines.append(f"- {e['id']} · {e['code']} · {md(e['location'])}　{md(e['title'])}。{md(e['evidence'])}")
    lines.extend(["","## 输入清单","","修改日期为 UTC。复制、同步或解压均可能改变时间。",""])
    for f in r["files"]:
        lines+=["- "+md(f["path"])+f" · {f['bytes']} B · {f['mtime_utc']}  ","  SHA-256 "+f["sha256"]]
    return "\n".join(lines)+"\n"
