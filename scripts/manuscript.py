"""Version comparisons, caption inventory and anchored numerical assertions."""
from __future__ import annotations
from collections import Counter
import re
from core import Unavailable, Undefined, canonical, close, digest, display, number
from readers import anchor

CAPTION=re.compile(r"^(?:#{1,6}\s*|\*{1,2})?(表|图|公式|式|Table|Figure|Equation)\s*"
                   r"[（(]?([A-Z]?\d+(?:[.-]\d+)*)(?:[）)]|(?=\s|[.：:、|*]|$))",re.I)
LABEL={"table":"表","figure":"图","equation":"式","公式":"式"}
TOKEN=re.compile(r"^\s*(?:[=：:]\s*)?([+−-]?(?:(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+)"
                 r"(?:[Ee][+-]?\d+)?)(?!\d|[,.，]\d|[Ee](?![A-Za-z]))")
def flat(lines):
    parts=[]
    for line in lines:
        s=line.text.strip()
        if line.loc.split(":",1)[0].lower().endswith((".md",".markdown")):
            s=re.sub(r"^#{1,6}\s+","",s)
            if s.startswith("|") and s.endswith("|"):
                cells=s[1:-1].split("|")
                if all(re.fullmatch(r":?-{3,}:?",cell.strip()) for cell in cells):
                    continue
                s="".join(cells)
        parts.append(canonical(s))
    return "".join(parts)

def mismatch_location(left,right):
    x,y=flat(left),flat(right)
    offset=next((i for i,(v,w) in enumerate(zip(x,y)) if v!=w),min(len(x),len(y)))
    def loc(lines):
        count=0
        for line in lines:
            count+=len(flat([line]))
            if count>offset:
                return line.loc
        return lines[-1].loc+" 末尾"
    return loc(left)+" ↔ "+loc(right)

def versions(a,d):
    lines=a.docs[d["id"]]
    loc=d["path"]
    compact=flat(lines)
    a.files[loc]["text_sha256"]=digest(compact.encode())
    if "version" in d:
        label=d["version"]
        prefix=r"(?<![A-Za-z0-9])" if re.match(r"[A-Za-z0-9]",label) else ""
        suffix=r"(?![A-Za-z0-9])" if re.search(r"[A-Za-z0-9]$",label) else ""
        mark=re.compile(prefix+re.escape(label)+suffix)
        shown=[l.loc for l in lines if mark.search(l.text)]
        a.test(bool(shown),"version","V.VERSION","P0",shown[0] if shown else loc,
               "版本标记",f"预期包含 {d['version']}，命中 {len(shown)} 行。",
               "封面或附件可能过期。","对照冻结目录，重导出对应稿件。","版本标记和签发记录一致。")
    if "compare" in d:
        reference=d["compare"]
        if reference not in a.docs:
            a.gap("version","V.COMPARE",loc,Unavailable("比较基准不可读 "+reference))
        else:
            other=a.docs[reference]
            same=compact==flat(other)
            position=loc if same else mismatch_location(lines,other)
            a.test(same,"version","V.COMPARE","P1",position,"稿本提取文本比较",
                   f"与 {reference} 比较，规范化后字符数 {len(compact)} 与 {len(flat(other))}，"
                   f"内容{'相同' if same else '有差异'}。忽略空白、大小写、Markdown 标题前缀及简单表格分隔符。",
                   "复核的稿本可能与提交件不同，提取顺序也可能造成差异。",
                   "从首处差异对照正文、表注、图源和附件，确认后统一导出。",
                   "差异已逐项解释或重导出后一致。",uncertain=True)
    if d["role"] not in ("main","edition","appendix"):
        return
    found=[]
    for line in lines:
        m=CAPTION.match(line.text.strip())
        if not m:
            continue
        kind=LABEL.get(m[1].casefold(),m[1])
        label=kind+m[2]
        found.append(label)
        a.captions.append(dict(doc=d["id"],location=line.loc,label=label))
    known=d.get("captions")
    counts=Counter(found)
    duplicates=[k for k,v in counts.items() if v>1]
    if known is not None or found:
        marks=[item for item in a.captions if item["doc"]==d["id"]]
        problem=loc
        seen=set()
        for i,m in enumerate(marks):
            if m["label"] in seen or (known is not None and (i>=len(known) or known[i]!=m["label"])):
                problem=m["location"]
                break
            seen.add(m["label"])
        a.test(not duplicates and (known is None or known==found),"version","V.CAPTIONS","P1",problem,
               "表图公式编号与顺序",f"识别 {found}，声明 {known or '未指定顺序'}，重号 {duplicates}。",
               "交叉引用可能指向旧表或误识别行首正文。","对照定位目录检查题注、文中引用、附录及续表。",
               "编号、顺序和引用指向一致，单独确认未抽取的公式和图片。",uncertain=True)

