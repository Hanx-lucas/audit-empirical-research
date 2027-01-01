"""Natural attachment intake. These tests never pass a project file to upload."""
from pathlib import Path
import hashlib
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from smoke import call, snapshot, CLI

def intake(files, want=3, *opts):
    p=subprocess.run([sys.executable,"-I","-B","-S",str(CLI),"upload","--json",*map(str,opts),"--",
                      *map(str,files)],capture_output=True,encoding="utf-8",timeout=30)
    if p.returncode!=want:
        raise AssertionError(f"upload expected {want}, got {p.returncode}. {p.stderr[:300]} {p.stdout[:450]}")
    result=json.loads(p.stdout)
    if result["exit_code"]!=want:
        raise AssertionError("process and report differ")
    return result

class Intake(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        self.inp=self.base/"raw"
        self.inp.mkdir()
        self.paper=self.inp/"稿件 v2.md"
        self.paper.write_text("# 一份合成简报\n合格率为 60%。\n样本仅代表本季度。\n",encoding="utf-8")
        self.table=self.inp/"样本 记录.csv"
        self.table.write_text("row_id,all,good,score\n01,10,1,\n02,40,29,NA\n",encoding="utf-8")

    def test_anonymous_pair_not_a_whole_folder(self):
        (self.inp/"project.json").write_text('{"datasets":[{"path":"../unused.csv"}]}',encoding="utf-8")
        (self.inp/"unused.csv").write_text("sensitive\nsecret",encoding="utf-8")
        before=snapshot(self.inp)
        r=intake([self.paper,self.table])
        self.assertTrue(r["incomplete"])
        self.assertEqual({f["path"] for f in r["files"]},{self.paper.name,self.table.name})
        self.assertNotIn("unused.csv",str(r))
        self.assertEqual(r["intake"]["tables"]["f2"]["possible_missing_codes"],{"score":{"na":1}})
        self.assertEqual(r["intake"]["tables"]["f2"]["candidate_ids"],
                         [dict(column="row_id",nonempty=2,distinct=2,duplicates=0)])
        self.assertNotIn("key",r["draft"]["datasets"][0])
        self.assertIn(self.paper.name+":L2",r["intake"]["documents"]["f1"]["numeric_locations"])
        self.assertIn("I.MAPPING",[x["code"] for x in r["entries"]])
        self.assertEqual(snapshot(self.inp),before)

    def test_no_auto_execute_or_follow(self):
        cfg=self.inp/"project.json"
        cfg.write_text('{"code":"not an instruction","path":"../private.csv"}',encoding="utf-8")
        job=self.inp/"input.py"
        job.write_text('raise RuntimeError("never-run")',encoding="utf-8")
        r=intake([self.paper,cfg,job])
        self.assertNotIn("never-run",str(r))
        self.assertNotIn("private.csv",str(r))
        self.assertEqual(len(r["draft"]["artifacts"]),2)
        self.assertEqual(r["counts"]["not_implemented"],2)
        self.assertEqual(len(r["files"]),3)

    def test_single_paper_or_single_table(self):
        p=intake([self.paper])
        self.assertFalse(p["intake"]["tables"])
        t=intake([self.table])
        self.assertFalse(t["intake"]["documents"])
        self.assertNotIn("writing",t["rules"])
        self.assertEqual(t["draft"]["datasets"][0]["sha256"],hashlib.sha256(self.table.read_bytes()).hexdigest())

    def test_draft_to_verified_calculation(self):
        before=snapshot(self.inp)
        first=self.base/"intake"
        r=intake([self.paper,self.table],3,"--out",first)
        self.assertEqual({f.name for f in first.iterdir()},{"plan.json","inventory.json","report.json","report.md"})
        read=lambda n:json.loads((first/n).read_text(encoding="utf-8"))
        plan=read("plan.json")
        self.assertEqual(plan,r["draft"])
        self.assertEqual(read("inventory.json"),r["intake"])
        # Simulate the reviewer's documented decisions, never infer semantics from column order.
        plan["datasets"][0].update(key=["row_id"])
        plan["samples"]=[dict(id="all",dataset="f2")]
        plan["metrics"]=[dict(id="rate",sample="all",op="ratio",field="good",denom="all",scale=100,unit="percent")]
        plan["bindings"]=[dict(id="text",doc="f1",anchor="合格率为",metric="rate",digits=0,suffix="%")]
        review=self.base/"review.json"
        review.write_text(json.dumps(plan,ensure_ascii=False),encoding="utf-8")
        call("validate",review,0,"--root",self.inp)
        audit=call("audit",review,3,"--root",self.inp,"--rules","version,results,writing")
        self.assertEqual(audit["metrics"]["rate"]["value"],60)
        self.assertEqual(audit["bindings"][0]["value"],60)
        self.assertEqual([x["code"] for x in audit["entries"] if x["priority"]],["D.PROVENANCE"])
        self.assertEqual(snapshot(self.inp),before)
        self.paper.write_text("合格率为 50%。",encoding="utf-8")
        audit=call("audit",review,1,"--root",self.inp,"--rules","version,results,writing")
        self.assertTrue({"R.BINDING","V.HASH"}<={x["code"] for x in audit["entries"] if x["state"]=="fail"})

    def test_reject_directory_repeat_and_existing_output(self):
        for arg in ([self.inp],[self.paper,self.paper],[self.inp/"missing.csv"]):
            intake(arg,2)
        intake([self.paper],2,"--out",self.inp/"no")
        self.assertFalse((self.inp/"no").exists())
        existing=self.base/"already"
        existing.mkdir()
        intake([self.paper],2,"--out",existing)
        self.assertEqual(list(existing.iterdir()),[])

    def test_no_symlink(self):
        link=self.inp/"link.csv"
        try:
            link.symlink_to(self.table)
        except (OSError,NotImplementedError):
            self.skipTest("symlinks unavailable")
        intake([link],2)
        parent=self.base/"link"
        parent.symlink_to(self.inp,target_is_directory=True)
        intake([parent/self.paper.name],2)

    def test_bad_table_does_not_discard_usable_paper(self):
        self.table.write_text("v,v\n5,2",encoding="utf-8")
        a=intake([self.paper,self.table],2)
        self.assertIn("f1",a["intake"]["documents"])
        self.assertEqual(a["counts"]["error"],1)
        self.assertNotIn("f2",a["intake"]["tables"])

    def test_roles_nested_folders_and_location_limit(self):
        sub=self.inp/"plots"
        sub.mkdir()
        img=sub/"figure.svg"
        img.write_text('<svg><text>得分 51</text></svg>',encoding="utf-8")
        supp=self.inp/"appendix.txt"
        supp.write_text("项目 2\n"*121,encoding="utf-8")
        a=intake([img,self.paper,supp,self.table])
        self.assertEqual([d["role"] for d in a["draft"]["documents"]],["figure","main","appendix"])
        self.assertEqual(a["draft"]["documents"][0]["path"],"plots/figure.svg")
        d=a["intake"]["documents"]["f3"]
        self.assertEqual((d["numeric_units"],len(d["numeric_locations"]),d["more_locations"]),(121,120,True))

    def test_unavailable_pdf_is_a_gap(self):
        path=self.inp/"supp.pdf"
        path.write_bytes(b"%PDF-1.6")
        a=intake([self.paper,path])
        self.assertIn("f1",a["intake"]["documents"])
        self.assertNotIn("f2",a["intake"]["documents"])
        self.assertTrue(any(x["code"]=="I.READ" and x["state"]=="unverified" for x in a["entries"]))

    def test_docx_and_csv_without_configuration(self):
        folder=HERE/"examples"/"clean"
        a=intake([folder/"study.docx",folder/"panel.csv"])
        self.assertEqual(len(a["files"]),2)
        self.assertTrue(any(":T" in pos for pos in a["intake"]["documents"]["f1"]["numeric_locations"]))
        self.assertEqual(a["readers"]["study.docx"],"OOXML")

if __name__=="__main__":
    unittest.main()
