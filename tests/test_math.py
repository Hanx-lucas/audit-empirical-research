"""Independent small examples and well-known distribution cutoffs."""
from __future__ import annotations
import math
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from core import Undefined,Unavailable,Unsupported,number,close
from regression import p_t,critical,adjust,fit
from readers import Table
from results import metric
from sample import sample_hash

def make(rows):
    out=list(enumerate([{k:str(v) for k,v in r.items()} for r in rows],1))
    return Table("case.csv",list(rows[0]),out,{"","NA"},["key"],{})

class Inference(unittest.TestCase):
    def test_t_quantiles(self):
        for df,val in [(1,12.7062047362),(2,4.30265273),(10,2.22813885),(30,2.04227246),
                       (100,1.98397152),(10000,1.96020124)]:
            self.assertAlmostEqual(critical(.95,df),val,places=7)
            self.assertAlmostEqual(p_t(val,df),.05,places=7)
            self.assertEqual(p_t(val,df),p_t(-val,df))
        self.assertAlmostEqual(p_t(1,1),.5,places=12)
        self.assertEqual(p_t(0,9),1)
        with self.assertRaises(Undefined):
            p_t(2,0)

    def test_p_adjustment_orders_and_ties(self):
        raw=[.20,.01,.04,.03]
        expected={"holm":[.2,.04,.09,.09],"bh":[.2,.04,.16/3,.16/3],"bonferroni":[.8,.04,.16,.12]}
        for method,ref in expected.items():
            result=adjust(raw,method)
            self.assertEqual(len(ref),len(result))
            for a,b in zip(result,ref):
                self.assertAlmostEqual(a,b)
            self.assertEqual(adjust([0,1,1],method),[0,1,1])
        with self.assertRaises(Undefined):
            adjust([1.1],"bh")

    def test_exact_simple_regression(self):
        data=make([dict(key=i,x=i,y=v) for i,v in enumerate([1,2,5,4,8])])
        fit1=fit(data,data.rows,dict(y="y",x=["x"],term="x",vce="classical"))
        self.assertAlmostEqual(fit1["coef"],1.6)
        # Mean x=2, sum(x-xbar)^2=10, RSS=4.4.
        self.assertAlmostEqual(fit1["se"],math.sqrt(4.4/3/10))
        fit2=fit(data,data.rows,dict(y="y",x=["x"],term="x",vce="hc1"))
        residuals=[v-.8-1.6*i for i,v in enumerate([1,2,5,4,8])]
        expected=math.sqrt(sum(((i-2)*e)**2 for i,e in enumerate(residuals))/100*5/3)
        self.assertAlmostEqual(fit2["se"],expected)

    def test_undefined_models(self):
        rows=[dict(key=i,x=i,z=2*i,group=1,y=i**2) for i in range(10)]
        data=make(rows)
        for spec in [dict(x=["x","z"],vce="hc1"),dict(x=["x"],cluster="group",vce="cluster")]:
            with self.assertRaises(Undefined):
                fit(data,data.rows,dict(y="y",term="x",**spec))
        data.rows[1][1]["x"]="NA"
        with self.assertRaises(Undefined):
            fit(data,data.rows,dict(y="y",x=["x"],term="x",vce="classical"))

    def test_size_guard(self):
        data=make([dict(key=i,x=i,y=i**2,g=i//2) for i in range(200)])
        with self.assertRaises(Unsupported):
            fit(data,data.rows,dict(y="y",x=["x"],term="x",fe=["g"],vce="hc1"))

class Arithmetic(unittest.TestCase):
    def setUp(self):
        tab=make([dict(key="01",g="A",v=10,d=0,w=2),dict(key="02",g="A",v=40,d=0,w=1),
                  dict(key="03",g="B",v=60,d=0,w=3)])
        self.tab=tab
        self.a=SimpleNamespace(samples={"s":(tab,tab.rows,None)},values={
            "later":{"value":.3,"unit":"fraction"},"base":{"value":.2,"unit":"fraction"},
            "log2":{"value":math.log(2),"unit":"log"},"zero":{"value":0,"unit":"fraction"}})
    def value(self,op,unit="yuan",**kwargs):
        return metric(self.a,dict(sample="s",op=op,unit=unit,**kwargs))[0]
    def test_weights_group_and_component(self):
        self.assertAlmostEqual(self.value("mean",field="v",weight="w"),40)
        self.assertAlmostEqual(self.value("mean",field="v"),110/3)
        self.assertAlmostEqual(self.value("group_mean",field="v",group="g"),42.5)
        self.assertAlmostEqual(self.value("group_mean",field="v",group="g",weight="w"),40)
        self.assertAlmostEqual(self.value("contribution",field="v",where={"g":"A"},weight="w"),10)
        self.assertEqual(self.value("sum",field="v",weight="w"),240)
    def test_zeros_and_invalid_weights(self):
        with self.assertRaises(Undefined):
            self.value("ratio",field="v",denom="d")
        with self.assertRaises(Undefined):
            self.value("mean",field="v",weight="d")
        self.tab.rows[0][1]["w"]="-2"
        with self.assertRaises(Undefined):
            self.value("mean",field="v",weight="w")
        self.tab.rows[0][1]["w"]="NA"
        with self.assertRaises(Undefined):
            self.value("mean",field="v",weight="w")
        with self.assertRaises(Unavailable):
            self.value("mean",field="missing")
    def test_change_percent_points_and_log(self):
        args=["later","base"]
        self.assertAlmostEqual(self.value("pp","pp",args=args),10)
        self.assertAlmostEqual(self.value("pct_change","percent",args=args),50)
        self.assertAlmostEqual(self.value("log_change","log",args=args),math.log(1.5))
        self.assertAlmostEqual(self.value("exp_pct","percent",args=["log2"]),100)
        self.assertAlmostEqual(self.value("difference","fraction",args=args),.1)
        self.assertAlmostEqual(self.value("add","fraction",args=args),.5)
        self.assertAlmostEqual(self.value("quotient","ratio",args=args),1.5)
        for op,unit in [("pp","percent"),("log_change","log"),("pct_change","percent")]:
            with self.assertRaises(Undefined):
                self.value(op,unit,args=["later","zero"])
    def test_invalid_numeric_literals_and_rounding(self):
        for v in ("NaN","inf","-Infinity","1e9999","1e-9999","1,000","15%",""):
            with self.assertRaises(Undefined):
                number(v)
        self.assertEqual(number("−1.2e2"),-120)
        self.assertTrue(close(1.245,1.24,2))
        self.assertFalse(close(1.2451,1.24,2))
    def test_membership_order_not_id_format(self):
        a=sample_hash(self.tab,self.tab.rows)
        self.assertEqual(a,sample_hash(self.tab,self.tab.rows[::-1]))
        self.tab.rows[0][1]["key"]="1"
        self.assertNotEqual(a,sample_hash(self.tab,self.tab.rows))
        self.tab.rows[0][1]["key"]="02"
        self.assertIsNone(sample_hash(self.tab,self.tab.rows))
