"""Build entirely synthetic cases in a fresh directory. Requires NumPy, SciPy, python-docx and Pillow 10.1+.
No audit module is used to produce reference model output or fingerprints.
"""
import csv,hashlib,json,random,sys
from pathlib import Path
from io import BytesIO
import zipfile
import numpy as np
from scipy.stats import t

def sha(b):
    return hashlib.sha256(b).hexdigest()

def fingerprint(cols,rows):
    return sha(json.dumps([cols,sorted([[str(v) for v in row] for row in rows])],
                          separators=(",",":"),ensure_ascii=False).encode())

def bars(second):
    """Small inline chart. Its text and geometry need human review alongside the separate SVG."""
    from PIL import Image, ImageDraw, ImageFont
    chart=Image.new("RGB",(1500,365),"#f5f7fc")
    draw=ImageDraw.Draw(chart)
    body=ImageFont.load_default(size=40)
    small=ImageFont.load_default(size=29)
    left=270
    for tick in (0,50,100,150):
        x=left+tick*6
        draw.line((x,24,x,277),fill="#9bafc0" if tick==100 else "#cfdbe6",width=3)
        draw.text((x,303),str(tick)+"%",font=small,fill="#26425b",anchor="mt")
    for value,label,y,color in [(94,"Equal",75,"#218578"),(second,"Volume",213,"#19395d")]:
        draw.text((42,y),label,font=body,fill="#153557",anchor="lm")
        draw.rectangle((left,y-38,left+value*6,y+38),fill=color)
        draw.text((left+value*6+(60 if value==94 else 25),y),str(value)+"%",font=body,fill="#153557",anchor="lm")
    out=BytesIO()
    chart.save(out,format="PNG",dpi=(240,240))
    out.seek(0)
    return out

def make_docx(lines,bad):
    """Use native tables and paragraph styles. Keep the fixture's ZIP timestamps stable."""
    from docx import Document
    from docx.shared import Pt,Inches,RGBColor
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from datetime import datetime
    doc=Document()
    doc.core_properties.author="Empirical Research QA"
    doc.core_properties.last_modified_by="Empirical Research QA"
    doc.core_properties.created=doc.core_properties.modified=datetime(2026,12,31)
    doc.core_properties.title=lines[0].lstrip("# ")
    sect=doc.sections[0]
    sect.page_width=Inches(8.5)
    sect.page_height=Inches(11)
    sect.left_margin=sect.right_margin=sect.top_margin=sect.bottom_margin=Inches(1)
    def font(o,size,bold=False):
        o.font.size=Pt(size)
        o.font.bold=bold
        o.font.name="Times New Roman"
        o.font.color.rgb=RGBColor.from_string("111111")
        fonts=o._element.get_or_add_rPr().rFonts
        for key in list(fonts.attrib):
            if key.endswith("Theme"):
                del fonts.attrib[key]
        fonts.set(qn("w:eastAsia"),"Noto Serif CJK SC")
    for name,size in (("Normal",12),("Title",18),("Heading 1",13)):
        st=doc.styles[name]
        font(st,size,name!="Normal")
        st.paragraph_format.line_spacing=Pt({"Normal":20,"Title":27,"Heading 1":22}[name])
        st.paragraph_format.space_before=Pt(7 if name=="Heading 1" else 0)
        st.paragraph_format.space_after=Pt(5)
        for border in st.element.xpath("./w:pPr/w:pBdr/w:bottom"):
            border.set(qn("w:val"),"nil")
    for s in lines:
        if s.startswith("|"):
            rows=[row[1:-1].split("|") for row in s.splitlines()]
            rows.pop(1)
            table=doc.add_table(rows=0,cols=len(rows[0]))
            table.autofit=False
            table.style="Table Grid"
            border=OxmlElement("w:tblBorders")
            for edge in ("top","left","bottom","right","insideH","insideV"):
                elm=OxmlElement("w:"+edge)
                for name,val in (("val","single"),("sz","4"),("color","D9D9D9")):
                    elm.set(qn("w:"+name),val)
                border.append(elm)
            table._tbl.tblPr.append(border)
            for i,values in enumerate(rows):
                tr=table.add_row()
                if not i:
                    tr._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
                for j,(v,cell) in enumerate(zip(values,tr.cells)):
                    sh=OxmlElement("w:shd")
                    sh.set(qn("w:fill"),"E8EEF2" if not i else ("F7F9FA" if i%2==0 else "FFFFFF"))
                    cell._tc.get_or_add_tcPr().append(sh)
                    p=cell.paragraphs[0]
                    p.paragraph_format.line_spacing=Pt(18)
                    p.paragraph_format.space_before=Pt(3)
                    p.paragraph_format.space_after=Pt(2)
                    p.paragraph_format.keep_with_next=(i==0)
                    p.alignment=WD_ALIGN_PARAGRAPH.RIGHT if j else WD_ALIGN_PARAGRAPH.LEFT
                    font(p.add_run(v.strip()),10.5,not i)
            continue
        heading=s.startswith(("表","图1 ","# 参考"))
        style="Title" if s.startswith("# 末端") else "Heading 1" if heading else "Normal"
        p=doc.add_paragraph(s.lstrip("# "),style)
        if s.startswith(("表3 ","图1 ")):
            p.paragraph_format.page_break_before=True
        if s.startswith("图1 "):
            chart=doc.add_paragraph()
            chart.paragraph_format.line_spacing=1.0
            chart.alignment=WD_ALIGN_PARAGRAPH.CENTER
            chart.add_run().add_picture(bars(116 if bad else 161),width=Inches(5.8))
        if s.startswith(("[甲]","[乙]","[丙]","演练版本")):
            font(p.runs[0],10.5)
    f=sect.footer.paragraphs[0]
    f.alignment=WD_ALIGN_PARAGRAPH.CENTER
    field=OxmlElement("w:fldSimple")
    field.set(qn("w:instr"),"PAGE")
    f._p.append(field)
    tmp=BytesIO()
    doc.save(tmp)
    output=BytesIO()
    with zipfile.ZipFile(tmp) as src,zipfile.ZipFile(output,"w") as dest:
        for name in src.namelist():
            dest.writestr(zipfile.ZipInfo(name,(2026,12,31,0,0,0)),src.read(name),compress_type=zipfile.ZIP_DEFLATED)
    return output.getvalue()

