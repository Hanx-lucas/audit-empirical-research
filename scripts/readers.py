"""Offline, explicit file readers. No shell commands, macros, pickle or network."""
from __future__ import annotations
import csv
from dataclasses import dataclass
from io import BytesIO, StringIO
from pathlib import Path
import xml.etree.ElementTree as ET
import zipfile
from core import Invalid, Unavailable, Unsupported, require, MAX_BYTES, digest, stat_read

@dataclass(frozen=True)
class Line:
    loc: str
    text: str
    page: int | None = None

@dataclass
class Table:
    path: str
    cols: list
    rows: list
    missing: set
    key: list
    units: dict

    def need(self, fields):
        absent = sorted(set(fields)-set(self.cols))
        if absent:
            raise Unavailable(f"{self.path} 缺列 {', '.join(absent)}")

    def where(self, i, col=""):
        return f"{self.path}:记录{i}" + (f"/{col}" if col else "")

    def valid(self, val):
        return val not in self.missing

    def matches(self, row, selectors):
        return all(self.valid(row[k]) and row[k]==v for k,v in selectors.items())

def xml(raw):
    if len(raw) > 16*1024*1024:
        raise Unsupported("单个 XML 部件超过 16 MiB")
    # Accept standard UTF-8 OOXML, never evaluate DTDs or load linked content.
    val = raw.decode("utf-8-sig")
    if "\x00" in val or "<!DOCTYPE" in val.upper() or "<!ENTITY" in val.upper():
        raise Unsupported("仅处理无 DTD、无实体声明的 UTF-8 XML")
    return ET.fromstring(val)

def tag(node):
    return node.tag.rsplit("}",1)[-1]

def text_nodes(node):
    parts = []
    for sub in node.iter():
        if tag(sub) == "t":
            parts.append(sub.text or "")
        elif tag(sub) in {"tab","br","cr"}:
            parts.append(" ")
    return "".join(parts)

def docx_lines(path, raw):
    result = []
    with zipfile.ZipFile(BytesIO(raw)) as z:
        if len(z.infolist())>3000 or sum(i.file_size for i in z.infolist())>MAX_BYTES:
            raise Unsupported("DOCX 解压体积或部件数超过上限")
        if len(z.namelist())!=len(set(z.namelist())):
            raise Invalid("DOCX 含同名部件")
        if "word/document.xml" not in z.namelist():
            raise Invalid("DOCX 缺少 word/document.xml")
        root = xml(z.read("word/document.xml"))
        body = next((x for x in root if tag(x)=="body"),None)
        if body is None:
            raise Invalid("DOCX 无正文")
        p = t = 0
        for item in body:
            if tag(item)=="p":
                p+=1
                result.append(Line(f"{path}:段{p}",text_nodes(item)))
            if tag(item)=="tbl":
                t+=1
                for i,row in enumerate((x for x in item if tag(x)=="tr"),1):
                    for j,cell in enumerate((x for x in row if tag(x)=="tc"),1):
                        result.append(Line(f"{path}:T{t}R{i}C{j}",text_nodes(cell)))
        for label,stem in (("脚注","footnote"),("尾注","endnote")):
            file = "word/"+stem+"s.xml"
            if file not in z.namelist():
                continue
            for child in xml(z.read(file)):
                attrs = {k.rsplit("}",1)[-1]:v for k,v in child.attrib.items()}
                if "type" in attrs and attrs["type"] != "normal":
                    continue
                result.append(Line(f"{path}:{label}{attrs.get('id','?')}",text_nodes(child)))
    return result

def read_document(a, d):
    path = d["path"]
    raw = a.read(path, d.get("sha256"))
    ext = Path(path).suffix.lower()
    result = []
    if ext in (".txt",".md",".markdown"):
        text = raw.decode("utf-8-sig")
        if "\x00" in text:
            raise Invalid("文本包含 NUL，请确认编码")
        pages = text.split("\f")
        for i, page in enumerate(pages,1):
            prefix = f"{path}:p{i}" if len(pages)>1 else path
            result.extend(Line(f"{prefix}:L{j}",s,i) for j,s in enumerate(page.splitlines(),1))
        a.readers[path]="UTF-8"
    elif ext==".docx":
        result = docx_lines(path, raw)
        a.readers[path]="OOXML"
        a.notes.append(f"{path} 按正文段、表格原始行列与注号定位。页码、合并单元格、修订、公式及浮动对象需看原件。")
    elif ext==".pdf":
        import pypdf
        pdf = pypdf.PdfReader(BytesIO(raw))
        if pdf.is_encrypted:
            raise Unavailable("PDF 加密，请提供有权使用的明文导出件")
        if len(pdf.pages)>500:
            raise Unsupported("PDF 超过 500 页")
        a.readers[path]="pypdf "+pypdf.__version__
        a.notes.append(f"{path} 使用 PDF 物理页和抽取行。未做 OCR、渲染比对或视觉审校。")
        for i,page in enumerate(pdf.pages,1):
            text = page.extract_text() or ""
            if not text.strip():
                a.gap("input","I.PDF_PAGE",f"{path}:p{i}",Unavailable("该页无可提取文本，可能为空白或扫描件"))
            result.extend(Line(f"{path}:p{i}:L{j}",s,i) for j,s in enumerate(text.splitlines(),1))
    elif ext==".svg":
        root = xml(raw)
        require(tag(root)=="svg",f"{path} 非 SVG 根节点")
        result = [Line(f"{path}:text{i}", "".join(el.itertext()))
                  for i,el in enumerate((e for e in root.iter() if tag(e)=="text"),1)]
        a.readers[path]="SVG text"
        a.notes.append(f"{path} 仅比较 SVG 文本标签，图形、隐藏层、坐标轴和比例尺需看渲染图。")
    else:
        raise Unsupported("仅支持 TXT、Markdown、DOCX、文本 PDF 及 SVG 标签。其他文件可登记为 artifacts")
    if not any(line.text.strip() for line in result):
        raise Unavailable("没有可读文本")
    return result

