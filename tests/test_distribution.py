"""Distribution includes the reviewed runtime only, even when a checkout has local files."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]

class Portable(unittest.TestCase):
    def test_packaging_is_scoped_and_refuses_overwrite(self):
        with TemporaryDirectory() as d:
            target=Path(d)/"review.zip"
            cmd=[sys.executable,"-B","-I","-S",str(ROOT/"tools"/"package_skill.py"),str(target)]
            run=subprocess.run(cmd,capture_output=True,timeout=15,encoding="utf-8")
            self.assertEqual(run.returncode,0,run.stderr)
            frozen=target.read_bytes()
            with ZipFile(target) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(z.namelist()),25)
                for name in z.namelist():
                    dirname,rel=name.split("/",1)
                    self.assertEqual(dirname,"audit-empirical-research")
                    self.assertTrue(rel in {"SKILL.md","LICENSE","agents/openai.yaml"} or
                                    rel.startswith(("references/","scripts/")))
                    self.assertEqual(z.read(name),(ROOT/rel).read_bytes())
            self.assertEqual(subprocess.run(cmd,capture_output=True,timeout=15).returncode,2)
            self.assertEqual(frozen,target.read_bytes())

if __name__=="__main__":
    unittest.main()
