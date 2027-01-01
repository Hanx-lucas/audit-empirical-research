"""Restricted SpreadsheetML reader. Only raw, visible, single-sheet rectangular data."""
from __future__ import annotations
from io import BytesIO
import re
import zipfile
from core import MAX_BYTES, Invalid, Unsupported, require, number
from readers import tag, xml

def child(node,kind,required=False):
    nodes=[n for n in node if tag(n)==kind]
    require(len(nodes)<=1 and (nodes or not required), f"XLSX 缺少或重复 {kind}")
    return nodes[0] if nodes else None

def plain_string(node):
    pieces=[]
    for n in node:
        if tag(n)=="t":
            pieces.append(n.text or "")
        elif tag(n)=="r":
            pieces.append(child(n,"t",True).text or "")
        elif tag(n) not in {"rPh","phoneticPr","extLst"}:
            raise Unsupported("不支持此 XLSX 文本结构")
    result="".join(pieces).strip()
    if re.search(r"_x[0-9a-fA-F]{4}_",result):
        raise Unsupported("XLSX 存在需核对的转义文本")
    return result

def read_cell(node,strings,styled):
    fmt=node.get("t","n")
    pos=node.get("r","?")
    if child(node,"f") is not None:
        raise Unsupported(f"{pos} 含公式。不会执行公式，也不使用可能过期的缓存")
    val=child(node,"v")
    inline=child(node,"is")
    if fmt=="inlineStr":
        require(val is None, f"{pos} 内联文本同时给出其他值")
        return plain_string(inline) if inline is not None else ""
    require(inline is None, f"{pos} 文本类型与内容冲突")
    text=(val.text or "").strip() if val is not None else ""
    if not text:
        return ""
    if fmt=="s":
        require(text.isdecimal() and int(text)<len(strings), f"{pos} 共享文本索引无效")
        return strings[int(text)]
    if fmt=="n":
        number(text)
        if node.get("s","0")!="0" and len(styled)<5:
            styled.append(pos)
        return text
    if fmt=="b" and text in {"0","1"}:
        return "TRUE" if text=="1" else "FALSE"
    if fmt=="d":
        return text
    raise Unsupported(f"{pos} 不支持的值类型 {fmt}，请检查错误值及公式")

def column_index(pos,row):
    m=re.fullmatch(r"([A-Z]{1,3})([1-9]\d{0,6})",pos)
    require(m and int(m[2])==row,f"XLSX 单元格行号不一致 {pos}")
    k=0
    for letter in m[1]:
        k=k*26+ord(letter)-64
    require(k<=16384,"XLSX 列号越界")
    return k-1

def workbook(raw):
    with zipfile.ZipFile(BytesIO(raw)) as z:
        if len(z.infolist())>3000 or sum(i.file_size for i in z.infolist())>MAX_BYTES:
            raise Unsupported("XLSX 解压体积或部件数超过上限")
        names=z.namelist()
        require(len(names)==len(set(s.casefold() for s in names)),"XLSX 含同名部件")
        if any(any(t in s.casefold() for t in ("vbaproject","externallinks/","embeddings/","macrosheets/"))
               for s in names):
            raise Unsupported("仅接收不含宏、嵌入对象或外接工作簿的 XLSX 表格")
        def part(name):
            if name not in names:
                raise Invalid("XLSX 缺少 "+name)
            return xml(z.read(name))
        book=part("xl/workbook.xml")
        require(tag(book)=="workbook","XLSX 工作簿无效")
        sheets=[n for n in child(book,"sheets",True) if tag(n)=="sheet"]
        if len(sheets)!=1 or sheets[0].get("state","visible")!="visible":
            raise Unsupported("只支持一个可见工作表，不会自行挑选多表文件中的第一张")
        sheet=sheets[0]
        rel_id=[v for k,v in sheet.attrib.items() if k.rsplit("}",1)[-1]=="id"]
        require(len(rel_id)==1,"XLSX 工作表关系标识有误")
        rels=part("xl/_rels/workbook.xml.rels")
        matches=[n for n in rels if n.get("Id")==rel_id[0]]
        require(len(matches)==1 and matches[0].get("Type","").endswith("/worksheet"),
                "XLSX 未找到普通工作表关系")
        rel=matches[0]
        target=rel.get("Target","")
        if rel.get("TargetMode","Internal")!="Internal" or not re.fullmatch(r"(?:/xl/)?worksheets/sheet[1-9]\d*\.xml",target):
            raise Unsupported("仅支持工作簿内的常规工作表路径")
        root=part(target[1:] if target.startswith("/") else "xl/"+target)
        require(tag(root)=="worksheet","XLSX 工作表无效")
        strings=[]
        if "xl/sharedStrings.xml" in names:
            strings=[plain_string(n) for n in part("xl/sharedStrings.xml") if tag(n)=="si"]
    if any(tag(n) in {"mergeCell","f","calculatedColumnFormula","arrayFormula"} or
           (tag(n) in {"row","col"} and n.get("hidden","0") not in ("0","false")) or
           (tag(n)=="sheetFormatPr" and n.get("zeroHeight","0") not in ("0","false"))
           for n in root.iter()):
        raise Unsupported("工作表存在公式、合并单元格或隐藏行列。请核对原件并使用获准的静态明细")
    data=child(root,"sheetData",True)
    cols=[]
    rows=[]
    styled=[]
    for i,row in enumerate(data,1):
        if tag(row)!="row" or row.get("r")!=str(i):
            raise Unsupported("XLSX 需要从第 1 行开始、连续且有显式行号的数据")
        if i>1048576 or (i-1)*len(cols)>3000000:
            raise Unsupported("表格超过行数或 300 万单元格上限")
        parsed={}
        for c in row:
            if tag(c)!="c":
                raise Unsupported("XLSX 数据行含非常规元素")
            j=column_index(c.get("r",""),i)
            require(j not in parsed,"XLSX 重复单元格")
            require(i==1 or j<len(cols),"XLSX 表头与数据列数不一致")
            parsed[j]=read_cell(c,strings,styled)
        if not any(parsed.values()):
            raise Unsupported(f"第 {i} 行全空，请确认实际数据区域")
        if i==1:
            cols=[parsed.get(j,"") for j in range(max(parsed)+1)]
            require(all(cols) and len(cols)==len(set(cols)),"XLSX 需要从 A1 起的非空唯一表头")
        else:
            rows.append((i-1,{k:parsed.get(j,"") for j,k in enumerate(cols)}))
    require(cols,"XLSX 工作表为空")
    return cols,rows,sheet.get("name",""),styled