def read_csv(raw):
    src = raw.decode("utf-8-sig")
    if "\x00" in src:
        raise Invalid("CSV 含 NUL 字符")
    rows = csv.reader(StringIO(src,newline=""),strict=True)
    cols = [s.strip() for s in next(rows,[])]
    require(cols and all(cols) and len(cols)==len(set(cols)),"CSV 缺少表头，或有空列名、重复列名")
    result = []
    for i,row in enumerate(rows,1):
        require(len(row)==len(cols),f"记录{i} 的列数为 {len(row)}，表头为 {len(cols)}")
        if i*len(cols)>3000000:
            raise Unsupported("表格超过 300 万个单元格，请先作可追溯子集")
        result.append((i,dict(zip(cols,(v.strip() for v in row)))))
    return cols,result

def read_table(a,d):
    path = d["path"]
    ext = Path(path).suffix.lower()
    raw = a.read(path,d.get("sha256"))
    if ext==".csv":
        cols,rows = read_csv(raw)
        a.readers[path]="CSV UTF-8"
    elif ext==".xlsx":
        from sheet import workbook
        cols,rows,sheet_name,styled=workbook(raw)
        a.readers[path]="SpreadsheetML / "+sheet_name
        a.notes.append(f"{path} 明细表「{sheet_name}」，记录号加 1 为表内行号。只取底层值，日期序号、补零和百分比显示需对照原工作簿。")
        if styled and a.mode!="validate":
            a.gap("input","I.XLSX_FORMAT",path,Unavailable(
                "存在带格式的数字，例如 "+", ".join(styled)+"。已取得原始数字，尚未核对其显示单位、日期和编码。"))
    elif ext in (".dta",".rds"):
        if ext==".dta":
            import pandas as pd
            frame = pd.read_stata(BytesIO(raw),convert_dates=False,convert_categoricals=False,
                                  convert_missing=False,compression=None)
            a.readers[path]="pandas "+pd.__version__
            a.notes.append(f"{path} 保留日期和分类的底层数值，扩展缺失合为普通缺失。人工复核标签、编码和时间原点。")
        else:
            import pyreadr
            import pandas as pd
            local = a.root/path
            data = pyreadr.read_r(str(local))
            if digest(stat_read(local)[0])!=digest(raw):
                raise Unavailable("RDS 读取期间文件变化")
            if len(data)!=1 or not isinstance(next(iter(data.values())),pd.DataFrame):
                raise Unsupported("RDS 只支持 pyreadr 可读取的单张扁平 data.frame")
            frame = next(iter(data.values()))
            a.readers[path]="pyreadr "+pyreadr.__version__
            a.notes.append(f"{path} 只比较单表的显示值。行名、因子、日期与时区等属性请对照 R 导出记录。")
        if frame.size>3000000:
            raise Unsupported("表格超过 300 万个单元格")
        cols = [str(c).strip() for c in frame.columns]
        require(cols and all(cols) and len(set(cols))==len(cols),"表头缺失、为空或重复")
        def cell(v):
            if pd.isna(v):
                return ""
            if isinstance(v,float) and v.is_integer():
                return str(int(v))
            return str(v).strip()
        rows = [(i,dict(zip(cols,map(cell,row)))) for i,row in enumerate(frame.itertuples(index=False,name=None),1)]
    else:
        raise Unsupported("数据支持 CSV、单张静态 XLSX、DTA 或单表 RDS")
    return Table(path,cols,rows,{"",*d.get("missing",[])},d.get("key",[]),
                 {k:v.get("unit") for k,v in d.get("columns",{}).items()})

def anchor(a, doc, text, page=None):
    if doc not in a.docs:
        raise Unavailable(f"文档 {doc} 不可读或未列入本次检查")
    matches = [l for l in a.docs[doc] if (page is None or l.page==page) and text in l.text]
    n = sum(l.text.count(text) for l in matches)
    if n!=1:
        where = "，".join(m.loc for m in matches[:3])
        raise Unavailable(f"{doc} 的锚点「{text[:65]}」命中 {n} 次，需唯一定位 {where}")
    return matches[0]
