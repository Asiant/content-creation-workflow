import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
"""An isolated subprocess smoke test with simulated, fictional leader decisions.

No real channel, publication or human approval is created. Everything is removed
when the temporary workspace closes. This is not an independent AI reviewer.
"""
import json
from contextlib import closing
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORKFLOW=(Path(__file__).resolve().parents[1] / 'runtime')

class IndependentSmoke(unittest.TestCase):
    def test_isolated_idea_end_to_end_and_portability(self):
        with tempfile.TemporaryDirectory(prefix='youtube-idea-smoke-') as scratch:
            team=Path(scratch)/'team'; w=team/'workflow'; w.mkdir(parents=True)
            for name in ('workflow_helper.py','workflow_log.py','branding_review.py','ideation_review.py','framework_paths.py'):
                shutil.copy2(WORKFLOW/name,w/name)
            shutil.copytree(WORKFLOW.parent/'workflows',w/'workflow-versions')
            def run(*args,fail=False):
                p=subprocess.run([sys.executable,str(w/'workflow_helper.py'),*args],cwd=team,
                                 capture_output=True,text=True)
                if fail: self.assertNotEqual(p.returncode,0,repr(args)+' unexpectedly passed')
                else: self.assertEqual(p.returncode,0,repr(args)+'\n'+p.stderr)
                return p.stdout
            def cmd(op,*args,fail=False): return run(op,'--idea','sky-notebook',*args,fail=fail)
            run('start','--idea','sky-notebook','--display-name','Sky Notebook — Fictional Test','--graph','workflow-versions/workflow-0.4.0.yaml')
            root=team/'ideas/sky-notebook'
            self.assertFalse((w/'workflow.db').exists())
            self.assertTrue((root/'graph/approval-provenance.json').exists())
            def state(step):
                data=json.loads(cmd('status'))
                return next(x for x in data['steps'] if x['step']==step)
            def write_submit(step,path,content):
                output=root/path;output.parent.mkdir(parents=True,exist_ok=True)
                output.write_bytes(content if isinstance(content,bytes) else content.encode())
                cmd('submit','--step',step,'--file',str(output))
            def decision(step,action,*other,fail=False):
                return cmd('decide','--step',step,'--decision',action,*other,fail=fail)
            # Approval without a submission must fail. The following simulated
            # decisions are confined to the disposable test database.
            decision('initial_channel_brief','approve',fail=True)
            write_submit('initial_channel_brief','01-strategy/initial-brief.md','Fictional astronomy education brief v1')
            decision('initial_channel_brief','changes')
            write_submit('initial_channel_brief','01-strategy/initial-brief.md','Fictional astronomy education brief v2')
            decision('initial_channel_brief','approve')
            self.assertEqual(state('initial_channel_brief')['approved_submission']['version'],2)
            for step,path in [
                ('audience_research','02-research/audience-researcher-research-findings.md'),
                ('competitor_research','02-research/competitor-researcher-research-findings.md'),
                ('topic_search_research','02-research/youtube-topic-search-researcher-research-findings.md'),
                ('final_channel_strategy','01-strategy/final-strategy.md'),
                ('brand_direction','03-branding/brand-direction.md')]:
                self.assertEqual(state(step)['state'],'in_progress')
                write_submit(step,path,'Fictional test fixture: '+step)
                decision(step,'approve')
            write_submit('channel_name','03-branding/channel-name-options.md',
                         '## Shortlist\n| Name | Notes |\n|---|---|\n| Sky Notebook | Sample |\n')
            decision('channel_name','approve',fail=True)
            decision('channel_name','approve','--name','Sky Notebook')
            copy=('## Short description\nFictional short copy.\n\n## Long description\nFictional long copy.\n\n'
                  '## Banner tagline — required\nLook up and learn.\n')
            write_submit('brand_copy','03-branding/channel-copy.md',copy)
            for item in ('short_description','long_description'):
                decision('brand_copy','approve','--item',item)
            self.assertEqual(state('visual_direction')['state'],'not_started')
            decision('brand_copy','approve','--item','banner_tagline')
            for step,path in [('visual_direction','03-branding/visual-direction.md'),
                              ('logo','03-branding/logo.png'),('banner','03-branding/banner.png')]:
                # Image bytes are placeholders: this is a workflow mechanics test.
                write_submit(step,path,'test-fixture-'+step)
                decision(step,'approve')
            manifest=json.loads(cmd('brand-manifest'))
            self.assertEqual(manifest['components']['channel_name']['selected_name'],'Sky Notebook')
            package='Fictional test package\n```brand-manifest-json\n'+json.dumps(manifest)+'\n```\n'
            write_submit('brand_package','03-branding/brand-package.md',package)
            decision('brand_package','approve')
            status=json.loads(cmd('status'))
            self.assertTrue(status['paused']); self.assertIn('content_ideation_phase',status['pause_reason'])
            self.assertEqual(state('brand_package')['state'],'approved')
            cmd('decide','--decision','resume',fail=True)
            # Move the complete idea and confirm it can still be inspected and
            # explicitly revisited, with outputs and DB references intact.
            moved=team/'exported-idea';shutil.move(root,moved)
            data=json.loads(run('status','--idea-dir',str(moved)))
            self.assertEqual(data['graph_version'],'0.4.0')
            run('decide','--idea-dir',str(moved),'--decision','revisit','--target','brand_copy')
            data=json.loads(run('status','--idea-dir',str(moved)))
            package_state=next(s for s in data['steps'] if s['step']=='brand_package')
            self.assertEqual(package_state['state'],'needs_review')
            graph=moved/'graph/workflow.yaml'; raw=graph.read_bytes(); graph.write_bytes(raw+b'\n# tampered')
            run('status','--idea-dir',str(moved),fail=True);graph.write_bytes(raw)
            guide=moved/'graph/guidance/workflow-guidance-0.4.0.md'; raw=guide.read_bytes();guide.unlink()
            run('status','--idea-dir',str(moved),fail=True);guide.write_bytes(raw)
            with closing(sqlite3.connect(moved/'workflow.db')) as con:
                self.assertEqual(con.execute('pragma integrity_check').fetchone()[0],'ok')
            self.assertFalse((w/'workflow.db').exists())

if __name__=='__main__': unittest.main()
