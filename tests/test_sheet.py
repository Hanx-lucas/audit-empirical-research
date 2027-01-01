"""Offline, synthetic SpreadsheetML cells and independent ratio checks."""
from fractions import Fraction
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import sys
import unittest
import zipfile

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT),str(ROOT.parent/"scripts")]
from smoke import call, snapshot
from test_intake import intake
from core import Invalid, Unsupported, Undefined
from readers import Table
from sheet import workbook
from results import metric

HEAD='<row r="1"><c r="A1" t="inlineStr"><is><t>row_id</t></is></c><c r="B1" t="s"><v>0</v></c><c r="C1" t="s"><v>1</v></c></row>'
REC='<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2"><v>7</v></c><c r="C2"><v>3</v></c></row>'
REC2='<row r="3"><c r="A3" t="inlineStr"><is><t>002</t></is></c><c r="B3"><v>3</v></c></row>'
ONE='<sheet name="台账" sheetId="1" r:id="n"/>'
REL='<Relationship Id="n" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'

def make(rows=HEAD+REC,book=ONE,rel=REL,extra="",embedded=False):
    buf=BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("xl/workbook.xml",'<workbook xmlns:r="urn:rel"><sheets>'+book+'</sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels","<Relationships>"+rel+"</Relationships>")
        z.writestr("xl/worksheets/sheet1.xml","<worksheet>"+extra+"<sheetData>"+rows+"</sheetData></worksheet>")
        z.writestr("xl/sharedStrings.xml",'<sst><si><t>生产数</t></si><si><t>合格数</t></si><si><r><t>00</t></r><r><t>1</t></r></si></sst>')
        if embedded:
            z.writestr("xl/vbaProject.bin",b"placeholder")
    return buf.getvalue()

class Spreadsheets(unittest.TestCase):
    def test_shared_inline_sparse_and_zeros(self):
        cols,rows,name,styled=workbook(make(HEAD+REC+REC2))
        self.assertEqual(cols,["row_id","生产数","合格数"])
        self.assertEqual(rows,[(1,{"row_id":"001","生产数":"7","合格数":"3"}),
                               (2,{"row_id":"002","生产数":"3","合格数":""})])
        self.assertEqual((name,styled),("台账",[]))

    def test_never_choose_sheet_or_use_cached_formula(self):
        examples=[make(book=ONE+ONE),make(book=ONE.replace('name=', 'state="hidden" name=')),
                  make(HEAD+REC.replace('<v>7','<f>SUM(A1)</f><v>7')),make(HEAD+REC.replace('r="2"','r="2" hidden="1"')),
                  make(extra='<mergeCells><mergeCell ref="A1:A2"/></mergeCells>'),
                  make(extra='<cols><col hidden="1"/></cols>'),make(embedded=True),
                  make(rel=REL.replace('worksheets/sheet1.xml','https://example.invalid/file')),
                  make(rel=REL.replace('Target=', 'TargetMode="External" Target='))]
        for i,x in enumerate(examples):
            with self.subTest(case=i),self.assertRaises(Unsupported):
                workbook(x)

    def test_duplicate_coordinate_and_bad_shared_index(self):
        for frag in (REC.replace("C2","B2"),REC.replace("A2","A1"),REC.replace(">2<",">-1<")):
            with self.assertRaises(Invalid):
                workbook(make(HEAD+frag))

    def test_intake_validate_and_audit_without_dependencies(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            inp=root/"input"
            inp.mkdir()
            tab=inp/"ledger.xlsx"
            tab.write_bytes(make(HEAD+REC.replace('r="B2"','r="B2" s="2"')))
            before=snapshot(inp)
            intro=intake([tab])
            self.assertEqual(intro["intake"]["tables"]["f1"]["records"],1)
            self.assertTrue(any(e["code"]=="I.XLSX_FORMAT" for e in intro["entries"]))
            cfg=intro["draft"]
            cfg["datasets"][0]["key"]=["row_id"]
            cfg["samples"]=[dict(id="all",dataset="f1")]
            cfg["metrics"]=[dict(id="ok",op="ratio",field="合格数",denom="生产数",sample="all",unit="fraction")]
            manifest=root/"inside-review.json"
            manifest.write_text(json.dumps(cfg),encoding="utf-8")
            call("validate",manifest,0,"--root",inp)
            audit=call("audit",manifest,3,"--root",inp,"--rules","version,results")
            self.assertAlmostEqual(audit["metrics"]["ok"]["value"],3/7)
            self.assertEqual(snapshot(inp),before)
            tab.write_bytes(make(book=ONE+ONE))
            self.assertEqual(intake([tab])["counts"]["not_implemented"],1)

class RateAverages(unittest.TestCase):
    def calculate(self,op,xs,ns,weight=False,scale=100):
        rows=[(i,dict(x=str(x),n=str(n))) for i,(x,n) in enumerate(zip(xs,ns),1)]
        tab=Table("raw.csv",["x","n"],rows,{""},[],{})
        a=SimpleNamespace(samples={"raw":(tab,rows,None)})
        m=dict(op=op,field="x",denom="n",sample="raw",unit="percent",scale=scale)
        if weight:
            m["weight"]="n"
        return metric(a,m)[0]

    def test_rate_of_totals_versus_average_of_rates(self):
        xs=[4,2,12,4,2,14]
        ns=[80,20,100,40,10,50]
        total=Fraction(sum(xs),sum(ns))*100
        mean=sum(Fraction(x,n) for x,n in zip(xs,ns))*100/len(xs)
        self.assertAlmostEqual(self.calculate("ratio",xs,ns),float(total))
        self.assertAlmostEqual(self.calculate("mean_ratio",xs,ns),float(mean))
        self.assertAlmostEqual(self.calculate("mean_ratio",xs,ns,True),float(total))
        self.assertEqual((round(float(total),2),round(float(mean),2)),(12.67,14.17))

    def test_zero_individual_denominator_and_scale(self):
        self.assertAlmostEqual(self.calculate("ratio",[1,0],[2,0]),50)
        with self.assertRaises(Undefined):
            self.calculate("mean_ratio",[1,0],[2,0])
        with self.assertRaises(Undefined):
            self.calculate("mean_ratio",[1],[2],scale=1)

if __name__=="__main__":
    unittest.main()
