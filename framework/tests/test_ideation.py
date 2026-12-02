import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from openpyxl import Workbook

ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
from ideation_review import HEADERS,workbook_ideas


def workbook(rows,headers=HEADERS,sheet='Ideas'):
    w=Workbook();s=w.active;s.title=sheet;s.append(list(headers))
    for row in rows:s.append(list(row))
    data=io.BytesIO();w.save(data);w.close();return data.getvalue()

ROW=('ID-1','Working title','Question','Angle','Source','Risk',None)

class WorkbookChecks(unittest.TestCase):
    def test_valid_xlsx(self):
        self.assertEqual(workbook_ideas(workbook([ROW])),['ID-1'])
    def test_bad_workbooks_fail(self):
        cases=[b'not an xlsx',workbook([]),workbook([ROW],sheet='Other'),workbook([ROW],headers=['bad']*7),
               workbook([ROW,ROW]),workbook([('ID-1','Title','Question','Angle','Source','Risk','approved')]),
               workbook([('ID-1','=1+1','Question','Angle','Source','Risk',None)]),
               workbook([('ID-1','Title','Question','Angle','Source','',None)]),
               workbook([('ID 1','Title','Question','Angle','Source','Risk',None)])]
        for data in cases:
            with self.subTest(data=data[:10]):
                with self.assertRaises(ValueError): workbook_ideas(data)

