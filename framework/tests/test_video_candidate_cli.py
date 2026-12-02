import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import json
import subprocess
import sys
import unittest
from pathlib import Path

import test_ideation as base
ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
import video_workflow_candidate as video
import video_fresh_candidate as fresh

class CandidateCliTests(unittest.TestCase):
    def setUp(self):
        self.h=base.IdeationFlow('test_manual_rounds_selection_and_revisions');self.h.setUp()
        self.h.idea=fresh.create_fresh_idea(self.h.root,'fresh-idea','Fictional fresh idea')
        def command(op,*args,ok=True):return self.h.run_cmd(op,'--idea-dir',str(self.h.idea),*args,ok=ok)
        self.h.cmd=command
        self.h.setup_brand();self.h.start_round()
        self.h.write_round('round-0001',base.workbook([base.ROW]))
        self.h.round_decide('round-0001','approve','--select','ID-1')
    def tearDown(self):self.h.tearDown()
    def call(self,operation,args,ok=True):
        r=subprocess.run([sys.executable,str(ROOT/'video_candidate_cli.py'),'call','--idea-dir',str(self.h.idea),
                          '--operation',operation,'--args-json',args if isinstance(args,str) else json.dumps(args)],
                         text=True,capture_output=True,cwd=self.h.root)
        self.assertEqual(r.returncode==0,ok,r.stderr)
        return r
    def test_lineage_submission_decision_and_gates(self):
        created=json.loads(self.call('create-video',{'video_id':'one','display_name':'Fictional','round_id':'round-0001','selected_id':'ID-1'}).stdout)
        self.assertTrue(created['candidate']);self.assertEqual(created['result']['selected_idea_id'],'ID-1')
        path=self.h.idea/'05-videos/one/01-brief/video-brief.md';path.parent.mkdir(parents=True,exist_ok=True);path.write_text('Fictional brief')
        sub=json.loads(self.call('submit',{'video':'one','step':'video_brief','source_file':str(path)}).stdout)['result']
        self.call('decide',{'video':'one','step':'video_brief','submission_id':sub['submission_id']+1,'decision':'approve'},False)
        self.call('decide',{'video':'one','step':'video_brief','submission_id':sub['submission_id'],'decision':'approve'})
        self.call('authorize-script',{'video':'one'},False)
        status=json.loads(self.call('status',{'video':'one'}).stdout)['result']
        self.assertEqual(status['steps']['video_brief']['state'],'approved')
        self.assertEqual(status['steps']['authorize_script_drafting']['state'],'not_started')
        self.assertIn('before_replace_or_delete',status['backup_reminders'])
        revisited=self.call('revisit',{'video':'one','step':'video_brief'})
        self.assertIn('Back up',revisited.stderr)
    def test_cli_explicit_recovery_after_parent_reaffirmation(self):
        self.call('create-video',{'video_id':'one','display_name':'Fictional','round_id':'round-0001','selected_id':'ID-1'})
        path=self.h.idea/'05-videos/one/01-brief/video-brief.md';path.parent.mkdir(parents=True,exist_ok=True);path.write_text('Fictional brief')
        sub=json.loads(self.call('submit',{'video':'one','step':'video_brief','source_file':str(path)}).stdout)['result']
        self.call('decide',{'video':'one','step':'video_brief','submission_id':sub['submission_id'],'decision':'reject'})
        self.h.cmd('decide','--decision','revisit','--target','content_ideation','--round-id','round-0001')
        self.call('status',{'video':'one'})
        self.h.round_decide('round-0001','reaffirm')
        source=json.loads(self.call('current-parent-source',{'video':'one'}).stdout)['result']['current_source']
        kwargs={'video':'one','selection_event_id':source['selection_event_id'],'workbook_sha256':source['workbook_sha256'],
                'parent_inputs':{k:v['submission_id'] for k,v in source['parent_inputs'].items()},'note':'reviewed fixture source'}
        result=json.loads(self.call('reaffirm-parent-source',kwargs).stdout)['result'];self.assertTrue(result['still_paused'])
        resumed=json.loads(self.call('resume-rejected-step',{'video':'one','step':'video_brief','submission_id':sub['submission_id'],'note':'revise'}).stdout)['result']
        self.assertFalse(resumed['approval_or_authorization_granted'])
        status=json.loads(self.call('status',{'video':'one'}).stdout)['result']
        self.assertEqual(status['steps']['video_brief']['state'],'changes_requested')
        self.call('resume-rejected-cycle',{'video':'one','step':'analysis_cycle','cycle_id':'unknown','submission_id':1,'note':'no'},False)

    def test_bad_args_and_unmarked_idea_fail(self):
        self.call('status','not-json',False)
        self.call('status',{'root':'/','video':'one'},False)
        self.call('status',{'video':'one','extra':'x'},False)
        self.call('authorize-distribution-action',{'video':'one','cycle_id':'dist-1','plan_submission_id':1,'plan_decision_event_id':1,
                  'action':'share','performer':'human','platform_account':'fictional','scope':{'destination':'test','content':'test','timing':None}},False)
        self.call('check-distribution-action',{'video':'one','action_id':1},False)
        self.call('record-distribution-action',{'video':'one','action_id':1,'outcome':'completed','evidence':'fictional'},False)
        self.call('current-derived-source',{'source_video':'one','cycle_id':'life-1'},False)
        self.call('create-derived-video',{'video_id':'child','display_name':'Fixture','source_video':'one','cycle_id':'life-1','source_context':{},'note':'explicit start'},False)
        self.call('reaffirm-derived-source',{'video':'one','source_context':{},'note':'review'},False)
        (self.h.idea/video.MARKER).unlink()
        self.call('create-video',{'video_id':'one','display_name':'Fictional','round_id':'round-0001','selected_id':'ID-1'},False)

if __name__=='__main__':unittest.main()
