import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=(Path(__file__).resolve().parents[1] / 'runtime')

class IdeaWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)
        self.w=self.root/'workflow'; self.w.mkdir()
        for file in ('workflow_helper.py','workflow_log.py','branding_review.py','ideation_review.py','framework_paths.py'):
            shutil.copy(ROOT/file,self.w/file)
        shutil.copytree(ROOT.parent/'workflows',self.w/'workflow-versions')
        graph=self.w/'workflow-versions/workflow-0.4.0.yaml'
        self.sha=hashlib.sha256(graph.read_bytes()).hexdigest()
        self.assertFalse((self.w/'workflow.db').exists())
    def tearDown(self): self.tmp.cleanup()
    def call(self,file,*args,ok=True):
        p=subprocess.run([sys.executable,str(self.w/file),*args],cwd=self.root,text=True,capture_output=True)
        if ok: self.assertEqual(p.returncode,0,p.stderr)
        else: self.assertNotEqual(p.returncode,0,p.stdout)
        return p
    def helper(self,*args,ok=True): return self.call('workflow_helper.py',*args,ok=ok)
    def start(self,slug='alpha'):
        self.helper('start','--idea',slug,'--display-name','Example Idea','--graph','workflow-versions/workflow-0.4.0.yaml')
        return self.root/'ideas'/slug
    def cmd(self,action,*args,idea='alpha',ok=True):
        return self.helper(action,'--idea',idea,*args,ok=ok)
    def state(self,step,idea='alpha'):
        data=json.loads(self.cmd('status',idea=idea).stdout)
        return next(s for s in data['steps'] if s['step']==step)
    def submit(self,root,step,path,text):
        target=root/path; target.parent.mkdir(parents=True,exist_ok=True); target.write_text(text)
        self.cmd('submit','--step',step,'--file',str(target))
    def approve(self,step,*extra,ok=True):
        self.cmd('decide','--step',step,'--decision','approve',*extra,ok=ok)

    def test_isolation_collision_and_safe_paths(self):
        root=self.start(); other=self.start('beta')
        self.assertTrue((root/'workflow.db').is_file());self.assertTrue((other/'workflow.db').is_file())
        self.helper('start','--idea','alpha',ok=False)
        self.helper('start','--idea','../escape',ok=False)
        self.helper('status','--idea','missing',ok=False)
        self.assertFalse((self.root/'ideas/missing').exists())
        outside=self.root/'outside';outside.write_text('not within idea')
        self.cmd('submit','--step','initial_channel_brief','--file',str(outside),ok=False)
        self.submit(root,'initial_channel_brief','01-strategy/initial-brief.md','A')
        self.approve('initial_channel_brief')
        self.assertEqual(self.state('audience_research')['state'],'in_progress')
        self.assertEqual(self.state('initial_channel_brief',idea='beta')['state'],'in_progress')
        self.cmd('ideation-start',idea='beta',ok=False)  # v0.4.0 is not migrated
        snapshot=self.state('initial_channel_brief')['approved_submission']['snapshot_path']
        self.assertTrue((root/snapshot).is_file()); self.assertTrue(snapshot.startswith('snapshots/'))
        self.assertTrue((root/'graph/approval-provenance.json').is_file())
        self.call('workflow_log.py','history','--idea-dir',str(root))
        self.call('workflow_log.py','history','--idea-dir',str(self.root/'not-there'),ok=False)
        self.call('workflow_log.py','history',ok=False)
        self.assertFalse((self.w/'workflow.db').exists())

    def test_move_and_integrity(self):
        root=self.start()
        self.submit(root,'initial_channel_brief','01-strategy/initial-brief.md','Original')
        moved=self.root/'exported-idea'; shutil.move(root,moved)
        self.helper('decide','--idea-dir',str(moved),'--step','initial_channel_brief','--decision','approve')
        state=json.loads(self.helper('status','--idea-dir',str(moved)).stdout)
        self.assertEqual(state['graph_version'],'0.4.0')
        guide=moved/'graph/guidance/workflow-guidance-0.4.0.md'
        raw=guide.read_bytes(); guide.write_bytes(raw+b'changed')
        self.helper('status','--idea-dir',str(moved),ok=False)
        guide.write_bytes(raw)
        graph=moved/'graph/workflow.yaml'; rawgraph=graph.read_bytes();graph.write_bytes(rawgraph+b'changed')
        self.helper('status','--idea-dir',str(moved),ok=False)
        graph.write_bytes(rawgraph)
        proof=moved/'graph/approval-provenance.json'; original=proof.read_text(); proof.unlink()
        self.helper('status','--idea-dir',str(moved),ok=False)
        proof.write_text(original)
        snap=next(s for s in state['steps'] if s['step']=='initial_channel_brief')['approved_submission']['snapshot_path']
        (moved/snap).write_text('tampered')
        f=moved/'02-research/audience-researcher-research-findings.md';f.write_text('new')
        self.helper('submit','--idea-dir',str(moved),'--step','audience_research','--file',str(f),ok=False)

    def test_start_needs_valid_graph_and_guidance(self):
        graph=self.w/'workflow-versions/workflow-0.4.0.yaml'; graph.write_text(graph.read_text()+'\n# changed')
        self.helper('start','--idea','alpha','--graph','workflow-versions/workflow-0.4.0.yaml',ok=False)
        self.assertFalse((self.root/'ideas/alpha').exists())
        shutil.copy(ROOT.parent/'workflows'/'workflow-0.4.0.yaml',graph)
        guidance=self.w/'workflow-versions/guidance/workflow-guidance-0.4.0.md'
        guidance.write_text('changed')
        self.helper('start','--idea','alpha','--graph','workflow-versions/workflow-0.4.0.yaml',ok=False)
        self.assertFalse((self.root/'ideas/alpha').exists())

    def test_approval_record_required_and_verified(self):
        receipt=self.w/'workflow-versions/workflow-0.4.0.approval.json'
        original=receipt.read_text(); receipt.unlink()
        self.helper('start','--idea','missing-proof','--graph','workflow-versions/workflow-0.4.0.yaml',ok=False)
        self.assertFalse((self.root/'ideas/missing-proof').exists())
        proof=json.loads(original);proof['event']['actor']='not-the-leader'
        receipt.write_text(json.dumps(proof))
        self.helper('start','--idea','invalid-proof','--graph','workflow-versions/workflow-0.4.0.yaml',ok=False)
        self.assertFalse((self.root/'ideas/invalid-proof').exists())
        proof=json.loads(original);proof['graph_sha256']='0'*64
        receipt.write_text(json.dumps(proof))
        self.helper('start','--idea','wrong-hash','--graph','workflow-versions/workflow-0.4.0.yaml',ok=False)
        receipt.write_text(original)
        self.start()
        self.assertFalse((self.w/'workflow.db').exists())

    def test_changes_rejection_pause_and_revisit(self):
        root=self.start()
        self.approve('initial_channel_brief',ok=False)
        self.cmd('decide','--decision','revisit','--target','topic_search_research',ok=False)
        self.submit(root,'initial_channel_brief','01-strategy/initial-brief.md','first')
        self.cmd('decide','--step','initial_channel_brief','--decision','changes')
        self.submit(root,'initial_channel_brief','01-strategy/initial-brief.md','revised')
        self.assertEqual(self.state('initial_channel_brief')['latest_submission']['version'],2)
        self.cmd('decide','--step','initial_channel_brief','--decision','reject')
        self.assertTrue(json.loads(self.cmd('status').stdout)['paused'])
        self.cmd('decide','--decision','revisit','--target','initial_channel_brief')
        self.assertFalse(json.loads(self.cmd('status').stdout)['paused'])
        self.submit(root,'initial_channel_brief','01-strategy/initial-brief.md','third')
        self.approve('initial_channel_brief')
        self.submit(root,'audience_research','02-research/audience-researcher-research-findings.md','research')
        self.approve('audience_research')
        self.cmd('decide','--decision','revisit','--target','initial_channel_brief')
        self.assertEqual(self.state('audience_research')['state'],'needs_review')
        self.cmd('decide','--step','audience_research','--decision','reaffirm',ok=False)
        self.submit(root,'initial_channel_brief','01-strategy/initial-brief.md','fourth')
        self.approve('initial_channel_brief')
        self.cmd('decide','--step','audience_research','--decision','reaffirm')
        self.assertEqual(self.state('competitor_research')['state'],'in_progress')
        self.helper('status','--run','old-run',ok=False)

    def test_brand_gates_manifest_and_revisit(self):
        root=self.start()
        for step,path in [('initial_channel_brief','01-strategy/initial-brief.md'),('audience_research','02-research/audience-researcher-research-findings.md'),('competitor_research','02-research/competitor-researcher-research-findings.md'),('topic_search_research','02-research/youtube-topic-search-researcher-research-findings.md'),('final_channel_strategy','01-strategy/final-strategy.md'),('brand_direction','03-branding/brand-direction.md')]:
            self.submit(root,step,path,step);self.approve(step)
        self.submit(root,'channel_name','03-branding/channel-name-options.md','# Names\n## Shortlist\n| Name | Why |\n|---|---|\n| Alpha | Good |\n')
        self.approve('channel_name',ok=False);self.approve('channel_name','--name','Alpha')
        copy='# Copy\n## Short description\nShort\n\n## Long description\nLong\n\n## Banner tagline - required\nTag\n'
        self.submit(root,'brand_copy','03-branding/channel-copy.md',copy)
        self.approve('brand_copy',ok=False)
        for item in ('short_description','long_description'): self.approve('brand_copy','--item',item)
        self.assertEqual(self.state('brand_copy')['state'],'awaiting_review')
        self.approve('brand_copy','--item','banner_tagline')
        for step,path in [('visual_direction','03-branding/visual-direction.md'),('logo','03-branding/logo.png'),('banner','03-branding/banner.png')]:
            self.submit(root,step,path,step);self.approve(step)
        manifest=json.loads(self.cmd('brand-manifest').stdout)
        target=root/'03-branding/brand-package.md';target.write_text('Wrong')
        self.cmd('submit','--step','brand_package','--file',str(target),ok=False)
        self.submit(root,'brand_package','03-branding/brand-package.md','```brand-manifest-json\n'+json.dumps(manifest)+'\n```\n')
        self.approve('brand_package')
        status=json.loads(self.cmd('status').stdout);self.assertTrue(status['paused'])
        self.cmd('decide','--decision','revisit','--target','brand_copy')
        self.assertEqual(self.state('brand_package')['state'],'needs_review')
        self.submit(root,'brand_copy','03-branding/channel-copy.md',copy.replace('Long\n','Longer\n'))
        self.approve('brand_copy','--item','short_description','--carry-forward')
        self.approve('brand_copy','--item','long_description','--carry-forward',ok=False)
        self.approve('brand_copy','--item','long_description')
        self.approve('brand_copy','--item','banner_tagline','--carry-forward')
        for step in ('visual_direction','logo','banner'):
            self.cmd('decide','--step',step,'--decision','reaffirm')
        self.cmd('decide','--step','brand_package','--decision','reaffirm',ok=False)

if __name__=='__main__': unittest.main()