class IdeationFlow(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.w=self.root/'workflow';self.w.mkdir()
        for f in ['workflow_helper.py','workflow_log.py','branding_review.py','ideation_review.py','framework_paths.py']:shutil.copy(ROOT/f,self.w/f)
        shutil.copytree(ROOT.parent/'workflows',self.w/'workflow-versions')
        self.run_cmd('start','--idea','test-idea')
        self.idea=self.root/'ideas/test-idea'
    def tearDown(self):self.tmp.cleanup()
    def run_cmd(self,*args,ok=True):
        r=subprocess.run([sys.executable,str(self.w/'workflow_helper.py'),*args],cwd=self.root,text=True,capture_output=True)
        if ok:self.assertEqual(r.returncode,0,r.stderr)
        else:self.assertNotEqual(r.returncode,0,r.stdout)
        return r
    def cmd(self,op,*args,ok=True):return self.run_cmd(op,'--idea','test-idea',*args,ok=ok)
    def status(self):return json.loads(self.cmd('status').stdout)
    def step(self,name):return next(x for x in self.status()['steps'] if x['step']==name)
    def rounds(self):return self.status()['ideation_rounds']
    def submit(self,step,path,text,round_id=None,ok=True):
        p=self.idea/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(text if isinstance(text,bytes) else text.encode())
        args=['--step',step,'--file',str(p)]
        if round_id:args.extend(['--round-id',round_id])
        return self.cmd('submit',*args,ok=ok)
    def decision(self,step,action,*args,ok=True):return self.cmd('decide','--step',step,'--decision',action,*args,ok=ok)
    def setup_brand(self):
        self.cmd('ideation-start',ok=False)
        for step,path in [('initial_channel_brief','01-strategy/initial-brief.md'),('audience_research','02-research/audience-researcher-research-findings.md'),('competitor_research','02-research/competitor-researcher-research-findings.md'),('topic_search_research','02-research/youtube-topic-search-researcher-research-findings.md'),('final_channel_strategy','01-strategy/final-strategy.md'),('brand_direction','03-branding/brand-direction.md')]:
            self.submit(step,path,step);self.decision(step,'approve')
        self.submit('channel_name','03-branding/channel-name-options.md','## Shortlist\n| Name | Why |\n|---|---|\n| Alpha | A |\n');self.decision('channel_name','approve','--name','Alpha')
        self.submit('brand_copy','03-branding/channel-copy.md','## Short description\nShort\n\n## Long description\nLong\n\n## Banner tagline - required\nTag\n')
        for item in ('short_description','long_description','banner_tagline'):self.decision('brand_copy','approve','--item',item)
        for step,path in [('visual_direction','03-branding/visual-direction.md'),('logo','03-branding/logo.png'),('banner','03-branding/banner.png')]:self.submit(step,path,step);self.decision(step,'approve')
        manifest=json.loads(self.cmd('brand-manifest').stdout)
        self.package='```brand-manifest-json\n'+json.dumps(manifest)+'\n```\n'
        self.submit('brand_package','03-branding/brand-package.md',self.package);self.decision('brand_package','approve')
        self.assertEqual(self.step('content_ideation')['state'],'available')
        self.assertFalse(self.status()['paused']);self.assertEqual(self.rounds(),[])
    def start_round(self):return self.cmd('ideation-start')
    def write_round(self,id,data,ok=True):return self.submit('content_ideation',f'04-ideation/{id}/video-idea-shortlist.xlsx',data,id,ok)
    def round_decide(self,id,act,*extra,ok=True):return self.decision('content_ideation',act,'--round-id',id,*extra,ok=ok)
    def test_v05_requires_approval_and_pinned_guidance(self):
        receipt=self.w/'workflow-versions/workflow-0.5.0.approval.json'
        original=receipt.read_text();receipt.unlink()
        self.run_cmd('start','--idea','missing-approval',ok=False)
        receipt.write_text(original)
        guide=self.w/'workflow-versions/guidance-proposals/workflow-guidance-0.5.0.md'
        guide.write_text('tampered')
        self.run_cmd('start','--idea','bad-guidance',ok=False)

    def test_manual_rounds_selection_and_revisions(self):
        self.setup_brand();self.start_round();self.cmd('ideation-start',ok=False)
        self.write_round('round-0001',b'bad',ok=False)
        self.write_round('round-0001',workbook([ROW,('ID-2','Two','Need','Angle','Source','Risk',None)]))
        self.round_decide('round-0001','approve',ok=False)
        self.round_decide('round-0001','approve','--select','NOPE',ok=False)
        self.round_decide('round-0001','approve','--select','ID-1','--select','ID-1',ok=False)
        self.round_decide('round-0001','changes')
        self.write_round('round-0001',workbook([ROW]))
        self.round_decide('round-0001','approve','--select','ID-1')
        self.assertEqual(self.rounds()[0]['state'],'completed')
        self.assertEqual(self.rounds()[0]['selection_history'][0]['idea_ids'],['ID-1'])
        self.assertEqual(self.rounds()[0]['latest_workbook']['version'],2)
        self.start_round();self.assertEqual(len(self.rounds()),2)
        self.write_round('round-0002',workbook([ROW]))
        self.round_decide('round-0002','reject')
        self.assertTrue(self.status()['paused']);self.cmd('ideation-start',ok=False)
        self.cmd('decide','--decision','resume');self.start_round()
        self.assertEqual(self.rounds()[2]['round_id'],'round-0003')
    def test_upstream_revisit_flags_each_round(self):
        self.setup_brand();self.start_round();self.write_round('round-0001',workbook([ROW]));self.round_decide('round-0001','approve','--select','ID-1')
        self.start_round();self.write_round('round-0002',workbook([ROW]))
        self.cmd('decide','--decision','revisit','--target','brand_package')
        self.assertEqual([r['state'] for r in self.rounds()],['needs_review','needs_review'])
        self.round_decide('round-0001','reaffirm',ok=False)
        self.submit('brand_package','03-branding/brand-package.md',self.package);self.decision('brand_package','approve')
        self.round_decide('round-0001','reaffirm')
        self.assertEqual(self.rounds()[0]['state'],'completed')
        self.assertEqual(len(self.rounds()[0]['selection_history']),2)
        self.cmd('ideation-start',ok=False)
        self.round_decide('round-0002','changes')
        self.write_round('round-0002',workbook([ROW]));self.round_decide('round-0002','approve','--select','ID-1')
        self.start_round()
    def test_interrupted_round_before_submission_can_be_revised(self):
        self.setup_brand();self.start_round()
        self.cmd('decide','--decision','revisit','--target','brand_package')
        self.assertEqual(self.rounds()[0]['state'],'needs_review')
        self.submit('brand_package','03-branding/brand-package.md',self.package);self.decision('brand_package','approve')
        self.round_decide('round-0001','reaffirm',ok=False)
        self.round_decide('round-0001','changes')
        self.write_round('round-0001',workbook([ROW]));self.round_decide('round-0001','approve','--select','ID-1')
        self.assertEqual(self.rounds()[0]['state'],'completed')

    def test_moving_round_and_tampered_snapshot(self):
        self.setup_brand();self.start_round();self.write_round('round-0001',workbook([ROW]))
        snap=self.rounds()[0]['latest_workbook']['snapshot_path']
        (self.idea/snap).write_bytes(b'tampered')
        self.round_decide('round-0001','approve','--select','ID-1',ok=False)
        moved=self.root/'moved';shutil.move(self.idea,moved)
        status=json.loads(self.run_cmd('status','--idea-dir',str(moved)).stdout)
        self.assertEqual(status['ideation_rounds'][0]['state'],'awaiting_review')

if __name__=='__main__':unittest.main()
