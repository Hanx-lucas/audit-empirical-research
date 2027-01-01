"""Run both projects via the public CLI with all third-party packages disabled."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
CLI=HERE.parent/"scripts"/"audit.py"

def snapshot(path):
    return {str(f.relative_to(path)):(f.stat().st_mtime_ns,hashlib.sha256(f.read_bytes()).hexdigest())
            for f in path.rglob("*") if f.is_file()}

def call(mode,path,want,*options,site=False):
    flags=["-I","-B"]+([] if site else ["-S"])
    run=subprocess.run([sys.executable,*flags,str(CLI),mode,str(path),"--json",*map(str,options)],
                       capture_output=True,encoding="utf-8",timeout=45)
    if run.returncode!=want:
        raise AssertionError(f"{mode} {path.name} expected {want}, got {run.returncode}. "
                             +run.stderr[:350]+run.stdout[:700])
    r=json.loads(run.stdout)
    if r["exit_code"]!=want:
        raise AssertionError("process and report exit codes differ")
    return r

def smoke():
    projects=HERE/"examples"
    before=snapshot(projects)
    for case,expected in (("clean",0),("issues",1)):
        folder=projects/case
        call("validate",folder,0)
        result=call("audit",folder,expected)
        issues=[e for e in result["entries"] if e["priority"]]
        if case=="clean" and issues:
            raise AssertionError("unexpected flags on the control")
        if case=="issues":
            codes={e["code"] for e in issues}
            required={"V.HASH","D.DUPLICATE","R.BINDING","R.COEF","S.ORIGIN","S.NO_RECEIPT","W.EMPTY"}
            if not required<=codes:
                raise AssertionError(f"missing findings {required-codes}")
        vals=result["metrics"]
        if (vals["equal"]["value"],vals["volume"]["value"])!=(94,161):
            raise AssertionError("unexpected decomposition")
        print(f"{case}: validate=0 audit={expected} | flags={len(issues)} | "
              f"equal=94%, volume=161% | n={result['estimates']['distance']['n']}")
    if before!=snapshot(projects):
        raise AssertionError("input changed")
    print("PASS | CLI, exit codes, controlled discrepancies and unchanged inputs")

if __name__=="__main__":
    smoke()