def bind(a,d):
    k=d["id"]
    if "cell" in d:
        matches=[l for l in a.docs.get(d["doc"],[]) if l.loc.endswith(":"+d["cell"])]
        if len(matches)!=1:
            raise Unavailable(f"Word 单元格 {d['doc']} {d['cell']} 命中 {len(matches)} 次")
        line=matches[0]
        label=d["cell"]
        after=line.text
    else:
        label=d["anchor"]
        line=anchor(a,d["doc"],label,d.get("page"))
        after=line.text.split(label,1)[1]
    token=TOKEN.match(after)
    if not token:
        raise Unavailable("锚点后未读到可解析的紧邻数值 "+line.loc)
    rest=after[token.end():].lstrip()
    if re.match(r"^[,，.]\d",rest) or re.match(r"^\s+\d{3}(?:\D|$)",after[token.end():]):
        raise Unavailable("疑似非标准分组或小数符号 "+line.loc)
    actual=number(token[1].replace(",",""))
    suffix=d.get("suffix","")
    if "metric" in d:
        metric=a.values.get(d["metric"])
        if not metric:
            raise Unavailable("指标尚未算出 "+d["metric"])
        expected=metric["value"]
        ref=d["metric"]
        if "as" in d:
            a.test(metric["method"]==d["as"],"results","R.ATTRIBUTION","P0",line.loc,
                   "数值的统计含义",f"「{label}」对应 {ref} 的实际算法为 {metric['method']}，文意标注为 {d['as']}。",
                   "将原均价、组内量和加权贡献混称，会改变读者对量级的理解。",
                   "按实际公式重标列名，另列权重、全体分母和加权贡献。",
                   "标题、图注、正文及公式指向同一个统计量。")
    elif "model" in d:
        ref=d["model"]+"."+d["column"]
        expected=a.output.get(d["model"],{}).get(d["column"])
        if expected is None:
            raise Unavailable("估计量尚未算出 "+ref)
    else:
        expected=d["value"]
        ref="清单字面值"
    digits=d.get("digits",6)
    same=close(actual,expected,digits)
    a.numbers.append(dict(id=k,location=line.loc,anchor=label,value=actual,expected=expected,
                          digits=digits,ref=ref,suffix=suffix))
    a.test(same,"results","R.BINDING","P0",line.loc,"稿件或图表数值 "+k,
           f"「{label}」后为 {display(actual)}，{ref} 为 {display(expected)}，核对到小数 {digits} 位。",
           "正文、表格、图例或估计输出未对齐。","定位原始单元格和图源，按统一单位、样本与精度重新导出。",
           "锚点唯一，读数和绑定值的差异不超过末位的一半。",actual=actual,expected=expected,ref=ref)
    if suffix:
        a.test(rest.startswith(suffix),"results","R.UNIT","P1",line.loc,"数值后缀与单位",
               f"「{label}」期望 {suffix}，读到 {rest[:len(suffix)+1]!r}。",
               "比例、百分数、百分点或量纲可能混淆。","按单位定义换算，核对坐标轴和表头。","数值及其后缀均符合定义。")

def bindings(a):
    for d in a.cfg.get("bindings",[]):
        try:
            bind(a,d)
        except (Undefined,Unavailable) as e:
            a.gap("results","R.ANCHOR","bindings."+d["id"],e)
