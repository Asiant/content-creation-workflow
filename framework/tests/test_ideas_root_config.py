"""Configured complete-idea storage, exercised only in disposable teams."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

FRAMEWORK=Path(__file__).resolve().parents[1]

class ConfiguredIdeasRootTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.base=Path(self.temp.name);self.team=self.base/'team'
        self.framework=self.team/'framework';self.framework.mkdir(parents=True)
        shutil.copytree(FRAMEWORK/'runtime',self.framework/'runtime',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
        shutil.copytree(FRAMEWORK/'workflows',self.framework/'workflows')
        self.cli=self.framework/'runtime/video_candidate_cli.py';self.helper=self.framework/'runtime/workflow_helper.py'
    def tearDown(self):self.temp.cleanup()
    def settings(self,value):
        (self.framework/'settings.json').write_text(json.dumps({'ideas_root':value}))
    def run_tool(self,path,*args,success=True):
        r=subprocess.run([sys.executable,str(path),*args],cwd=self.team,capture_output=True,text=True,timeout=30)
        if success:self.assertEqual(r.returncode,0,r.stderr)
        else:self.assertNotEqual(r.returncode,0,r.stdout)
        return r
    def fresh(self,slug='sample'):
        return self.run_tool(self.cli,'fresh','--slug',slug,'--display-name','Fictional test')
    def test_absolute_config_covers_complete_idea_and_inspection(self):
        storage=self.base/'separate-storage'/'project-ideas';self.settings(str(storage))
        result=json.loads(self.fresh().stdout)['result'];idea=storage/'sample'
        self.assertEqual(Path(result['idea_dir']),idea)
        self.assertTrue((idea/'workflow.db').is_file());self.assertTrue((idea/'video-graph/workflow.yaml').is_file())
        self.assertFalse((self.team/'ideas').exists())
        status=self.run_tool(self.helper,'status','--idea','sample');self.assertEqual(json.loads(status.stdout)['idea'],'sample')
        scan=self.run_tool(self.cli,'inspect-fresh','--slug','sample');self.assertTrue(json.loads(scan.stdout)['result']['checks_passed'])
        self.run_tool(self.cli,'fresh','--slug','sample','--display-name','Duplicate',success=False)
        self.assertFalse(list(storage.glob('fresh-stage-*')))
    def test_relative_path_and_reconfiguration_never_moves_existing_ideas(self):
        self.settings('work/ideas');self.fresh('first');old=self.team/'work/ideas/first'
        self.settings('other/ideas');self.fresh('second');new=self.team/'other/ideas/second'
        self.assertTrue((old/'workflow.db').is_file());self.assertTrue((new/'workflow.db').is_file())
        self.run_tool(self.helper,'status','--idea','first',success=False)
        self.run_tool(self.helper,'status','--idea-dir',str(old))
        self.assertFalse((self.team/'other/ideas/first').exists())
    def test_invalid_settings_fail_closed_without_starting_an_idea(self):
        config=self.framework/'settings.json'
        for content in ('{broken', '{}','{"ideas_root":""}','{"ideas_root":2}','{"ideas_root":"ideas","extra":1}'):
            config.write_text(content)
            self.run_tool(self.cli,'fresh','--slug','unsafe','--display-name','Fictional',success=False)
            self.assertFalse((self.team/'ideas').exists())
        config.unlink();config.symlink_to(self.base/'missing.json')
        self.run_tool(self.cli,'fresh','--slug','unsafe','--display-name','Fictional',success=False)
        config.unlink();target=self.base/'target';target.mkdir();link=self.base/'linked';link.symlink_to(target,target_is_directory=True)
        self.settings(str(link/'ideas'))
        self.run_tool(self.cli,'fresh','--slug','unsafe','--display-name','Fictional',success=False)
        self.assertFalse((target/'ideas').exists())
    def test_intervening_configuration_change_fails_before_parent_creation(self):
        self.settings('actual')
        r=self.run_tool(self.helper,'start','--idea','fictional','--expected-ideas-root',str(self.team/'old'),success=False)
        self.assertIn('changed during initialization',r.stderr)
        self.assertFalse((self.team/'actual').exists());self.assertFalse((self.team/'old').exists())

if __name__=='__main__':unittest.main()
