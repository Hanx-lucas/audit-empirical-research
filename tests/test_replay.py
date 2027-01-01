"""Replay the synthetic DOCX and CSV using a reviewer mapping saved AFTER the dialogue."""
from fractions import Fraction as Q
from pathlib import Path
import csv
import json
import sys
import unittest
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from smoke import call,snapshot
from test_intake import intake

class ReviewReplay(unittest.TestCase):
    def test_two_attachments_into_intake_then_reviewer_decisions(self):
        folder=HERE.parent/"examples"/"upload"
        before=snapshot(folder)
        self.assertEqual(set(before),{"返工率研究短稿（合成）.docx","维修批次（合成）.csv"})
        doc=folder/"返工率研究短稿（合成）.docx"
        data=folder/"维修批次（合成）.csv"
        intro=intake([doc,data])
        self.assertEqual(len(intro["files"]),2)
        self.assertFalse(intro["draft"].get("metrics"))
        # This represents a recorded decision, not an automatic semantic inference.
        plan=HERE/"replay"/"review.json"
        mapping=json.loads(plan.read_text(encoding="utf-8"))
        for key in ("documents","datasets"):
            self.assertEqual(len(mapping[key]),1)
            self.assertTrue(intro["draft"][key][0].items() <= mapping[key][0].items())
        call("validate",plan,0,"--root",folder)
        report=call("audit",plan,1,"--root",folder)
        self.assertTrue(report["incomplete"])
        self.assertEqual(report["priorities"],{"P0":4,"P1":2,"P2":0})
        self.assertEqual(report["counts"]["error"],0)
        self.assertCountEqual([(e["state"],e["code"]) for e in report["entries"] if e["priority"]],
            [("fail","R.BINDING")]*3+[("review","S.CAUSAL"),("review","S.MISSING_DIRECTION"),
                                       ("unverified","D.PROVENANCE")])
        with data.open(encoding="utf-8-sig",newline="") as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len({r["batch_id"] for r in rows}),6)
        exact={}
        for group in ("A","B","All"):
            chosen=[r for r in rows if group=="All" or r["team"]==group]
            n=sum(int(r["processed"]) for r in chosen)
            m=sum(int(r["reworked"]) for r in chosen)
            scores=[Q(r["score"]) for r in chosen if r["score"]]
            vals=dict(Done=n,Back=m,Rate=100*Q(m,n),Fraction=Q(m,n),N=len(chosen),
                      Scored=len(scores),Mean=sum(scores)/len(scores))
            exact.update({group+k:v for k,v in vals.items()})
        rates=[Q(int(r["reworked"]),int(r["processed"])) for r in rows]
        equal=sum(rates)/len(rates)
        exact.update(BminusA=exact["BRate"]-exact["ARate"],BrelativeA=100*(exact["BRate"]/exact["ARate"]-1),
                     EqualBatchFraction=equal,EqualBatchRate=100*equal,EqualMinusPooled=100*equal-exact["AllRate"])
        self.assertEqual((equal,exact["AllFraction"],exact["EqualMinusPooled"]),(Q(17,120),Q(19,150),Q(3,2)))
        self.assertEqual(len(exact),26)
        self.assertEqual(set(exact),set(report["metrics"]))
        for k,val in exact.items():
            self.assertAlmostEqual(float(val),report["metrics"][k]["value"],places=10,msg=k)
        nums=report["bindings"]
        self.assertEqual((len(nums),sum(b["id"].startswith("table") for b in nums)),(22,15))
        conflicts={b["id"] for b in nums if abs(Q(str(b["value"]))-exact[b["ref"]])>Q(1,2*10**b["digits"])}
        self.assertEqual(conflicts,{"bodyAllRate","bodyBrelativeA","bodyAllScored"})
        self.assertEqual(snapshot(folder),before)
        print("upload=3, validate=0, audit=1 | DOCX + CSV | 26 exact metrics, 22 readings, 3 conflicts")

if __name__=="__main__":
    unittest.main()
