import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
"""Verify the installed layout in an isolated disposable team."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FRAMEWORK=Path(__file__).resolve().parents[1]

class InstalledFrameworkLayout(unittest.TestCase):
    def test_fresh_idea_uses_installed_runtime_and_pinned_definitions(self):
        with tempfile.TemporaryDirectory() as temp:
            team=Path(temp)/'team';f=team/'framework';f.mkdir(parents=True)
            shutil.copytree(FRAMEWORK/'runtime',f/'runtime',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            shutil.copytree(FRAMEWORK/'workflows',f/'workflows')
            cli=f/'runtime/video_candidate_cli.py';helper=f/'runtime/workflow_helper.py'
            p=subprocess.run([sys.executable,str(cli),'fresh','--slug','fictional','--display-name','Fictional test'],cwd=team,capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
            idea=team/'ideas/fictional';self.assertEqual(Path(json.loads(p.stdout)['result']['idea_dir']),idea)
            r=subprocess.run([sys.executable,str(helper),'status','--idea','fictional'],cwd=team,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout)['graph_version'],'0.5.0')
            r=subprocess.run([sys.executable,str(cli),'inspect-fresh','--slug','fictional'],cwd=team,capture_output=True,text=True)
            self.assertEqual(r.returncode,0,r.stderr);self.assertTrue(json.loads(r.stdout)['result']['checks_passed'])
            db=idea/'workflow.db';before=hashlib.sha256(db.read_bytes()).hexdigest()
            p=subprocess.run([sys.executable,str(cli),'fresh','--slug','fictional','--display-name','Again'],cwd=team,capture_output=True,text=True)
            self.assertNotEqual(p.returncode,0);self.assertEqual(hashlib.sha256(db.read_bytes()).hexdigest(),before)

if __name__=='__main__':unittest.main()
