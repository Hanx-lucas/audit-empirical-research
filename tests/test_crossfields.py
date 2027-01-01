import csv
import json
import sys
import tempfile
from pathlib import Path
import unittest

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT),str(ROOT.parent/"scripts")]
from smoke import call
from crossfields import time_values
from contract import validate
from core import Invalid

class CrossFields(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.d=dict(id="data",path="numbers.csv",key=["id"],checks=[])
        self.cfg=dict(title="时点和逐行分母",schema=1,datasets=[self.d])

    def run_data(self,rows,want,fields=("id","x","y")):
        with (self.base/"numbers.csv").open("w",encoding="utf-8",newline="") as out:
            csv.writer(out).writerows([fields,*rows])
        (self.base/"project.json").write_text(json.dumps(self.cfg),encoding="utf-8")
        return [e for e in call("audit",self.base,want,"--rules","data")["entries"]
                if e["code"].startswith("D.ROW_")]

    def test_order_and_offsets(self):
        first,second=time_values("2025-01-08T09:30:00+08:00","2025-01-08T01:30:00Z")
        self.assertEqual(first,second)
        self.d["checks"]=[dict(id="known",left="x",op="before",right="y")]
        data=[(1,"2025-01-08T09:30:00+08:00","2025-01-08T01:31Z"),
              (2,"2025-01-08T09:30:00+08:00","2025-01-08T01:30Z"),
              (3,"2025-01-08","2025-01-07"),(4,"2025-01-08","2025-01-09")]
        e=self.run_data(data,1)[0]
        self.assertEqual((e["code"],e["location"],e["facts"]["violations"]),("D.ROW_TIME","numbers.csv:记录2/x",2))
        self.d["checks"][0]["op"]="by"
        self.assertEqual(self.run_data(data,1)[0]["facts"]["violations"],1)
        self.assertEqual(self.run_data(data[:2],3)[0]["state"],"pass") # unverified provenance

    def test_unknown_instant_never_defaults_to_midnight(self):
        for s in ["2025-01-01","2025-01-01T01:00","2025-01-01T01:00-00:00","2025-01-01T01:00+01:80",
                  "2025-02-30T00:00+08:00","not a date"]:
            with self.assertRaises(ValueError):
                time_values(s,"2025-01-01T00:00Z")
        self.d["checks"]=[dict(id="known",left="x",op="by",right="y")]
        out=self.run_data([(1,"2025-01-02","2025-01-01"),(2,"",""),(3,"2025-01-01","2025-01-01T00:00Z")],1)
        self.assertEqual([e["state"] for e in out],["unverified","fail"])
        self.assertEqual(out[1]["facts"]["unknown"],2)
        self.assertEqual(len(self.run_data([(1,"x","y")],3)),1)

    def test_moving_denominators_and_cancellation(self):
        self.d["checks"]=[dict(id="quota",left="x",op="le",right="y"),
                          dict(id="add",left="y",op="sum",parts=["x","z"],digits=2)]
        # Totals reconcile across the file while two individual rows disagree.
        rows=[(1,8,6,0),(2,2,12,8),(3,0.1,0.3,0.2)]
        out=self.run_data(rows,1,("id","x","y","z"))
        self.assertEqual([e["facts"]["violations"] for e in out],[1,2])
        self.assertTrue(all(e["facts"]["compared"]==3 for e in out))

    def test_units_and_missing_field(self):
        self.d["columns"]={"x":{"unit":"percent"},"y":{"unit":"fraction"}}
        self.d["checks"]=[dict(id="pair",left="x",op="lt",right="y")]
        out=self.run_data([(1,"50",".7")],3)
        self.assertEqual(out[0]["state"],"unverified")
        self.d["checks"][0]["right"]="z"
        self.run_data([(1,"50",".7")],3)
        call("validate",self.base,2)

    def test_invalid_check_is_rejected(self):
        for d in [dict(id="bad",left="x",op="le",right="x"),dict(id="bad",left="x",op="le"),
                  dict(id="bad",left="x",op="sum",parts=["x","z"]),
                  dict(id="bad",left="y",op="sum",parts=["x","x"]),
                  dict(id="bad",left="x",op="before",right="y",digits=0)]:
            self.d["checks"]=[d]
            with self.assertRaises(Invalid):
                validate(self.cfg)