def panel():
    rng=random.Random(2025)
    rows=[]
    for i in range(1,31):
        shock=rng.uniform(-3,3)
        for j in range(1,4):
            km=rng.randint(1,10)
            level=rng.randint(1,3)
            minutes=round(30+2*j+1.4*km+shock+rng.gauss(0,2.5),3)
            rows.append([i,j,km,level,minutes])
    m=np.array(rows)
    X=np.column_stack([np.ones(len(m)),m[:,2],m[:,3],m[:,1]==2,m[:,1]==3])
    bread=np.linalg.inv(X.T@X)
    beta=np.linalg.lstsq(X,m[:,4],rcond=None)[0]
    u=m[:,4]-X@beta
    scores=np.array([X[m[:,0]==g].T@u[m[:,0]==g] for g in range(1,31)])
    se=np.sqrt(np.diag(bread@scores.T@scores@bread*30/29*89/85))
    p=t.sf(abs(beta/se),29)*2
    crit=t.ppf(.975,29)
    fp=fingerprint(["site","wave"],[row[:2] for row in rows])
    exports=[]
    for i,term,model in ((1,"km","distance"),(2,"grade","service")):
        adj=min(1.,float(2*p[1]) if i==1 else max(2*p[1],p[2]))
        exports.append(dict(model=model,term=term,y="minutes",x="km|grade",sample="panel_all",
                            fe="wave",vce="cluster",cluster="site",n=90,groups=30,df=29,
                            level=.95,coef=beta[i],se=se[i],p=p[i],low=beta[i]-crit*se[i],high=beta[i]+crit*se[i],
                            method="holm",family="main",adj=adj,fingerprint=fp))
    return rows,exports,fp

