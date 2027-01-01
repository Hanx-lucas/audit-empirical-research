"""Create a portable skill archive from a fixed list of reviewed files. No installation."""
from pathlib import Path
import argparse
import hashlib
from io import BytesIO
import zipfile

ROOT=Path(__file__).resolve().parents[1]
NAME="audit-empirical-research"
FILES=["SKILL.md","LICENSE","agents/openai.yaml"]
FILES+=["references/"+x+".md" for x in
        "calculations contract evidence intake methods review".split()]
FILES+=["scripts/"+x+".py" for x in
        "audit contract core crossfields engine intake manuscript printable readers regression render results sample sheet sources writing".split()]

def build():
    buf=BytesIO()
    with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z:
        for name in sorted(FILES):
            p=ROOT/name
            if not p.is_file() or p.is_symlink() or p.parent.is_symlink() or not p.resolve().is_relative_to(ROOT):
                raise ValueError("Check missing file or link: "+name)
            entry=zipfile.ZipInfo(NAME+"/"+name,(2026,12,31,0,0,0))
            entry.create_system=3
            entry.external_attr=0o100644<<16
            z.writestr(entry,p.read_bytes(),compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()

def main():
    ap=argparse.ArgumentParser(description="Build an installable ZIP with no test data, credentials or reports.")
    ap.add_argument("output",type=Path)
    p=ap.parse_args().output
    if p.suffix.lower()!=".zip" or p.is_symlink() or p.exists() or not p.parent.is_dir():
        ap.error("Use a new .zip path in an existing directory")
    data=build()
    with p.open('xb') as target:
        target.write(data)
    print("Created",p,"with",len(FILES),"files")
    print("SHA-256",hashlib.sha256(data).hexdigest())

if __name__=="__main__":
    main()
