"""Optional A4 review copy. ReportLab uses the standard Chinese CID font."""
from __future__ import annotations
from io import BytesIO
from functools import lru_cache
import re
from reportlab.lib.pagesizes import A4
from reportlab.lib.colors import HexColor
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas
from core import STATE, display
from render import findings,command

CJK="STSong-Light"
pdfmetrics.registerFont(UnicodeCIDFont(CJK))
W,H=A4
M=43
WIDTH=W-2*M
INK="#17344A"
SLATE="#4C6372"
SOFT="#E7EFF1"
TEAL="#05685E"
PALE="#F0F6F6"
RUST="#A33F32"
COLORS={"P0":RUST,"P1":"#875107","P2":"#30588C"}
LATIN="Helvetica"
BOLD="Helvetica-Bold"

def clean(text):
    return re.sub(r"[\x00-\x1F\u202A-\u202E\u2066-\u2069]"," ",str(text)).replace("↔"," / ").replace("·"," / ")

@lru_cache(maxsize=8192)
def char_width(ch,size,bold=False):
    font=(BOLD if bold else LATIN) if ord(ch)<128 else CJK
    return pdfmetrics.stringWidth(ch,font,size)

def fit_lines(text,width,size,bold=False):
    lines=[]
    line=""
    length=0.
    for word in re.findall(r"[a-zA-Z0-9./_-]+|.",clean(text)):
        w=sum(char_width(c,size,bold) for c in word)
        if line and length+w>width and w<=width:
            lines.append(line.rstrip())
            line,length="",0.
        for ch in word:
            cw=char_width(ch,size,bold)
            if line and length+cw>width:
                lines.append(line.rstrip())
                line,length="",0.
            if ch==" " and not line:
                continue
            line+=ch
            length+=cw
    if line:
        lines.append(line.rstrip())
    return lines or [""]

class Book:
    def __init__(self,title,series="EMPIRICAL RESEARCH   /   QA",foot="本地审计副本   /   请与 JSON 证据记录合用"):
        self.stream=BytesIO()
        self.c=Canvas(self.stream,pagesize=A4,pageCompression=1)
        self.c.setTitle(clean(title))
        self.c.setAuthor("Empirical Research QA")
        self.series=series
        self.foot=foot
        self.page=0
        self.y=0
        self.section=""

    def box(self,x,y,w,h,fill,r=0):
        self.c.setFillColor(HexColor(fill))
        self.c.roundRect(x,y,w,h,r,fill=1,stroke=0)

    def line(self,x,y,text,size=10,color=INK,bold=False):
        self.c.setFillColor(HexColor(color))
        for token in re.findall(r"[\x20-\x7e]+|[^\x20-\x7e]+",clean(text)):
            font=(BOLD if bold else LATIN) if ord(token[0])<128 else CJK
            self.c.setFont(font,size)
            self.c.drawString(x,y,token)
            x+=pdfmetrics.stringWidth(token,font,size)

    def new(self,section):
        if self.page:
            self.c.showPage()
        self.page+=1
        self.section=section
        self.box(M,H-40,16,7,TEAL,2)
        self.line(M+24,H-40,self.series,9,TEAL,True)
        self.line(W-162,H-40,section,9,SLATE)
        self.box(M,48,WIDTH,.7,SOFT)
        self.line(M,31,self.foot,8.7,SLATE)
        self.line(W-M-28,30,f"{self.page:02d}",10,TEAL,True)
        self.y=H-78

    def ensure(self,height):
        if self.y-height<52:
            self.new(self.section)

    def text(self,text,size=11,color=INK,step=None,after=7,bold=False,indent=0,width=None):
        lines=fit_lines(text,width or WIDTH-indent,size,bold)
        step=step or size*1.55
        for s in lines:
            self.ensure(step)
            self.line(M+indent,self.y,s,size,color,bold)
            self.y-=step
        self.y-=after

    def heading(self,text):
        self.ensure(53)
        self.y-=5
        self.text(text,14,TEAL,after=5)

    def stats(self,items):
        w=(WIDTH-9*(len(items)-1))/len(items)
        self.ensure(83)
        for i,(title,value,color) in enumerate(items):
            x=M+i*(w+9)
            self.box(x,self.y-54,w,64,PALE,5)
            self.line(x+12,self.y-8,title,10,SLATE)
            self.line(x+12,self.y-41,value,21,color,True)
        self.y-=78

    def item(self,e):
        p=e["priority"]
        title=f"{e['id']}    {e['title']}"
        lines=fit_lines(title,WIDTH-75,12,True)
        rows=[("定位",e["location"]),("证据",e["evidence"]),("影响",e["impact"]),
              ("建议",e["recommendation"]),("验收",e["acceptance"])]
        chunks=[(k,fit_lines(v,WIDTH-53,10.4)) for k,v in rows]
        needed=50+len(lines)*17+sum(len(x)*15+2 for _,x in chunks)
        self.ensure(min(needed,690))
        self.box(M,self.y-5,33,19,COLORS[p],3)
        self.line(M+10,self.y,p,10,"#FFFFFF",True)
        for s in lines:
            self.ensure(17)
            self.line(M+43,self.y,s,12,INK,True)
            self.y-=17
        self.line(M+43,self.y,e["code"]+"    /    "+STATE[e["state"]]+"    /    C1",9,COLORS[p])
        self.y-=21
        for label,parts in chunks:
            self.ensure(15)
            self.line(M,self.y,label,10,SLATE)
            for s in parts:
                self.ensure(15)
                self.line(M+43,self.y,s,10.4)
                self.y-=15
            self.y-=2
        self.box(M,self.y+3,WIDTH,.6,SOFT)
        self.y-=18

    def finish(self):
        self.c.save()
        return self.stream.getvalue()

