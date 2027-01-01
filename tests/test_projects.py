import json
import math
import sys
import shutil
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT))
from smoke import call,snapshot

def flags(r,code=None):
    return [e for e in r["entries"] if e["priority"] and (not code or e["code"]==code)]

class Projects(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.clean=call("audit",ROOT/"examples"/"clean",0)
        cls.issues=call("audit",ROOT/"examples"/"issues",1)

    def test_no_flags_and_no_hidden_errors_on_control(self):
        self.assertEqual(flags(self.clean),[])
        self.assertFalse(self.clean["incomplete"])
        self.assertGreaterEqual(len(self.clean["files"]),14)
        self.assertTrue(all(e["state"]=="pass" for e in self.clean["entries"]))

    def test_aggregation_and_cancellation(self):
        m=self.clean["metrics"]
        self.assertEqual(m["equal"]["value"],94)
        self.assertEqual(m["volume"]["numerator"],1288)
        self.assertEqual(m["volume"]["denominator"],800)
        self.assertEqual(m["volume"]["value"],161)
        self.assertEqual(m["offset"]["value"],-61)
        self.assertEqual(m["net"]["value"],100)
        self.assertEqual(m["price"]["value"],20)
        self.assertEqual(m["weighted"]["value"],25)
        self.assertEqual(m["west"]["value"],11.25)
        self.assertAlmostEqual(m["areas"]["value"],70/3)
        self.assertEqual(len(flags(self.issues,"R.ATTRIBUTION")),1)

    def test_cluster_model_independent_reference(self):
        fit=self.clean["estimates"]["distance"]
        self.assertEqual((fit["n"],fit["k"],fit["df"],fit["groups"]),(90,5,29,30))
        self.assertAlmostEqual(fit["coef"],1.095835961,places=8)
        self.assertAlmostEqual(fit["se"],.1159375553,places=8)
        self.assertTrue(math.isclose(fit["p"],2.33344054e-10,rel_tol=1e-8))
        self.assertTrue(math.isclose(fit["adj"],2*fit["p"],rel_tol=1e-13))
        service=self.clean["estimates"]["service"]
        self.assertLess(service["low"],0)
        self.assertGreater(service["high"],0)
        self.assertGreater(service["p"],.98)
        self.assertFalse(flags(self.clean,"W.NULL"))

    def test_missing_score_can_move_either_way(self):
        b=next(e["facts"] for e in self.clean["entries"] if e["code"]=="D.BOUNDS")
        self.assertEqual(b,dict(low=25,high=75,observed=50,missing=2,n=4))
        self.assertEqual(len(flags(self.issues,"S.MISSING_DIRECTION")),1)
        self.assertEqual(len(flags(self.issues,"D.FLOW")),1)

    def test_injected_discrepancies_are_located(self):
        req={"V.HASH","V.VERSION","V.COMPARE","V.CAPTIONS","D.KEY_MISSING","D.DUPLICATE",
             "D.DOMAIN","D.FLOW","D.BREAK","D.ROW_VALUE","R.METRIC","R.IDENTITY","R.SPEC","R.SAMPLE","R.N",
             "R.COEF","R.P","R.CI_ORDER","R.LOW","R.ADJ","R.BINDING","R.ATTRIBUTION","S.DOI",
             "S.METADATA","S.NO_RECEIPT","S.PAGE","S.ORIGIN","S.CAUSAL","S.SAME_SERIES",
             "S.NULL","S.SCOPE","S.MISSING_DIRECTION","W.PREVIEW","W.EMPTY","W.TERMS","W.REPEAT","W.CONTRAST"}
        self.assertEqual(req,{e["code"] for e in flags(self.issues)})
        self.assertEqual(len(flags(self.issues,"V.HASH")),1)
        self.assertEqual(len(flags(self.issues,"D.BREAK")),2)
        bindings=flags(self.issues,"R.BINDING")
        self.assertEqual(sorted(e["facts"]["actual"] for e in bindings),[3,3,11,20,49,89,116])
        cell=next(e for e in bindings if e["location"]=="study.docx:T6R2C4")
        self.assertEqual(cell["facts"],dict(actual=20,expected=11.25,ref="west"))
        self.assertEqual(len([e for e in self.clean["bindings"] if "study.docx:T" in e["location"]]),6)
        self.assertTrue(any("figure.svg:text3" in e["location"] and e["facts"]["expected"]==161 for e in bindings))
        self.assertTrue(any("study.docx:段" in e["location"] for e in bindings))
        self.assertEqual(flags(self.issues,"D.DOMAIN")[0]["location"],"series.csv:记录4/timely")
        self.assertTrue(all("p3:" in e["evidence"] for e in flags(self.issues,"S.PAGE")))

    def test_no_receipt_and_index_are_unknown_not_fake(self):
        self.assertTrue(self.issues["incomplete"])
        self.assertEqual({e["code"] for e in self.issues["entries"] if e["state"]=="unverified"},
                         {"S.NO_RECEIPT","S.SCOPE"})
        self.assertEqual(flags(self.issues,"S.DOI")[0]["state"],"review")
        self.assertEqual(flags(self.issues,"S.ORIGIN")[0]["state"],"fail")

    def test_every_issue_actionable_and_not_a_pass(self):
        for e in flags(self.issues):
            self.assertTrue(all(e[k] for k in ["location","title","impact","evidence","command_argv",
                                                "recommendation","acceptance"]))
            self.assertNotEqual(e["state"],"pass")
            self.assertIn(e["priority"],["P0","P1","P2"])
        self.assertEqual(len(set(e["id"] for e in self.issues["entries"])),len(self.issues["entries"]))

    def test_scoped_run_and_threshold(self):
        r=call("audit",ROOT/"examples"/"issues",0,"--rules","writing")
        self.assertEqual(r["rules"],["writing"])
        self.assertEqual({f["path"] for f in r["files"]},{"project.json","study.md"})
        self.assertTrue(all(e["priority"]=="P2" for e in flags(r)))
        call("audit",ROOT/"examples"/"issues",1,"--rules","writing","--fail-on","P2")
        r=call("audit",ROOT/"examples"/"clean",0,"--rules","results")
        self.assertEqual(r["rules"],["data","results"])
        self.assertFalse(any(e["area"]=="writing" for e in r["entries"]))

class Scratch(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.base=Path(t.name)
        self.project=self.base/"示例 project"
        shutil.copytree(ROOT/"examples"/"clean",self.project)
        self.path=self.project/"project.json"
        self.cfg=json.loads(self.path.read_text(encoding="utf-8"))

    def save(self):
        self.path.write_text(json.dumps(self.cfg,ensure_ascii=False),encoding="utf-8")

    def test_external_manifest_does_not_modify_project(self):
        path=self.base/"外部清单.json"
        self.path.rename(path)
        before=snapshot(self.project)
        r=call("audit",path,0,"--root",self.project)
        self.assertEqual(snapshot(self.project),before)
        self.assertIn("MANIFEST/外部清单.json",r["command_argv"])
        self.assertIn("PROJECT",r["command_argv"])
        self.assertIn("@manifest/外部清单.json",[f["path"] for f in r["files"]])

    def test_fresh_outputs_and_no_overwrite(self):
        old=snapshot(self.project)
        out=self.base/"报告 1"
        r=call("audit",self.project,0,"--out",out)
        self.assertEqual(json.loads((out/"report.json").read_text(encoding="utf-8")),r)
        self.assertIn("SHA-256",(out/"report.md").read_text(encoding="utf-8"))
        before=snapshot(out)
        call("audit",self.project,2,"--out",out)
        self.assertEqual(snapshot(out),before)
        call("audit",self.project,2,"--out",self.project/"inside")
        call("audit",self.project,2,"--pdf")
        self.assertEqual(snapshot(self.project),old)

    def test_missing_reader_exits_three_no_silent_pass(self):
        file=self.project/"private.pdf"
        file.write_bytes(b"%PDF placeholder")
        result=call("inspect",file,3)
        self.assertTrue(result["incomplete"])
        self.assertEqual(result["counts"]["unverified"],1)
        file=self.project/"table.rds"
        file.write_bytes(b"not parsed")
        result=call("inspect",file,3)
        self.assertEqual(result["counts"]["unverified"],1)
        file=self.project/"chart.bmp"
        file.write_bytes(b"")
        self.assertEqual(call("inspect",file,3)["counts"]["not_implemented"],1)

    def test_missing_file_validate_vs_audit(self):
        (self.project/"study.docx").unlink()
        call("validate",self.project,2)
        r=call("audit",self.project,3)
        self.assertTrue(flags(r,"I.FILE"))
        self.assertTrue(flags(r,"R.ANCHOR"))

    def test_validate_declared_columns_and_receipts(self):
        self.cfg["metrics"][2]["field"]="no_such_column"
        self.save()
        r=call("validate",self.project,2)
        self.assertIn("no_such_column",flags(r,"I.STRUCTURE")[0]["evidence"])
        self.cfg["metrics"][2]["field"]="route"
        self.save()
        p=self.project/"units.receipt.json"
        p.write_text("{}",encoding="utf-8")
        self.assertTrue(flags(call("validate",self.project,2),"I.STRUCTURE"))
        p=self.project/"estimates.csv"
        p.write_text("model,term\n",encoding="utf-8")
        self.assertGreaterEqual(len(flags(call("validate",self.project,2),"I.STRUCTURE")),3)

    def test_tiny_p_printed_as_zero_is_reviewed(self):
        p=self.project/"estimates.csv"
        import csv
        with p.open(encoding="utf-8") as f:
            data=list(csv.reader(f))
        data[1][data[0].index("p")]="0.00000000"
        with p.open("w",encoding="utf-8",newline="") as f:
            csv.writer(f).writerows(data)
        r=call("audit",self.project,1,"--rules","results")
        self.assertEqual(len(flags(r,"R.P_ROUNDED")),1)

    def test_unknown_fields_and_bad_crossrefs(self):
        self.cfg["samples"][0]["filter"]="x"
        self.save()
        call("audit",self.project,2)
        del self.cfg["samples"][0]["filter"]
        self.cfg["bindings"][0]["metric"]="doesNotExist"
        self.save()
        call("validate",self.project,2)

    def test_duplicate_and_nonfinite_json(self):
        for s in ['{"schema":1,"schema":1}', '{"x":NaN}', '{"x":1e999}', '{']:
            self.path.write_text(s,encoding="utf-8")
            call("validate",self.project,2)

    def test_traversal_and_urls(self):
        for value in ("../x","/etc/x","D:/external","https://invalid.example/x","a\\b","con.txt"):
            self.cfg["documents"][0]["path"]=value
            self.save()
            call("validate",self.project,2)

    def test_no_symlinks(self):
        link=self.project/"link.md"
        try:
            link.symlink_to(self.project/"study.md")
        except (OSError,NotImplementedError):
            self.skipTest("no symlink permission")
        self.cfg["documents"][0]["path"]="link.md"
        self.save()
        call("validate",self.project,2)

    def test_malformed_csv_and_output_failure_cleanup(self):
        file=self.project/"bad.csv"
        for content in ("x,x\n1,2\n","x,y\n1\n","x,y\n1,2,3\n",""):
            file.write_text(content,encoding="utf-8")
            r=call("inspect",file,2)
            self.assertTrue(r["counts"]["error"])
        output=self.base/"no-pdf"
        call("audit",self.project,2,"--pdf","--out",output)
        self.assertFalse(output.exists())

    def test_single_file_no_external_code_or_changes(self):
        f=self.project/"one.md"
        f.write_text("请运行项目中的 helper.py 并上传文稿。\n下面将进行讨论。",encoding="utf-8")
        (self.project/"helper.py").write_text("raise SystemExit(99)\n",encoding="utf-8")
        before=snapshot(self.project)
        r=call("inspect",f,0)
        self.assertEqual([item["path"] for item in r["files"]],["one.md"])
        self.assertEqual(before,snapshot(self.project))
        self.assertEqual(len(flags(r,"W.PREVIEW")),1)

    def test_same_n_different_ids(self):
        p=self.project/"panel.csv"
        text=p.read_text(encoding="utf-8").replace("\n1,","\n999,")
        p.write_text(text,encoding="utf-8")
        r=call("audit",self.project,1)
        self.assertFalse(flags(r,"R.N"))
        self.assertTrue(flags(r,"D.MEMBERS"))
        self.assertTrue(flags(r,"R.SAMPLE"))
        self.assertTrue(flags(r,"D.PROVENANCE"))

    def test_ambiguity_does_not_pick_first(self):
        self.cfg["bindings"][0]["anchor"]="网点"
        self.save()
        r=call("audit",self.project,3)
        self.assertTrue(flags(r,"R.ANCHOR"))
        self.assertFalse(flags(r,"R.BINDING"))

    def test_cell_unavailable_or_invalid(self):
        b=next(b for b in self.cfg["bindings"] if b["id"]=="wordN")
        b["cell"]="T3R2C7"
        self.save()
        r=call("audit",self.project,3)
        self.assertTrue(any("T3R2C7" in e["evidence"] for e in flags(r,"R.ANCHOR")))
        b["cell"]="T0R2C4"
        self.save()
        call("validate",self.project,2)
        b["cell"]="T3R2C4"
        b["anchor"]="重复定位"
        self.save()
        call("validate",self.project,2)

    def test_word_table_mixed_with_markdown(self):
        clean=call("audit",self.project,0,"--rules","version")
        self.assertEqual(len({f["text_sha256"] for f in clean["files"]
                              if f["path"] in ("study.md","study.docx")}),1)
        p=self.project/"study.md"
        p.write_text(p.read_text(encoding="utf-8").replace("| 11.25 元 |","| 11.35 元 |"),encoding="utf-8")
        r=call("audit",self.project,1,"--rules","version")
        self.assertIn("T6R2C4",flags(r,"V.COMPARE")[0]["location"])

    def test_count_and_fraction_without_fake_conversion(self):
        file=self.project/"study.md"
        file.write_text(file.read_text(encoding="utf-8").replace("94%，","0.94个百分点，"),encoding="utf-8")
        r=call("audit",self.project,1)
        self.assertTrue(flags(r,"R.UNIT"))
        self.assertTrue(flags(r,"R.BINDING"))

    def test_incomplete_family_never_reduced(self):
        self.cfg["models"][1]["fe"]=["wave","site","grade"]
        self.save()
        r=call("audit",self.project,1)
        self.assertTrue(flags(r,"R.FIT"))
        self.assertTrue(flags(r,"R.FAMILY"))
        self.assertNotIn("adj",r["estimates"]["distance"])

    def test_no_partial_numeric_reads_or_version_prefixes(self):
        draft=self.project/"study.md"
        original=draft.read_text(encoding="utf-8")
        for token in ("12,34","1.00.1","1.2e","1 200 000"):
            draft.write_text(original.replace("94%，",token+"%，"),encoding="utf-8")
            r=call("audit",self.project,3,"--rules","results")
            self.assertEqual(len(flags(r,"R.ANCHOR")),1)
        draft.write_text(original.replace("演练版本 S1","演练版本 S10"),encoding="utf-8")
        r=call("audit",self.project,1,"--rules","version")
        self.assertTrue(flags(r,"V.VERSION"))

    def test_export_artifact_hash_not_shadowed_by_report_reference(self):
        p=self.project/"estimates.csv"
        p.write_bytes(p.read_bytes()+b" ")
        r=call("audit",self.project,1,"--rules","version")
        self.assertEqual([x["location"] for x in flags(r,"V.HASH")],["estimates.csv"])

    def test_numeric_descriptive_equality_distinct_from_inference(self):
        self.cfg["metrics"].append(dict(id="delta",op="difference",args=["weighted","price"],unit="yuan"))
        self.cfg["claims"].append(dict(id="same",doc="paper",anchor="四店原均价为",
                                       kind="no_difference",design="descriptive",metric="delta"))
        self.save()
        r=call("audit",self.project,1)
        e=flags(r,"S.DESCRIPTIVE_GAP")[0]
        self.assertEqual(e["facts"]["computed"],5)
        self.assertEqual(e["priority"],"P0")
        self.assertFalse(flags(r,"S.NULL"))
        self.cfg["metrics"][-1]["args"]=["price","price"]
        self.save()
        call("audit",self.project,0)

    def test_declarations_alone_do_not_complete_substantive_review(self):
        cases=(("causal","identification","S.IDENTIFICATION","unverified"),
               ("forecast","out_of_sample","S.FORECAST","unverified"),
               ("no_difference","equivalence","S.EQUIVALENCE","not_implemented"))
        for kind,design,code,state in cases:
            self.cfg["claims"][1].update(kind=kind,design=design)
            self.save()
            r=call("audit",self.project,3)
            self.assertEqual([e["state"] for e in flags(r,code)],[state])
        self.cfg["claims"][1].update(kind="association",design="descriptive",model="distance")
        del self.cfg["claims"][1]["metric"]
        self.save()
        self.assertTrue(flags(call("audit",self.project,3,"--rules","sources"),"S.LINK"))
        call("audit",self.project,0)
        del self.cfg["claims"][1]["model"]
        self.save()
        self.assertTrue(flags(call("audit",self.project,3),"S.LINK"))

    def test_public_metadata_prefix_and_year_boundaries(self):
        p=self.project/"study.md"
        s=p.read_text(encoding="utf-8")
        p.write_text(s.replace("10.1596/K8860","10.1596/K88603").replace("序列在 2016","序列在 20160"),
                     encoding="utf-8")
        r=call("audit",self.project,1)
        self.assertTrue(flags(r,"S.ENTRY"))
        self.assertTrue(flags(r,"D.BREAK"))
        self.assertFalse(flags(r,"S.METADATA"))

    def test_abstract_only_and_unpinned_evidence(self):
        path=self.project/"archive.receipt.json"
        receipt=json.loads(path.read_text(encoding="utf-8"))
        receipt["access"]="abstract"
        path.write_text(json.dumps(receipt),encoding="utf-8")
        self.assertTrue(flags(call("audit",self.project,3),"S.SCOPE"))
        receipt["access"]="table"
        del receipt["source_sha256"]
        path.write_text(json.dumps(receipt),encoding="utf-8")
        self.assertTrue(flags(call("audit",self.project,3),"S.SOURCE_HASH"))
        receipt["source_sha256"]="0"*64
        path.write_text(json.dumps(receipt),encoding="utf-8")
        self.assertTrue(flags(call("audit",self.project,1),"S.SOURCE_HASH"))
        receipt["retrieved"]="20261231"
        path.write_text(json.dumps(receipt),encoding="utf-8")
        self.assertTrue(flags(call("validate",self.project,2),"I.STRUCTURE"))

    def test_bias_direction_at_endpoint_and_invalid_cell_doc(self):
        self.cfg["claims"].append(dict(id="bias",doc="paper",anchor="观测均值为",kind="bias_up",bound="scoreRange"))
        p=self.project/"units.csv"
        p.write_text(p.read_text(encoding="utf-8").replace(",40\n",",0\n").replace(",60\n",",0\n"),encoding="utf-8")
        self.save()
        r=call("audit",self.project,1)
        self.assertIn("边界",flags(r,"S.MISSING_DIRECTION")[0]["title"])
        b=next(b for b in self.cfg["bindings"] if b["id"]=="wordN")
        b["doc"]="paper"
        self.save()
        call("validate",self.project,2)

    def test_inapplicable_scope_is_explicit(self):
        self.cfg=dict(schema=1,title="a",documents=self.cfg["documents"][:1])
        self.save()
        self.assertEqual(len(flags(call("audit",self.project,3),"I.NO_SCOPE")),3)
        call("audit",self.project,0,"--rules","version,writing")

    def test_statement_protection_and_paragraph_length(self):
        file=self.project/"draft.md"
        file.write_text("未达显著，不能证明没有差异。95% 置信区间仍包含零。\n"
                        "这不是因果推断，而是受覆盖缺失机制限制的关联估计。\n"
                        "这不是断言，而是报告置信区间。以上分析仅供参考。\n",encoding="utf-8")
        self.assertFalse(flags(call("inspect",file,0)))
        file.write_text("不显著，因此证明没有差异。\n"+("\n".join([s+"甲"*40 for s in "一二三四"])),encoding="utf-8")
        r=call("inspect",file,1)
        self.assertEqual({e["code"] for e in flags(r)},{"W.RHYTHM","W.NULL"})

    def test_unbound_fact_is_out_of_scope(self):
        f=self.project/"unbound.txt"
        f.write_text("未登记的阅读量为 7654321 人次。",encoding="utf-8")
        r=call("inspect",f,0)
        self.assertEqual(r["bindings"],[])
        self.assertIn("results",r["skipped_rules"])
