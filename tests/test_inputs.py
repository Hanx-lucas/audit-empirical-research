from io import BytesIO
from pathlib import Path
import sys
import unittest
import zipfile
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from core import Invalid, Unsupported, strict_json
from contract import validate
from readers import docx_lines,read_csv,xml

class Readers(unittest.TestCase):
    def test_docx_locations(self):
        buf=BytesIO()
        with zipfile.ZipFile(buf,"w") as z:
            z.writestr("word/document.xml",'''<document><body>
            <p><r><t>合</t></r><r><t>并</t></r></p>
            <tbl><tr><tc><p><r><t>表头</t></r></p></tc><tc><p><r><t>32</t></r></p></tc></tr></tbl>
            <p><r><t>结束</t></r></p></body></document>''')
            z.writestr("word/footnotes.xml",'''<footnotes><footnote type="separator" id="-1"/>
                       <footnote id="7"><p><r><t>查看底表</t></r></p></footnote></footnotes>''')
            z.writestr("word/endnotes.xml",'''<endnotes><endnote id="3"><p><r><t>尾注</t></r></p></endnote></endnotes>''')
        lines={l.loc:l.text for l in docx_lines("a.docx",buf.getvalue())}
        self.assertEqual(lines,{"a.docx:段1":"合并","a.docx:段2":"结束","a.docx:T1R1C1":"表头",
                                "a.docx:T1R1C2":"32","a.docx:脚注7":"查看底表","a.docx:尾注3":"尾注"})

    def test_dtd_out_of_scope(self):
        with self.assertRaises(Unsupported):
            xml(b"<!DOCTYPE test><svg/>")

    def test_csv_bom_multiline_and_leading_zero(self):
        cols,rows=read_csv('\ufeffid,note\n001,"one\ntwo"\n'.encode())
        self.assertEqual(cols,["id","note"])
        self.assertEqual(rows,[(1,{"id":"001","note":"one\ntwo"})])
        with self.assertRaises(Invalid):
            read_csv(b" a,a \n1,2\n")

    def test_invalid_contract_and_access(self):
        cfg={"title":"test","schema":1,"datasets":[{"id":"a","path":"a.csv"}]}
        for bad in (dict(columns={"v":{"required":1}}),dict(key=[]),dict(key=["v","v"]),
                    dict(rows=True),dict(missing=[None]),dict(sha256="abc")):
            with self.assertRaises(Invalid):
                validate(dict(cfg,datasets=[dict(cfg["datasets"][0],**bad)]))
        with self.assertRaises(Invalid):
            validate(dict(cfg,metrics=[dict(id="sum",unit="n",op="add",args=["sum","sum"])]))
        with self.assertRaises(Invalid):
            validate(dict(cfg,datasets=cfg["datasets"]*2))

    def test_identifiers(self):
        from sources import in_entry
        self.assertTrue(in_entry("doi","https://doi.org/10.1596/K8860","(10.1596/k8860)."))
        self.assertFalse(in_entry("doi","10.1596/K8860","10.1596/K8860.1"))
        self.assertFalse(in_entry("year","2016","20167"))
        self.assertTrue(in_entry("year","2016","（2016年）"))

    def test_strict_json(self):
        self.assertEqual(strict_json(b'\xef\xbb\xbf{"a":1}'),{"a":1})
        for raw in (b'{"n":NaN}',b'{"n":1e400}',b'{"a":{"a":1,"a":2}}'):
            with self.assertRaises(Invalid):
                strict_json(raw)