def make_pdf(r):
    b=Book(r["project"])
    b.new("01    /    结果速览")
    b.text(r["project"],21,step=29,after=2)
    b.text(f"审计记录    /    v{r['engine']}    /    {r['timestamp_utc'][:19]} UTC    /    Python {r['python']}",
           9,SLATE,after=20)
    b.stats([(p+" "+s,str(r["priorities"][p]),COLORS[p]) for p,s in
             (("P0","关键"),("P1","解释与复现"),("P2","表达"))]+[("退出码",str(r["exit_code"]),INK)])
    c=r["counts"]
    b.text(f"冲突 {c['fail']}，人工复核 {c['review']}，尚未核验 {c['unverified']}，"
           f"未实现 {c['not_implemented']}，执行失败 {c['error']}。",11)
    b.text(f"已登记 {len(r['files'])} 份输入，执行通过 {c['pass']} 项。"
           f"阈值 {r['fail_on']}，范围 {', '.join(r['rules']) or '基础输入'}。",10.5,SLATE)
    b.text("优先级说明处理顺序。多条提示可能指向同一根因。通过项不代表实质可信，"
           "退出码 0 仍需检查未覆盖项目。",10.5,SLATE)
    b.heading("复算命令 C1")
    b.text("从技能根目录执行。替换 PROJECT 和可选的 MANIFEST 目录，按本机约定调整引号。",10.3)
    b.text(command(r),9.1,TEAL,step=14,after=12,bold=True)
    b.heading("阅读范围")
    for note in dict.fromkeys(r["limits"]):
        b.text(note,10.3,SLATE,step=15.5,after=5)
    pending=findings(r)
    section=1
    if pending:
        first={}
        for e in pending:
            first.setdefault(e["area"],e)
        sample=list(first.values())[:4]
        if b.y>135+len(sample)*25:
            b.heading("优先核对的记录")
            for e in sample:
                title=e["location"]+"    /    "+e["title"]
                cut=fit_lines(title,WIDTH-92,10.3)
                b.line(M,b.y,e["priority"]+"    "+e["id"],10.1,COLORS[e["priority"]],True)
                b.line(M+78,b.y,cut[0]+("..." if len(cut)>1 else ""),10.3,INK)
                b.y-=22
        section+=1
        b.new(f"{section:02d}    /    逐项核对")
        for e in pending:
            b.item(e)
    if r["metrics"] or r["estimates"] or r["captions"] or r["bindings"]:
        section+=1
        b.new(f"{section:02d}    /    复算明细")
        if r["metrics"]:
            b.heading("指标与算法")
            for i,(k,v) in enumerate(r["metrics"].items()):
                label=f"{k}    /    {v['method']}"
                val=display(v["value"])+" "+v["unit"]
                if len(label)>47 or len(val)>24:
                    b.text(label+"    "+val,10.1)
                else:
                    b.ensure(20)
                    if i%2==0:
                        b.box(M,b.y-5,WIDTH,19,PALE)
                    b.line(M+8,b.y,label,10.1)
                    b.line(M+307,b.y,val,10.1,TEAL,True)
                    b.y-=20
            b.y-=10
        if r["estimates"]:
            b.heading("内置 OLS 重估")
            for k,v in r["estimates"].items():
                b.ensure(60)
                b.text(f"{k} / {v['term']}    n = {v['n']}    df = {v['df']}    "
                       f"b = {display(v['coef'])}    SE = {display(v['se'])}",10.3,after=1,bold=True)
                b.text(f"{v['level']*100:g}% CI [{display(v['low'])}, {display(v['high'])}]    "
                       f"p = {display(v['p'])}    校正 p = {display(v.get('adj','未计算'))}",10.2,SLATE)
        if r["captions"]:
            b.heading("表图与公式定位")
            for k in dict.fromkeys(x["doc"] for x in r["captions"]):
                b.text("    ".join(x["label"]+" "+x["location"] for x in r["captions"] if x["doc"]==k),
                       9.9,SLATE,step=15)
        if r["bindings"]:
            if b.y<105+min(605,len(r["bindings"])*21):
                b.new(b.section)
            b.heading("文稿、表格与图件读数")
            b.text("读数为抽取值。参照值来自清单、复算指标或模型。小数位只用于数值比较，后缀另核。",
                   10.1,SLATE,after=10)
            def table_head():
                b.box(M,b.y-5,WIDTH,20,INK)
                for pos,title in [(8,"标识与位置"),(254,"读数"),(331,"参照值"),(445,"小数位")]:
                    b.line(M+pos,b.y+1,title,9.7,"#FFFFFF")
                b.y-=20
            table_head()
            for i,x in enumerate(r["bindings"]):
                labels=fit_lines(x["id"]+"    /    "+x["location"],238,9.5)
                actual=fit_lines(display(x["value"]),68,9.5)
                target=fit_lines(display(x["expected"]),106,9.5)
                high=18+14*(max(map(len,[labels,actual,target]))-1)
                if high>610:
                    b.text(x["id"]+"    /    "+x["location"]+"    "+display(x["value"])+
                           "    /    "+display(x["expected"])+"    "+str(x["digits"]),9.5)
                    continue
                if b.y-high<56:
                    b.new(b.section)
                    table_head()
                if i%2==0:
                    b.box(M,b.y-high+13,WIDTH,high,PALE)
                for pos,lines in [(8,labels),(254,actual),(331,target),(458,[str(x["digits"])])]:
                    for j,s in enumerate(lines):
                        b.ensure(j*14+10)
                        b.line(M+pos,b.y-j*14,s,9.5,TEAL if pos==331 else INK)
                b.y-=high
            b.y-=8
    if b.y<150+min(545,len(r["files"])*37):
        section+=1
        b.new(f"{section:02d}    /    文件指纹")
    b.heading("输入清单")
    b.text("下列为本次读取内容的 SHA-256 和修改时间。复制文件与解压均可能改变时间。"
           "JSON 另存每项核对状态、数值与复算参数。",10.4,SLATE)
    for f in r["files"]:
        b.ensure(43)
        b.text(f"{f['path']}    /    {f['bytes']} B    /    {f['mtime_utc'][:19]} UTC",
               10.1,step=15,after=0,bold=True)
        b.text(f["sha256"],9.2,SLATE,step=13,after=8)
    return b.finish()
