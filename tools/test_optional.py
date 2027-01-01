"""Additional interoperability checks. No installation or network calls."""
import importlib.util
from pathlib import Path
import math
import json
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"tests")]
from smoke import call
from regression import fit,p_t,critical
from readers import Table
from core import Ledger
from readers import read_table

def present(*names):
    return all(importlib.util.find_spec(p) for p in names)

class Interoperability(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    @unittest.skipUnless(present("openpyxl"),"openpyxl unavailable")
    def test_xlsx_inline_real_workbook(self):
        import openpyxl
        wb=openpyxl.Workbook()
        ws=wb.active
        ws.title="维修"
        ws.append(["id","完成","比率"])
        ws.append(["001",400,.25])
        ws["C2"].number_format="0.00%"
        ws.append(["002",40,None])
        file=self.root/"workbook.xlsx"
        wb.save(file)
        t=read_table(Ledger(self.root,"sheet",{"title":"demo"},("data",)),dict(path=file.name))
        self.assertEqual(t.rows[0][1],{"id":"001","完成":"400","比率":"0.25"})
        self.assertEqual(t.rows[1][1]["比率"],"")
        wb.create_sheet(title="其他")
        wb.save(file)
        report=call("inspect",file,3,site=False)
        self.assertTrue(report["counts"]["not_implemented"])
        wb.close()

    @unittest.skipUnless(present("xlsxwriter"),"xlsxwriter unavailable")
    def test_xlsx_real_shared_strings(self):
        import xlsxwriter
        p=self.root/"shared.xlsx"
        with xlsxwriter.Workbook(p) as wb:
            ws=wb.add_worksheet("订单")
            ws.write_row(0,0,["id","x"])
            ws.write_row(1,0,["0101",5])
        r=call("inspect",p,3,"--key","id",site=False)
        self.assertEqual(r["readers"][p.name],"SpreadsheetML / 订单")
        self.assertEqual(r["counts"]["unverified"],1)
        self.assertFalse(r["counts"]["error"])

    @unittest.skipUnless(present("pandas"),"pandas unavailable")
    def test_stata_numeric_and_missing(self):
        import pandas as pd
        p=self.root/"panel.dta"
        frame=pd.DataFrame({"site":["01","02","03"],"wave":[1,1,1],"x":[1.25,None,3.75]})
        frame.to_stata(p,write_index=False,version=118,value_labels={"wave":{1:"First"}})
        r=call("inspect",p,3,"--key","site",site=True)
        self.assertEqual(r["counts"]["unverified"],1)
        self.assertEqual(next(e for e in r["entries"] if e["code"]=="D.PROFILE")["facts"]["missing_counts"]["x"],1)
        ctx=Ledger(self.root,"panel.dta",{"title":"demo"},("data",))
        t=read_table(ctx,dict(path="panel.dta"))
        self.assertEqual(t.rows[0][1],{"site":"01","wave":"1","x":"1.25"})
        self.assertEqual(t.rows[1][1]["x"],"")

    @unittest.skipUnless(present("pyreadr","pandas"),"pyreadr unavailable, no RDS round trip")
    def test_rds_flat_round_trip(self):
        import pandas as pd
        import pyreadr
        p=self.root/"panel.rds"
        pyreadr.write_rds(str(p),pd.DataFrame(dict(id=["01","02"],value=[7.,8.])))
        a=Ledger(self.root,"panel.rds",{"title":"demo"},("data",))
        t=read_table(a,dict(path="panel.rds"))
        self.assertEqual(t.rows[1][1]["value"],"8")

    @unittest.skipUnless(present("pypdf","reportlab"),"PDF dependencies unavailable")
    def test_pdf_text_page_and_blank_page(self):
        from reportlab.pdfgen.canvas import Canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        p=self.root/"paper.pdf"
        c=Canvas(str(p))
        for s in ("演练版本 QA-2","图1 均价为 54 元"):
            c.setFont("STSong-Light",12)
            c.drawString(50,750,s)
            c.showPage()
        c.save()
        md=self.root/"paper.md"
        md.write_text("# 演练版本 QA-2\n图1 均价为 54 元\n",encoding="utf-8")
        data=dict(schema=1,title="对照",documents=[dict(id="ref",path="paper.md",role="main"),
                   dict(id="pdf",path="paper.pdf",role="edition",compare="ref",captions=["图1"])],
                  bindings=[dict(id="price",doc="pdf",anchor="均价为",page=2,value=54,suffix="元")])
        (self.root/"project.json").write_text(json.dumps(data),encoding="utf-8")
        r=call("audit",self.root,0,"--rules","version",site=True)
        self.assertEqual(r["captions"][-1]["location"],"paper.pdf:p2:L1")
        r=call("audit",self.root,0,"--rules","results",site=True)
        self.assertEqual(r["bindings"][0]["value"],54)
        self.assertEqual(r["bindings"][0]["location"],"paper.pdf:p2:L1")
        c=Canvas(str(self.root/"empty.pdf"))
        c.showPage()
        c.save()
        r=call("inspect",self.root/"empty.pdf",3,site=True)
        self.assertTrue(any(e["code"]=="I.PDF_PAGE" for e in r["entries"]))

    @unittest.skipUnless(present("pypdf","reportlab"),"PDF dependencies unavailable")
    def test_pdf_output(self):
        from pypdf import PdfReader
        p=self.root/"out"
        r=call("audit",ROOT/"tests"/"examples"/"issues",1,"--out",p,"--pdf",site=True)
        pdf=PdfReader(p/"report.pdf")
        text="\n".join(page.extract_text() for page in pdf.pages)
        for e in r["entries"]:
            if e["priority"]:
                self.assertIn(e["id"],text)
        self.assertIn("输入清单",text)
        self.assertIn("末端配送研究",text)
        self.assertGreater(len(pdf.pages),3)

    @unittest.skipUnless(present("numpy","scipy"),"independent numerical libraries unavailable")
    def test_distribution_grid(self):
        from scipy.stats import t
        differences=[]
        for df in (1,2,3,5,10,29,80,500,5000,100000):
            for x in (0,.00001,.5,1,2,3,5,10):
                expected=t.sf(x,df)*2
                got=p_t(x,df)
                differences.append(abs(got-expected))
                self.assertTrue(math.isclose(expected,got,rel_tol=5e-9,abs_tol=5e-11), (df,x,expected,got))
            for level in (.8,.9,.95,.99,.999):
                ref=t.ppf(.5+.5*level,df)
                self.assertTrue(math.isclose(critical(level,df),ref,rel_tol=5e-9,abs_tol=5e-10))
        print("SciPy t-grid | 80 two-sided comparisons, 50 quantiles | max absolute p error",max(differences))

    @unittest.skipUnless(present("numpy","scipy"),"independent numerical libraries unavailable")
    def test_multiple_ols_specifications(self):
        import numpy as np
        from scipy.stats import t
        rng=np.random.default_rng(832)
        comparisons=0
        max_errors=[]
        for n in (40,120,240):
            group=np.arange(n)%10
            wave=np.arange(n)%4
            x1=rng.normal(size=n)
            x2=rng.normal(size=n)
            y=2+1.45*x1+.43*x2+wave+rng.normal(size=n)
            rows=[(i+1,dict(x=str(x1[i]),z=str(x2[i]),y=str(y[i]),cluster=str(group[i]),wave=str(wave[i]))) for i in range(n)]
            tab=Table("synthetic",list(rows[0][1]),rows,{""},[],{})
            for fe in ([],["wave"]):
                X=np.column_stack([np.ones(n),x1,x2]+([wave==1,wave==2,wave==3] if fe else []))
                k=X.shape[1]
                beta=np.linalg.lstsq(X,y,rcond=None)[0]
                u=y-X@beta
                bread=np.linalg.inv(X.T@X)
                for vce in ("classical","hc1","cluster"):
                    df=n-k
                    if vce=="classical":
                        cov=(u@u)/df*bread
                    if vce=="hc1":
                        cov=bread@X.T@np.diag(u*u)@X@bread*n/df
                    if vce=="cluster":
                        s=np.stack([X[group==j].T@u[group==j] for j in range(10)])
                        cov=bread@s.T@s@bread*(n-1)/df*10/9
                        df=9
                    for j,term in [(1,"x"),(2,"z")]:
                        spec=dict(y="y",x=["x","z"],term=term,fe=fe,vce=vce)
                        if vce=="cluster":
                            spec["cluster"]="cluster"
                        got=fit(tab,rows,spec)
                        se=np.sqrt(cov[j,j])
                        crit=t.ppf(.975,df)
                        expected=[beta[j],se,2*t.sf(abs(beta[j]/se),df),beta[j]-crit*se,beta[j]+crit*se]
                        obs=[got[f] for f in ["coef","se","p","low","high"]]
                        max_errors.append(np.max(np.abs(np.array(expected)-np.array(obs))))
                        np.testing.assert_allclose(obs,expected,atol=5e-10,rtol=5e-9)
                        comparisons+=1
        print("NumPy/SciPy |",comparisons,"specifications x 5 results | max absolute error",max(max_errors))

if __name__=="__main__":
    unittest.main(verbosity=2)