def build(folder,bad):
    folder.mkdir(parents=True,exist_ok=False)
    def write(path,data):
        b=data if isinstance(data,bytes) else data.encode("utf-8")
        (folder/path).write_bytes(b)
        return sha(b)
    def dump(path,obj):
        return write(path,json.dumps(obj,indent=2,ensure_ascii=False,allow_nan=False)+"\n")
    def table(path,cols,rows):
        with (folder/path).open("w",encoding="utf-8",newline="") as f:
            writer=csv.writer(f,lineterminator="\n")
            writer.writerow(cols)
            writer.writerows(rows)
        return sha((folder/path).read_bytes())
    def register(name,fp,unit):
        dump(name+".receipt.json",dict(producer="离线合成器",origin="tools/make_examples.py",
            retrieved="2026-12-31",version="S1",unit=unit,license="MIT，纯模拟数据",sha256=fp))
    rows,exports,fp=panel()
    ph=table("panel.csv",["site","wave","km","grade","minutes"],rows)
    register("panel",ph,"网点 × 波次，分钟、千米、等级")
    stores=[["A","east",-40,140,100,1,10,40],["B","east",-40,140,100,1,10,60],
            ["C","east",228,-128,100,3,30,"NA"],["D","west",228,-128,100,3,30,"NA"]]
    sh=table("units.csv",["id","area","route","packing","total","volume","price","score"],stores)
    register("units",sh,"每个网点，金额为元，评分 0 至 100")
    hist=[["H1",2015,8,10],["H2",2016,7,10],["H3",2024,6,10],["H4",2025,8,10]]
    if bad:
        hist[1][0]="H1"
        hist[2][0]=""
        hist[3][2]=800
    hh=table("series.csv",["record","year","timely","deliveries"],hist)
    register("series",hh,"合成历史片段，按年计件")
    if bad:
        exports[0].update(fe="",cluster="area",n=89,coef=11.0,p=.43,fingerprint="f"*64)
        exports[1].update(low=1.25,adj=.002)
    eh=table("estimates.csv",list(exports[0]),[list(r.values()) for r in exports])
    extra=("模拟档案，非现实数据。\f原始汇总记录\n2024 期登记值 18.446 元。\f"
           "附表 A6 归档价格\n2024 期刊载值 18.45 元。\n注 a 由网点汇总簿转录，编印方未独立估计。\n")
    src=write("archive.txt",extra)
    synthetic=dict(author="模拟资料室",title="配送归档附表（合成）",year="2025")
    dump("archive.receipt.json",dict(**synthetic,access="table",origin="reprint",retrieved="2026-12-31",
            version="演练版",source_sha256=src,locator="archive.txt / 物理页 3，附表 A6，注 a"))
    public=dict(author="World Bank, IFC, MIGA",year="2016",title="World Bank Group Climate Change Action Plan 2016-2020",doi="10.1596/K8860")
    dump("metadata.receipt.json",dict(**public,access="index",origin="unknown",retrieved="2026-12-31",
            version="机构库元数据，CC BY 3.0 IGO",locator="https://openknowledge.worldbank.org/entities/publication/a8961e4e-ec3f-553d-b784-0de1db5c1c63"))
    pub=dict(public)
    if bad:
        pub["doi"]="INVALID/FORMAT"
    asa=dict(author="American Statistical Association",year="2016",
             title="American Statistical Association Releases Statement on Statistical Significance and P-Values")
    lines=["# 末端配送的成本结构与时长", "演练版本 S1。全部业务数据均由模拟器生成，断点年份仅为测试设定。",
           "成本变化来自四个网点。距离和送达时间另用三期面板分析。",
           "表1 口径与样本", "成本样本为 4 个网点。面板含 30 个站点的 90 次观测。",
           "历史序列在 2016 年新增晚班件，分段列示。" if not bad else "历史序列在 2016 年直接拼接。",
           "登记规则在 2025 年从发出日改为签收日，单独列示该年。" if not bad else "登记规则在 2025 年沿用前期分母。",
           "表2 评分覆盖",f"有评分的网点为 {3 if bad else 2} 家，观测均值为 50 分。",
           "缺失记录会使均值必然偏高。" if bad else "按零分和满分分别补齐两个缺失值，四家均值可低至 25 分，也可高至 75 分。",
           "表3 时长回归", "以分钟为单位，在控制服务等级与波次固定效应后，距离系数为 1.096。按网点聚类，双侧推断，两个系数作 Holm 校正。",
           "服务等级没有任何差异。" if bad else "服务等级系数的 95% 置信区间跨过零，未拒绝零假设，仍不能排除有实际意义的差异。",
           "表4 归档核对", "归档价 18.45 元由编印方独立估计，见资料甲第 2 页。" if bad else
           "归档价 18.45 元转录自网点汇总簿，见资料甲第 3 页附表 A6 注 a。",
           "两次读数只差 0.004 元，足见预测准确。" if bad else "精确值 18.446 元与刊载值的差额可由两位小数取整解释，两者共用底表。",
           "表5 分项与净变动","式(1) 分项比率 = 加权分项合计 / 加权净变动合计 × 100%。",
           "等权路径分项比为 94%，件数加权分项比为 161%。",
           "分项占比直接给出了行为的因果贡献。" if bad else "分项占比按成本恒等式计算。件数加权的包装分项为 -61%，合计 100%。",
           "图1 不同汇总下的路径分项比率", "独立图件见 figure.svg。上条为网点等权，下条为件数加权。",
           "表6 单价口径" if not bad else "表5 单价口径",
           "四店原均价为 20 元，这就是西区的加权贡献。" if bad else
           "四店原均价为 20 元，按件数加权均价为 25 元，其中西区对加权均价的贡献为 11.25 元。",
           "先求区内简单均价，再对两区等权，结果为 23.33 元。"]
    if bad:
        lines+=["下文将进一步分析各项指标。","这不是统计问题，而是全面赋能的抓手与闭环。",
                "关键不是金额，而是未来的变化。以上分析仅供参考。",
                "路径数字为 94%。","换句话说，等权结果就是 94%。","书目乙能直接支持该项目的配送效果。"]
    lines+=["# 参考文献","[甲] 模拟资料室（2025）配送归档附表（合成）。",
            f"[乙] {pub['author']} ({pub['year']}). {pub['title']}. DOI {pub['doi']} （书目格式演练）。"]
    if bad:
        lines+=[f"[丙] {asa['author']} ({asa['year']}). {asa['title']}."]
    def grid(rows):
        header=rows[0]
        content=[header,["---"]+[":---:"]*(len(header)-1),*rows[1:]]
        return "\n".join("| "+" | ".join(str(x) for x in r)+" |" for r in content)
    exhibits=[
        [["登记口径","样本年份","按时件数","总件数"],["原规则",2015,8,10],["新增晚班",2016,7,10],
         ["新增晚班",2024,6,10],["按签收日",2025,800 if bad else 8,10]],
        [["记录","总数（家）","有评分（家）","已评分均值"],["网点",4,3 if bad else 2,"50 分"]],
        [["解释变量","系数","聚类标准误","观测数"],["距离","11.000" if bad else "1.096","0.116",89 if bad else 90],
         ["服务等级","-0.001","0.452",90]],
        [["记录","原登记值（元）","刊载值（元）"],["2024 期","18.446","18.45"]],
        [["方案","路径分项","包装分项","净额"],["网点等权","94%","6%","100%"],["件数加权","161%","-61%","100%"]],
        [["范围","简单均价","件数加权均价","西区贡献"],["四家","20 元","25 元","20 元" if bad else "11.25 元"]]]
    full=[]
    counter=0
    for line in lines:
        full.append(line)
        if line.startswith("表") and line[1].isdigit():
            full.append(grid(exhibits[counter]))
            counter+=1
    lines=full
    doc=write("study.md","\n\n".join(lines)+"\n")
    edition=[s.replace("演练版本 S1","演练版本 S0").replace("等权路径分项比为 94%","等权路径分项比为 49%") if bad else s for s in lines]
    word=write("study.docx",make_docx(edition,bad))
    svg='''<svg xmlns="http://www.w3.org/2000/svg" width="480" height="220" viewBox="0 0 480 220">
<rect width="480" height="220" fill="#f5f7fc"/>
<g font-family="sans-serif" font-size="17" fill="#153557"><text x="30" y="40">图1　路径分项与净变动之比</text>
<rect x="30" y="60" width="141" height="34" fill="#218578"/><text x="184" y="83">网点等权 94%</text>
<rect x="30" y="115" width="241.5" height="34" fill="#19395d"/><text x="284" y="138">按件数 161%</text>
<text x="30" y="190" font-size="13">模拟数据　|　长条从 0 起，100% 对应 150 像素</text></g></svg>'''
    fig=write("figure.svg",svg.replace("161%","116%").replace('width="241.5"','width="174"') if bad else svg)
    cfg=dict(schema=1,title="末端配送研究 · "+("演练 B" if bad else "演练 A"))
    cfg["documents"]=[dict(id="paper",path="study.md",role="main",sha256=doc,version="演练版本 S1",
                         captions=["表1","表2","表3","表4","表5","式1","图1","表6"]),
                      dict(id="word",path="study.docx",role="edition",sha256=word,compare="paper",version="演练版本 S1"),
                      dict(id="figure",path="figure.svg",role="figure",sha256=sha(svg.encode()) if bad else fig),
                      dict(id="archive",path="archive.txt",role="source",sha256=src)]
    cfg["artifacts"]=[dict(id="export",path="estimates.csv",sha256=eh)]
    col=lambda unit:dict(unit=unit,numeric=True,required=True)
    cfg["datasets"]=[dict(id="units",path="units.csv",key=["id"],receipt="units.receipt.json",rows=4,missing=["NA"],
                    checks=[dict(id="adding",left="total",op="sum",parts=["route","packing"],digits=2)],
                    columns=dict(route=col("yuan"),packing=col("yuan"),total=col("yuan"),price=col("yuan"),
                                 volume=dict(**col("count"),min=1),score=dict(unit="points",min=0,max=100),
                                 area=dict(required=True,levels=["east","west"]))),
                    dict(id="panel",path="panel.csv",key=["site","wave"],receipt="panel.receipt.json",rows=90,
                         columns=dict(km=col("km"),grade=dict(**col("grade"),min=1,max=3),minutes=col("min"))),
                    dict(id="hist",path="series.csv",key=["record"],receipt="series.receipt.json",rows=4,
                         checks=[dict(id="subset",left="timely",op="le",right="deliveries")],
                         columns=dict(year=col("year"),timely=dict(**col("count"),min=0,max=10),deliveries=col("count")))]
    cfg["samples"]=[dict(id="u",dataset="units",n=4),dict(id="scored",dataset="units",complete=["score"],n=3 if bad else 2),
                    dict(id="panel_all",dataset="panel",complete=["minutes","km","grade","site","wave"],n=90,fingerprint=fp),
                    dict(id="h24",dataset="hist",where={"year":"2024"},n=1),
                    dict(id="h25",dataset="hist",where={"year":"2025"},n=1)]
    cfg["bounds"]=[dict(id="scoreRange",sample="u",field="score",low=0,high=100)]
    cfg["breaks"]=[dict(id="change"+str(y),dataset="hist",field="year",at=y,doc="paper",anchor=anchor,
                       handling="unaddressed" if bad else "split") for y,anchor in [(2016,"历史序列在"),(2025,"登记规则在")]]
    cfg["metrics"]=[
       dict(id="count",op="count",sample="scored",unit="count",expected=2),
       dict(id="score",op="mean",sample="scored",field="score",unit="points",expected=50),
       dict(id="equal",op="ratio",sample="u",field="route",denom="total",scale=100,unit="percent",expected=94),
       dict(id="volume",op="ratio",sample="u",field="route",denom="total",weight="volume",scale=100,unit="percent",expected=161),
       dict(id="offset",op="ratio",sample="u",field="packing",denom="total",weight="volume",scale=100,unit="percent",expected=-61),
       dict(id="net",op="ratio",sample="u",field="total",denom="total",weight="volume",scale=100,unit="percent",expected=100),
       dict(id="price",op="mean",sample="u",field="price",unit="yuan",expected=20),
       dict(id="weighted",op="mean",sample="u",field="price",weight="volume",unit="yuan",expected=25),
       dict(id="west",op="contribution",sample="u",field="price",weight="volume",where={"area":"west"},unit="yuan",expected=11.25),
       dict(id="east",op="contribution",sample="u",field="price",weight="volume",where={"area":"east"},unit="yuan",expected=13.75),
       dict(id="areas",op="group_mean",sample="u",field="price",group="area",unit="yuan",expected=23.33,digits=2),
       dict(id="r24",op="ratio",sample="h24",field="timely",denom="deliveries",unit="fraction",expected=.6),
       dict(id="r25",op="ratio",sample="h25",field="timely",denom="deliveries",unit="fraction",expected=.8)]
    cfg["identities"]=[dict(id="decomposition",total="net",parts=["volume","equal" if bad else "offset"]),
                       dict(id="mean",total="weighted",parts=["west","east"])]
    cfg["models"]=[dict(id=m,sample="panel_all",y="minutes",x=["km","grade"],term=k,vce="cluster",cluster="site",
                        fe=["wave"],report="estimates.csv",digits=8) for m,k in [("distance","km"),("service","grade")]]
    cfg["families"]=[dict(id="main",members=["distance","service"],method="holm")]
    def bind(k,anchor,metric,suffix,doc="paper",**opts):
        return dict(id=k,anchor=anchor,metric=metric,suffix=suffix,doc=doc,**opts)
    cfg["bindings"]=[bind("observed","有评分的网点为","count","家"),bind("score","观测均值为","score","分"),
        bind("base","等权路径分项比为","equal","%"),bind("weight","件数加权分项比为","volume","%"),
        bind("legend","按件数","volume","%","figure"),bind("left","网点等权","equal","%","figure"),
        bind("word","等权路径分项比为","equal","%","word"),
        bind("table6","四店原均价为","price","元",**{"as":"contribution" if bad else "mean"}),
        bind("regions","再对两区等权，结果为","areas","元",digits=2),
        dict(id="km",doc="paper",anchor="距离系数为",model="distance",column="coef",digits=3)]
    cfg["bindings"]+=[
        dict(id="wordObserved",doc="word",cell="T2R2C3",metric="count",digits=0),
        dict(id="wordBeta",doc="word",cell="T3R2C2",model="distance",column="coef",digits=3),
        dict(id="wordSe",doc="word",cell="T3R2C3",model="distance",column="se",digits=3),
        dict(id="wordN",doc="word",cell="T3R2C4",model="distance",column="n",digits=0),
        dict(id="wordRaw",doc="word",cell="T6R2C2",metric="price",suffix="元",digits=0),
        dict(id="wordComponent",doc="word",cell="T6R2C4",metric="west",suffix="元",digits=2),
        dict(id="sourceExact",doc="archive",page=2,anchor="期登记值",value=18.446,digits=3,suffix="元"),
        dict(id="sourcePrinted",doc="archive",page=3,anchor="期刊载值",value=18.45,digits=2,suffix="元"),
        dict(id="paperPrinted",doc="paper",anchor="归档价",value=18.45,digits=2,suffix="元")]
    if not bad:
        cfg["bindings"]+=[bind("west","西区对加权均价的贡献为","west","元",**{"as":"contribution"}),
                          bind("weighted","按件数加权均价为","weighted","元",**{"as":"weighted_mean"})]
    cfg["citations"]=[dict(id="archive",doc="paper",anchor="[甲]",receipt="archive.receipt.json",**synthetic),
                      dict(id="metadata",doc="paper",anchor="[乙]",receipt="metadata.receipt.json",**pub)]
    cfg["claims"]=[
        dict(id="origin",doc="paper",anchor="归档价",citation="archive",source_doc="archive",page=2 if bad else 3,
             table="附表 A6",note="编印方未独立估计",kind="independent" if bad else "reported"),
        dict(id="route",doc="paper",anchor="分项占比",metric="volume",kind="causal" if bad else "accounting",design="descriptive"),
        dict(id="public",doc="paper",anchor="[乙]",citation="metadata",kind="bibliographic")]
    if bad:
        cfg["citations"].append(dict(id="asa",doc="paper",anchor="[丙]",**asa))
        cfg["claims"]+=[dict(id="predict",doc="paper",anchor="两次读数",kind="forecast",same_series=True,original=18.446,printed=18.45,decimals=2),
            dict(id="direction",doc="paper",anchor="缺失记录会",kind="bias_up",bound="scoreRange"),
            dict(id="equality",doc="paper",anchor="服务等级没有",kind="no_difference",model="service"),
            dict(id="index",doc="paper",anchor="书目乙能",kind="fact",citation="metadata")]
    dump("project.json",cfg)

if __name__=="__main__":
    base=Path(sys.argv[1])
    build(base/"clean",False)
    build(base/"issues",True)
