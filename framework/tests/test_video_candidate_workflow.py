import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import sqlite3
import json
import shutil
import subprocess
import tempfile
from contextlib import closing
from unittest.mock import patch
import sys
import unittest
from pathlib import Path

import test_ideation as base
ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
import video_workflow_candidate as video
import video_fresh_candidate as fresh
import video_fresh_candidate_inspect as inspection


class FreshVideoCandidateWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.h=base.IdeationFlow('test_manual_rounds_selection_and_revisions');self.h.setUp()
        self.h.idea=fresh.create_fresh_idea(self.h.root,'fresh-idea','Fictional fresh idea')
        def command(op,*args,ok=True):return self.h.run_cmd(op,'--idea-dir',str(self.h.idea),*args,ok=ok)
        self.h.cmd=command
        self.h.setup_brand();self.h.start_round()
        self.h.write_round('round-0001',base.workbook([base.ROW,('ID-2','Other','Need','Angle','Source','Risk',None)]))
        self.h.round_decide('round-0001','approve','--select','ID-1')
    def tearDown(self):self.h.tearDown()
    def start(self):return video.create_video(self.h.idea,'vid-one','Fixture video','round-0001','ID-1')
    def submit(self,step):
        paths={'video_brief':'01-brief/video-brief.md','video_research':'02-research/video-researcher-research-findings.md',
               'outline':'03-writing/outline.md','script_candidate':'03-writing/script.md',
               'script_fact_review':'03-writing/fact-verifier-verification-report.md'}
        p=self.h.idea/'05-videos'/'vid-one'/paths[step];p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text('Fictional fixture '+step)
        return video.submit(self.h.idea,'vid-one',step,p)
    def approve(self,step,sub):return video.decide(self.h.idea,'vid-one',step,sub['submission_id'],'approve')
    def test_additive_records_and_exact_source(self):
        source=self.start();self.assertEqual(source['selected_idea_id'],'ID-1')
        st=video.status(self.h.idea,'vid-one');self.assertEqual(st['steps']['video_brief']['state'],'not_started')
        with self.assertRaises(ValueError):video.create_video(self.h.idea,'vid-two','Other','round-0001','ID-2')
        self.assertEqual(self.h.rounds()[0]['state'],'completed')
        self.assertEqual(self.h.rounds()[0]['selection_history'][0]['idea_ids'],['ID-1'])
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM video_records').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT count(*) FROM helper_ideation_selections').fetchone()[0],1)
    def test_source_rechecked_under_transition_lock(self):
        self.start()
        actual=video.preview.selection;calls=[]
        def changed_after_reconciliation(*args,**kwargs):
            source=actual(*args,**kwargs);calls.append(1)
            if len(calls)>1:source=dict(source,workbook_sha256='0'*64)
            return source
        with patch.object(video.preview,'selection',side_effect=changed_after_reconciliation):
            with self.assertRaisesRegex(ValueError,'Parent source changed'):self.submit('video_brief')
        self.assertGreaterEqual(len(calls),2)
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute('SELECT count(*) FROM video_submissions').fetchone()[0],0)

    def test_concurrent_decisions_one_wins(self):
        self.start();brief=self.submit('video_brief')
        cmd=[sys.executable,str(ROOT/'video_candidate_cli.py'),'call','--idea-dir',str(self.h.idea),
             '--operation','decide','--args-json',json.dumps({'video':'vid-one','step':'video_brief','submission_id':brief['submission_id'],'decision':'approve'})]
        a=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        b=subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        a.communicate(timeout=30);b.communicate(timeout=30)
        self.assertEqual(sorted([a.returncode,b.returncode]),[0,1])
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM video_events WHERE video_id='vid-one' AND step='video_brief' AND event_type='approve'").fetchone()[0],1)

    def test_parent_revisit_races_video_approval(self):
        self.start();brief=self.submit('video_brief')
        approve=[sys.executable,str(ROOT/'video_candidate_cli.py'),'call','--idea-dir',str(self.h.idea),'--operation','decide',
                 '--args-json',json.dumps({'video':'vid-one','step':'video_brief','submission_id':brief['submission_id'],'decision':'approve'})]
        revisit=[sys.executable,str(self.h.w/'workflow_helper.py'),'decide','--idea-dir',str(self.h.idea),
                 '--decision','revisit','--target','content_ideation','--round-id','round-0001']
        a=subprocess.Popen(approve,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        b=subprocess.Popen(revisit,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,cwd=self.h.root)
        ao,ae=a.communicate(timeout=30);bo,be=b.communicate(timeout=30)
        self.assertEqual(b.returncode,0,be)
        self.assertIn(a.returncode,(0,1),ae)
        state=video.status(self.h.idea,'vid-one')
        self.assertEqual(state['status'],'needs_review')
        self.assertEqual(state['steps']['video_brief']['state'],'needs_review')
        with self.assertRaises(ValueError):self.submit('video_research')

    def test_killed_submission_reports_orphan_without_repair(self):
        self.start()
        path=self.h.idea/'05-videos/vid-one/01-brief/video-brief.md';path.parent.mkdir(parents=True,exist_ok=True);path.write_text('fictional brief')
        code='''import os,sys
sys.path.insert(0,sys.argv[1])
import video_workflow_candidate as v
original=v.event
def interrupted(con,video,step,kind,*args,**kwargs):
    if kind=='submitted':os._exit(79)
    return original(con,video,step,kind,*args,**kwargs)
v.event=interrupted
v.submit(sys.argv[2],'vid-one','video_brief',sys.argv[3])
'''
        killed=subprocess.run([sys.executable,'-c',code,str(ROOT),str(self.h.idea),str(path)],capture_output=True,text=True,timeout=30)
        self.assertEqual(killed.returncode,79,killed.stderr)
        report=inspection.inspect_snapshots(self.h.idea)
        self.assertEqual(report['referenced_count'],0);self.assertEqual(len(report['unreferenced_files']),1)
        orphan=self.h.idea/report['unreferenced_files'][0];before=orphan.read_bytes()
        self.assertFalse(report['clean'])
        submitted=video.submit(self.h.idea,'vid-one','video_brief',path)
        self.assertEqual(submitted['version'],1)
        report=inspection.inspect_snapshots(self.h.idea)
        self.assertEqual(report['referenced_count'],1);self.assertEqual(len(report['unreferenced_files']),1)
        self.assertEqual(orphan.read_bytes(),before)
        self.assertFalse(report['reference_issues'])
        cli=subprocess.run([sys.executable,str(ROOT/'video_candidate_cli.py'),'inspect-snapshots','--idea-dir',str(self.h.idea)],capture_output=True,text=True,timeout=30)
        self.assertEqual(cli.returncode,0,cli.stderr);self.assertEqual(json.loads(cli.stdout)['result']['unreferenced_files'],report['unreferenced_files'])
        (self.h.idea/submitted['snapshot_path']).write_text('tampered')
        self.assertEqual(len(inspection.inspect_snapshots(self.h.idea)['reference_issues']),1)
        link=orphan.parent/'unsafe-link';link.symlink_to(orphan)
        with self.assertRaisesRegex(ValueError,'Symlink'):inspection.inspect_snapshots(self.h.idea)

    def test_multiple_rejections_are_reopened_individually(self):
        self.start();brief=self.submit('video_brief');self.approve('video_brief',brief)
        research=self.submit('video_research');video.decide(self.h.idea,'vid-one','video_research',research['submission_id'],'reject')
        # Deliberately construct extra well-formed rejected records to exercise a
        # combination not normally reachable while the video is paused.
        con=video.open_db(self.h.idea)
        try:
            con.execute('BEGIN IMMEDIATE')
            eid=video.event(con,'vid-one','video_brief','reject',brief['submission_id'],note='synthetic extra rejection')
            con.execute("UPDATE video_steps SET state='rejected',decision_event=? WHERE video_id='vid-one' AND step='video_brief'",(eid,))
            original=con.execute('SELECT * FROM video_submissions WHERE id=?',(brief['submission_id'],)).fetchone()
            rel='snapshots/video/vid-one/analysis_cycle/synthetic/v1-test.md';p=self.h.idea/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((self.h.idea/original['snapshot_path']).read_bytes())
            cur=con.execute('INSERT INTO video_submissions(video_id,step,version,snapshot_path,sha256,input_submissions,created_at) VALUES(?,?,?,?,?,?,?)',
                ('vid-one','analysis_cycle__synthetic',1,rel,original['sha256'],'{}',video.now()))
            cycle_sub=cur.lastrowid
            ce=video.event(con,'vid-one','analysis_cycle','reject',cycle_sub,cycle_id='synthetic',note='synthetic extra rejection')
            con.execute('INSERT INTO video_cycles VALUES(?,?,?,?,?,?,?,?,?)',('vid-one','analysis_cycle','synthetic','rejected',cycle_sub,None,ce,ce,None))
            con.commit()
        finally:con.close()
        result=video.resume_rejected_step(self.h.idea,'vid-one','video_brief',brief['submission_id'],'reviewed synthetic rejection')
        self.assertEqual(result['remaining_rejections'],2);self.assertTrue(result['still_paused'])
        with self.assertRaises(ValueError):self.submit('video_brief')
        result=video.resume_rejected_cycle(self.h.idea,'vid-one','analysis_cycle','synthetic',cycle_sub,'reviewed synthetic cycle rejection')
        self.assertEqual(result['remaining_rejections'],1);self.assertTrue(result['still_paused'])
        result=video.resume_rejected_step(self.h.idea,'vid-one','video_research',research['submission_id'],'reviewed final rejection')
        self.assertEqual(result['remaining_rejections'],0);self.assertFalse(result['still_paused'])
        self.assertEqual(video.status(self.h.idea,'vid-one')['steps']['video_research']['state'],'changes_requested')
        with self.assertRaises(ValueError):video.decide_cycle(self.h.idea,'vid-one','analysis_cycle','synthetic',cycle_sub,'reaffirm')

    def test_sequential_gates_decisions_versions_and_stop_before_script(self):
        self.start()
        with self.assertRaises(ValueError):self.submit('video_research')
        brief=self.submit('video_brief')
        with self.assertRaises(ValueError):video.decide(self.h.idea,'vid-one','video_brief',99999,'approve')
        video.decide(self.h.idea,'vid-one','video_brief',brief['submission_id'],'changes')
        revised=self.submit('video_brief');self.assertEqual(revised['version'],2);self.approve('video_brief',revised)
        research=self.submit('video_research');self.approve('video_research',research)
        outline=self.submit('outline');self.approve('outline',outline)
        st=video.status(self.h.idea,'vid-one')
        self.assertEqual(st['steps']['outline']['state'],'approved')
        self.assertEqual(st['steps']['script_candidate']['state'],'not_started')
        self.assertTrue((self.h.idea/brief['snapshot_path']).is_file())
        with self.assertRaises(ValueError):self.submit('script_candidate')
    def test_revisit_flags_downstream_and_explicit_reaffirm(self):
        self.start();brief=self.submit('video_brief');self.approve('video_brief',brief)
        research=self.submit('video_research');self.approve('video_research',research)
        outline=self.submit('outline');self.approve('outline',outline)
        outcome=video.revisit(self.h.idea,'vid-one','video_brief')
        self.assertEqual(set(outcome['affected']),{'video_research','outline'})
        revised=self.submit('video_brief');self.approve('video_brief',revised)
        with self.assertRaises(ValueError):video.decide(self.h.idea,'vid-one','outline',outline['submission_id'],'reaffirm')
        video.decide(self.h.idea,'vid-one','video_research',research['submission_id'],'reaffirm')
        video.decide(self.h.idea,'vid-one','outline',outline['submission_id'],'reaffirm')
        self.assertEqual(video.status(self.h.idea,'vid-one')['steps']['outline']['state'],'approved')
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM video_events WHERE step='video_research' AND event_type IN ('approve','reaffirm')").fetchone()[0],2)
    def test_script_requires_explicit_authorization_and_exact_fact_report(self):
        self.start();brief=self.submit('video_brief');self.approve('video_brief',brief)
        research=self.submit('video_research');self.approve('video_research',research)
        outline=self.submit('outline');self.approve('outline',outline)
        with self.assertRaises(ValueError):self.submit('script_candidate')
        video.authorize_script(self.h.idea,'vid-one')
        script=self.submit('script_candidate')
        with self.assertRaises(ValueError):video.approve_script(self.h.idea,'vid-one',script['submission_id'],999)
        report=self.submit('script_fact_review');self.approve('script_fact_review',report)
        with self.assertRaises(ValueError):video.approve_script(self.h.idea,'vid-one',script['submission_id']+1,report['submission_id'])
        video.approve_script(self.h.idea,'vid-one',script['submission_id'],report['submission_id'])
        self.assertEqual(video.status(self.h.idea,'vid-one')['steps']['script_approval']['state'],'approved')
        video.revisit(self.h.idea,'vid-one','script_candidate')
        revised=self.submit('script_candidate')
        video.decide(self.h.idea,'vid-one','script_fact_review',report['submission_id'],'reaffirm')
        with self.assertRaises(ValueError):video.approve_script(self.h.idea,'vid-one',revised['submission_id'],report['submission_id'])
        self.assertEqual(video.status(self.h.idea,'vid-one')['steps']['script_approval']['state'],'needs_review')
        video.revisit(self.h.idea,'vid-one','script_fact_review')
        report2=self.submit('script_fact_review');self.approve('script_fact_review',report2)
        video.approve_script(self.h.idea,'vid-one',revised['submission_id'],report2['submission_id'])
        self.assertEqual(video.status(self.h.idea,'vid-one')['steps']['script_approval']['state'],'approved')

    def test_fixture_production_reviews_and_human_publication_records(self):
        self.start();brief=self.submit('video_brief');self.approve('video_brief',brief)
        research=self.submit('video_research');self.approve('video_research',research)
        outline=self.submit('outline');self.approve('outline',outline)
        video.authorize_script(self.h.idea,'vid-one');script=self.submit('script_candidate')
        verification=self.submit('script_fact_review');self.approve('script_fact_review',verification)
        video.approve_script(self.h.idea,'vid-one',script['submission_id'],verification['submission_id'])
        graph=video.preview.verified_design()
        def submit_graph(step,content=None,media_bytes=None):
            rel=graph['workflow']['artifact_root'].format(video_id='vid-one')+'/'+graph['steps'][step]['output']
            p=self.h.idea/rel;p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text(content if content is not None else 'Fictional mock '+step)
            files=None
            if step in video.MEDIA_STEPS:
                media=self.h.idea/'05-videos'/'vid-one'/'mock-media'/f'{step}.bin'
                media.parent.mkdir(parents=True,exist_ok=True);media.write_bytes(media_bytes if media_bytes is not None else ('mock bytes '+step).encode())
                files=[{'relative_path':media.relative_to(self.h.idea).as_posix(),'media_type':'application/octet-stream'}]
            return video.submit(self.h.idea,'vid-one',step,p,files)
        plan=submit_graph('production_plan')
        with self.assertRaises(ValueError):self.approve('production_plan',plan)
        components={'visual_assets':False,'voice_narration':False,'thumbnail':False}
        video.decide(self.h.idea,'vid-one','production_plan',plan['submission_id'],'approve',components=components)
        with self.assertRaises(ValueError):submit_graph('edit_breakdown')
        video.authorize_production(self.h.idea,'vid-one',['edit'])
        with self.assertRaises(ValueError):submit_graph('visual_assets')
        for step in components:video.skip_component(self.h.idea,'vid-one',step,'not applicable for fictional test')
        breakdown=submit_graph('edit_breakdown');self.approve('edit_breakdown',breakdown)
        rough_manifest=self.h.idea/'05-videos'/'vid-one'/graph['steps']['rough_cut']['output']
        rough_manifest.parent.mkdir(parents=True,exist_ok=True);rough_manifest.write_text('mock manifest')
        with self.assertRaises(ValueError):video.submit(self.h.idea,'vid-one','rough_cut',rough_manifest)
        rough=submit_graph('rough_cut')
        rough_path=self.h.idea/rough['media_references'][0]['relative_path']; original=rough_path.read_bytes()
        rough_path.write_bytes(b'changed fixture bytes')
        with self.assertRaises(ValueError):self.approve('rough_cut',rough)
        video.decide(self.h.idea,'vid-one','rough_cut',rough['submission_id'],'changes',note='replace changed fixture media')
        rough=submit_graph('rough_cut',media_bytes=b'revised fictional rough')
        self.assertEqual(rough['version'],2);self.approve('rough_cut',rough)
        final_old=submit_graph('final_candidate')
        old_report=submit_graph('final_fact_review')
        (self.h.idea/final_old['media_references'][0]['relative_path']).unlink()
        with self.assertRaises(ValueError):video.request_candidate_revision(self.h.idea,'vid-one','final_candidate',final_old['submission_id']+1,'wrong version')
        rev=video.request_candidate_revision(self.h.idea,'vid-one','final_candidate',final_old['submission_id'],'replace missing candidate')
        self.assertTrue(rev['media_issue']);self.assertIn('final_fact_review',rev['affected'])
        final=submit_graph('final_candidate',media_bytes=b'replacement candidate bytes')
        self.assertEqual(final['version'],2)
        video.decide(self.h.idea,'vid-one','final_fact_review',old_report['submission_id'],'changes')
        reports={}
        for step in ('final_fact_review','rights_review','accessibility_review'):
            r=submit_graph(step);self.approve(step,r);reports[step]=r['submission_id']
        with self.assertRaises(ValueError):video.approve_render(self.h.idea,'vid-one',final['submission_id'],reports,False,True,'fixture review')
        video.approve_render(self.h.idea,'vid-one',final['submission_id'],reports,True,True,'fictional review only')
        copy=submit_graph('publishing_copy');self.approve('publishing_copy',copy)
        for step in ('package_fact_review','package_rights_review','package_accessibility_review'):
            r=submit_graph(step);self.approve(step,r)
        with self.assertRaises(ValueError):video.expected_package(self.h.idea,'vid-one')
        video.record_package_preflight(self.h.idea,'vid-one',True,True,'fictional review only')
        expected=video.expected_package(self.h.idea,'vid-one')
        with self.assertRaises(ValueError):submit_graph('publishing_package','{}')
        package=submit_graph('publishing_package',json.dumps(expected));package_decision=self.approve('publishing_package',package)
        # Offline portability exercise on a fictional copy, not a user backup.
        with tempfile.TemporaryDirectory() as tmp:
            moved=Path(tmp)/'moved-idea';shutil.copytree(self.h.idea,moved)
            self.assertEqual(video.expected_package(moved,'vid-one'),expected)
            moved_media=moved/final['media_references'][0]['relative_path'];moved_media.unlink()
            with self.assertRaises(ValueError):video.expected_package(moved,'vid-one')
            self.assertEqual(video.expected_package(self.h.idea,'vid-one'),expected)
        with self.assertRaises(ValueError):video.start_cycle(self.h.idea,'vid-one','analysis_cycle','review-1')
        with self.assertRaises(ValueError):video.skip_distribution(self.h.idea,'vid-one','skip-1','not planned')
        settings={'settings':{'visibility':'public'},'timing':None}
        media_path=self.h.idea/final['media_references'][0]['relative_path'];original=media_path.read_bytes()
        media_path.unlink()
        with self.assertRaises(ValueError):video.authorize_human_action(self.h.idea,'vid-one','upload','fixture human','fixture channel',settings)
        media_path.write_bytes(original)
        upload=video.authorize_human_action(self.h.idea,'vid-one','upload','fixture human','fixture channel',settings)
        checked=video.check_human_action(self.h.idea,'vid-one',upload)
        self.assertEqual(checked['package_submission'],package['submission_id'])
        with tempfile.TemporaryDirectory() as tmp:
            uncertain=Path(tmp)/'fixture';shutil.copytree(self.h.idea,uncertain)
            video.record_human_action(uncertain,'vid-one',upload,'unverified','fictional uncertain upload')
            self.assertEqual(video.status(uncertain,'vid-one')['steps']['human_publication_action']['state'],'needs_review')
            with self.assertRaises(ValueError):video.check_human_action(uncertain,'vid-one',upload)
        video.record_human_action(self.h.idea,'vid-one',upload,'completed','fixture upload confirmation')
        self.assertNotEqual(video.status(self.h.idea,'vid-one')['steps']['human_publication_action']['state'],'confirmed_published')
        schedule=video.authorize_human_action(self.h.idea,'vid-one','schedule','fixture human','fixture channel',settings)
        video.record_human_action(self.h.idea,'vid-one',schedule,'completed','fixture scheduled confirmation')
        self.assertNotEqual(video.status(self.h.idea,'vid-one')['steps']['human_publication_action']['state'],'confirmed_published')
        with tempfile.TemporaryDirectory() as tmp:
            cancellation_tree=Path(tmp)/'fixture';shutil.copytree(self.h.idea,cancellation_tree)
            video.revisit(cancellation_tree,'vid-one','publishing_copy','fictional urgent revision')
            with self.assertRaises(ValueError):video.authorize_schedule_cancellation(cancellation_tree,'vid-one',schedule,'human','wrong account','fictional target','urgent')
            cancelled=video.authorize_schedule_cancellation(cancellation_tree,'vid-one',schedule,'human','fixture channel','fictional scheduled video','urgent')
            video.check_schedule_cancellation(cancellation_tree,'vid-one',cancelled['cancellation_id'])
            with self.assertRaises(ValueError):video.record_schedule_cancellation(cancellation_tree,'vid-one',cancelled['cancellation_id'],'completed','')
            result=video.record_schedule_cancellation(cancellation_tree,'vid-one',cancelled['cancellation_id'],'completed','fictional cancelled schedule evidence')
            self.assertEqual(result['evidence_source'],'human_reported_not_independently_verified')
            with self.assertRaises(ValueError):video.authorize_schedule_cancellation(cancellation_tree,'vid-one',schedule,'human','fixture channel','fictional scheduled video','again')
            with self.assertRaises(ValueError):video.start_cycle(cancellation_tree,'vid-one','analysis_cycle','not-published')
        late_upload=video.authorize_human_action(self.h.idea,'vid-one','upload','fixture human','fixture channel',settings)
        publish=video.authorize_human_action(self.h.idea,'vid-one','publish','fixture human','fixture channel',settings)
        with self.assertRaises(ValueError):video.record_human_action(self.h.idea,'vid-one',publish,'completed','')
        publish_event=video.record_human_action(self.h.idea,'vid-one',publish,'completed','fixture human reports publication')
        self.assertEqual(video.status(self.h.idea,'vid-one')['steps']['human_publication_action']['state'],'confirmed_published')
        self.assertEqual(video.status(self.h.idea,'vid-one')['cycles'],[])
        skipped=video.skip_distribution(self.h.idea,'vid-one','skip-1','not applicable in this fictional cycle')
        self.assertFalse(skipped['external_action_authorized'])
        with self.assertRaises(ValueError):video.skip_distribution(self.h.idea,'vid-one','skip-1','duplicate')
        with self.assertRaises(ValueError):video.skip_distribution(self.h.idea,'vid-one','skip-2','')
        scope={'destination':'fictional community','content':'Fictional approved post text','timing':None}
        with self.assertRaises(ValueError):video.authorize_distribution_action(self.h.idea,'vid-one','skip-1',1,skipped['event_id'],'share','fixture human','fixture account',scope)
        with self.assertRaises(ValueError):
            video.authorize_distribution_action(self.h.idea,'vid-one','missing',1,1,'share','fixture human','fixture account',scope)
        video.start_cycle(self.h.idea,'vid-one','distribution_cycle','dist-1')
        dist_rel=graph['workflow']['artifact_root'].format(video_id='vid-one')+'/'+graph['steps']['distribution_cycle']['output'].format(cycle_id='dist-1')
        dist_path=self.h.idea/dist_rel;dist_path.parent.mkdir(parents=True,exist_ok=True);dist_path.write_text('Fictional distribution plan')
        dist_sub=video.submit_cycle(self.h.idea,'vid-one','distribution_cycle','dist-1',dist_path)
        with self.assertRaises(ValueError):
            video.authorize_distribution_action(self.h.idea,'vid-one','dist-1',dist_sub['submission_id'],1,'share','fixture human','fixture account',scope)
        dist_decision=video.decide_cycle(self.h.idea,'vid-one','distribution_cycle','dist-1',dist_sub['submission_id'],'approve')
        self.assertEqual(video.status(self.h.idea,'vid-one')['distribution_actions'],[])
        for plan_id,decision_id in ((dist_sub['submission_id']+1,dist_decision),(dist_sub['submission_id'],dist_decision+1)):
            with self.assertRaises(ValueError):video.authorize_distribution_action(self.h.idea,'vid-one','dist-1',plan_id,decision_id,'share','fixture human','fixture account',scope)
        with self.assertRaises(ValueError):video.authorize_distribution_action(self.h.idea,'vid-one','dist-1',dist_sub['submission_id'],dist_decision,'publish','fixture human','fixture account',scope)
        with self.assertRaises(ValueError):video.authorize_distribution_action(self.h.idea,'vid-one','dist-1',dist_sub['submission_id'],dist_decision,'share','fixture human','fixture account',{'destination':'x'})
        share=video.authorize_distribution_action(self.h.idea,'vid-one','dist-1',dist_sub['submission_id'],dist_decision,'share','fixture human','fixture account',scope)
        pending=video.authorize_distribution_action(self.h.idea,'vid-one','dist-1',dist_sub['submission_id'],dist_decision,'crosspost','fixture human','fixture account',scope)
        checked=video.check_distribution_action(self.h.idea,'vid-one',share['action_id'])
        self.assertEqual(checked['scope'],scope);self.assertEqual(checked['context']['plan_submission'],dist_sub['submission_id'])
        with self.assertRaises(ValueError):video.check_distribution_action(self.h.idea,'unknown-video',share['action_id'])
        plan_snapshot=self.h.idea/dist_sub['snapshot_path'];plan_bytes=plan_snapshot.read_bytes()
        plan_snapshot.write_bytes(b'changed fictional plan')
        with self.assertRaises(ValueError):video.check_distribution_action(self.h.idea,'vid-one',share['action_id'])
        plan_snapshot.write_bytes(plan_bytes)
        media_path.unlink()
        with self.assertRaises(ValueError):video.check_distribution_action(self.h.idea,'vid-one',share['action_id'])
        media_path.write_bytes(original)
        with self.assertRaises(ValueError):video.record_distribution_action(self.h.idea,'vid-one',share['action_id'],'completed','')
        reported=video.record_distribution_action(self.h.idea,'vid-one',share['action_id'],'completed','fictional human report')
        self.assertIsNone(reported['verification_issue']);self.assertEqual(reported['evidence_source'],'human_reported_not_independently_verified')
        with self.assertRaises(ValueError):video.record_distribution_action(self.h.idea,'vid-one',share['action_id'],'completed','duplicate')
        def cycle(step,cycle_id,option=None):
            video.start_cycle(self.h.idea,'vid-one',step,cycle_id)
            rel=graph['workflow']['artifact_root'].format(video_id='vid-one')+'/'+graph['steps'][step]['output'].format(cycle_id=cycle_id)
            p=self.h.idea/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('Fictional report; no metrics supplied.')
            sub=video.submit_cycle(self.h.idea,'vid-one',step,cycle_id,p)
            if step=='lifecycle_cycle':
                with self.assertRaises(ValueError):video.decide_cycle(self.h.idea,'vid-one',step,cycle_id,sub['submission_id'],'approve')
            video.decide_cycle(self.h.idea,'vid-one',step,cycle_id,sub['submission_id'],'approve',selected_option=option)
            return sub
        cycle('analysis_cycle','review-1');cycle('analysis_cycle','review-2')
        delete_plan=cycle('lifecycle_cycle','review-1','delete')
        with self.assertRaises(ValueError):video.current_derived_source(self.h.idea,'vid-one','review-1')
        cycle('lifecycle_cycle','repurpose-1','repurpose')
        source_context=video.current_derived_source(self.h.idea,'vid-one','repurpose-1')
        wrong=dict(source_context);wrong['lifecycle_decision_event']+=1
        with self.assertRaises(ValueError):video.create_derived_video(self.h.idea,'derived-one','Fictional derivative','vid-one','repurpose-1',wrong,'start exploration')
        with self.assertRaises(ValueError):video.create_derived_video(self.h.idea,'derived-one','Fictional derivative','vid-one','repurpose-1',source_context,'')
        derivative=video.create_derived_video(self.h.idea,'derived-one','Fictional derivative','vid-one','repurpose-1',source_context,'explicit fictional start')
        self.assertTrue(derivative['exploration_only'])
        child_status=video.status(self.h.idea,'derived-one')
        self.assertEqual(child_status['derived_source']['source_video'],'vid-one')
        self.assertEqual(child_status['steps']['authorize_script_drafting']['state'],'not_started')
        self.assertEqual(child_status['steps']['authorize_production']['state'],'not_started')
        child_brief=self.h.idea/'05-videos/derived-one/01-brief/video-brief.md';child_brief.parent.mkdir(parents=True,exist_ok=True);child_brief.write_text('Fictional derivative brief')
        child_sub=video.submit(self.h.idea,'derived-one','video_brief',child_brief)
        video.decide(self.h.idea,'derived-one','video_brief',child_sub['submission_id'],'approve')
        media_path.unlink()
        with self.assertRaises(ValueError):video.submit(self.h.idea,'derived-one','video_research',child_brief)
        self.assertEqual(video.status(self.h.idea,'derived-one')['status'],'needs_review')
        media_path.write_bytes(original)
        parent_source=video.current_parent_source(self.h.idea,'derived-one')['current_source']
        parent_inputs={k:v['submission_id'] for k,v in parent_source['parent_inputs'].items()}
        parent_review=video.reaffirm_parent_source(self.h.idea,'derived-one',parent_source['selection_event_id'],parent_source['workbook_sha256'],parent_inputs,'parent reviewed')
        self.assertTrue(parent_review['derived_review_required'])
        self.assertEqual(video.status(self.h.idea,'derived-one')['status'],'needs_review')
        video.reaffirm_derived_source(self.h.idea,'derived-one',source_context,'reviewed restored exact source')
        self.assertEqual(video.status(self.h.idea,'derived-one')['steps']['video_brief']['state'],'needs_review')
        video.decide(self.h.idea,'derived-one','video_brief',child_sub['submission_id'],'reaffirm')
        # Lifecycle actions require their own scoped authorization; a reported
        # external change invalidates old publication state without deleting history.
        with tempfile.TemporaryDirectory() as tmp:
            action_tree=Path(tmp)/'fixture';shutil.copytree(self.h.idea,action_tree)
            decision=next(c['decision_event'] for c in video.status(action_tree,'vid-one')['cycles'] if c['step']=='lifecycle_cycle' and c['cycle_id']=='review-1')
            ls={'target':'fictional video address','details':'fictional deletion','timing':None}
            with self.assertRaises(ValueError):video.authorize_lifecycle_action(action_tree,'vid-one','review-1',delete_plan['submission_id'],decision,'update','human','account',ls)
            with self.assertRaises(ValueError):video.authorize_lifecycle_action(action_tree,'vid-one','review-1',delete_plan['submission_id'],decision+1,'delete','human','account',ls)
            with self.assertRaises(ValueError):video.authorize_lifecycle_action(action_tree,'vid-one','review-1',delete_plan['submission_id'],decision,'delete','human','account',{'target':'x'})
            failed=video.authorize_lifecycle_action(action_tree,'vid-one','review-1',delete_plan['submission_id'],decision,'delete','human','account',ls)
            video.check_lifecycle_action(action_tree,'vid-one',failed['action_id'])
            command=[sys.executable,str(ROOT/'video_candidate_cli.py'),'call','--idea-dir',str(action_tree),
                     '--operation','record-lifecycle-action','--args-json',json.dumps({'video':'vid-one','action_id':failed['action_id'],'outcome':'failed','evidence':'fictional failed action'})]
            called=subprocess.run(command,capture_output=True,text=True)
            self.assertEqual(called.returncode,0,called.stderr)
            self.assertFalse(json.loads(called.stdout)['result']['publication_review_required'])
            action=video.authorize_lifecycle_action(action_tree,'vid-one','review-1',delete_plan['submission_id'],decision,'delete','human','account',ls)
            with self.assertRaises(ValueError):video.record_lifecycle_action(action_tree,'vid-one',action['action_id'],'completed','')
            result=video.record_lifecycle_action(action_tree,'vid-one',action['action_id'],'completed','fictional human report')
            self.assertTrue(result['publication_review_required']);self.assertIsNone(result['verification_issue'])
            self.assertEqual(video.status(action_tree,'vid-one')['steps']['human_publication_action']['state'],'needs_review')
            with closing(sqlite3.connect(action_tree/'workflow.db')) as c:
                self.assertEqual(c.execute("SELECT status FROM video_records WHERE video_id='derived-one'").fetchone()[0],'needs_review')
                self.assertEqual(c.execute('SELECT outcome FROM video_actions WHERE id=?',(publish,)).fetchone()[0],'completed')
            with self.assertRaises(ValueError):video.reaffirm_publication_report(action_tree,'vid-one',publish,publish_event,package['submission_id'],package_decision,'old evidence cannot resolve later deletion')
            with self.assertRaises(ValueError):video.record_publication_observation(action_tree,'vid-one',package['submission_id'],package_decision+1,'human','account','fictional observation','reviewed')
            observed=video.record_publication_observation(action_tree,'vid-one',package['submission_id'],package_decision,'human','account','fictional observation after restoration','reviewed observation')
            self.assertEqual(observed['evidence_source'],'human_reported_not_independently_verified')
            self.assertEqual(video.status(action_tree,'vid-one')['steps']['human_publication_action']['state'],'confirmed_published')
            self.assertTrue(all(c['state']=='needs_review' for c in video.status(action_tree,'vid-one')['cycles']))
        # Build a second-generation fictional video and verify transitive flagging.
        with tempfile.TemporaryDirectory() as tmp:
            tree=Path(tmp)/'fixture';shutil.copytree(self.h.idea,tree);child='derived-one'
            def child_submit(step,content=None):
                rel=graph['workflow']['artifact_root'].format(video_id=child)+'/'+graph['steps'][step]['output']
                p=tree/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content if content is not None else 'Fictional child '+step)
                media=None
                if step in video.MEDIA_STEPS:
                    f=tree/'05-videos'/child/'mock-media'/(step+'.bin');f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(('child '+step).encode())
                    media=[{'relative_path':f.relative_to(tree).as_posix(),'media_type':'application/octet-stream'}]
                return video.submit(tree,child,step,p,media)
            def child_approve(step,sub,**kwargs):return video.decide(tree,child,step,sub['submission_id'],'approve',**kwargs)
            for step in ('video_research','outline'):
                sub=child_submit(step);child_approve(step,sub)
            video.authorize_script(tree,child);script2=child_submit('script_candidate')
            fact=child_submit('script_fact_review');child_approve('script_fact_review',fact)
            video.approve_script(tree,child,script2['submission_id'],fact['submission_id'])
            plan2=child_submit('production_plan');child_approve('production_plan',plan2,components={'visual_assets':False,'voice_narration':False,'thumbnail':False})
            video.authorize_production(tree,child,['edit'])
            for component in ('visual_assets','voice_narration','thumbnail'):video.skip_component(tree,child,component,'not applicable in fixture')
            breakdown2=child_submit('edit_breakdown');child_approve('edit_breakdown',breakdown2)
            rough2=child_submit('rough_cut');child_approve('rough_cut',rough2)
            final2=child_submit('final_candidate');reports2={}
            for step in ('final_fact_review','rights_review','accessibility_review'):
                report2=child_submit(step);child_approve(step,report2);reports2[step]=report2['submission_id']
            video.approve_render(tree,child,final2['submission_id'],reports2,True,True,'fictional review')
            copy2=child_submit('publishing_copy');child_approve('publishing_copy',copy2)
            for step in ('package_fact_review','package_rights_review','package_accessibility_review'):
                report2=child_submit(step);child_approve(step,report2)
            video.record_package_preflight(tree,child,True,True,'fictional review')
            package2=child_submit('publishing_package',json.dumps(video.expected_package(tree,child)));child_approve('publishing_package',package2)
            publication2=video.authorize_human_action(tree,child,'publish','fictional human','fictional account',settings)
            video.record_human_action(tree,child,publication2,'completed','fictional publication report')
            video.start_cycle(tree,child,'lifecycle_cycle','child-repurpose')
            rel=graph['workflow']['artifact_root'].format(video_id=child)+'/'+graph['steps']['lifecycle_cycle']['output'].format(cycle_id='child-repurpose')
            p=tree/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('Fictional child repurpose decision')
            sub=video.submit_cycle(tree,child,'lifecycle_cycle','child-repurpose',p)
            video.decide_cycle(tree,child,'lifecycle_cycle','child-repurpose',sub['submission_id'],'approve',selected_option='repurpose')
            context2=video.current_derived_source(tree,child,'child-repurpose')
            video.create_derived_video(tree,'grandchild','Fictional grandchild',child,'child-repurpose',context2,'start exploration')
            changed=video.revisit(tree,'vid-one','video_brief','fixture source revisit')
            self.assertEqual(set(changed['derived_videos_needing_review']),{'derived-one','grandchild'})
            with closing(sqlite3.connect(tree/'workflow.db')) as c:
                statuses=dict(c.execute("SELECT video_id,status FROM video_records WHERE video_id IN ('derived-one','grandchild')").fetchall())
                self.assertEqual(statuses,{'derived-one':'needs_review','grandchild':'needs_review'})
                self.assertEqual(c.execute('SELECT outcome FROM video_actions WHERE id=?',(publication2,)).fetchone()[0],'completed')
            self.assertEqual(video.status(tree,'grandchild')['status'],'needs_review')
        # Exercise combined parent drift and cycle rejection on a disposable copy.
        with tempfile.TemporaryDirectory() as tmp:
            copied=Path(tmp)/'fixture';shutil.copytree(self.h.idea,copied)
            video.start_cycle(copied,'vid-one','analysis_cycle','combined')
            combined_rel=graph['workflow']['artifact_root'].format(video_id='vid-one')+'/'+graph['steps']['analysis_cycle']['output'].format(cycle_id='combined')
            combined_file=copied/combined_rel;combined_file.parent.mkdir(parents=True,exist_ok=True);combined_file.write_text('Fictional combined failure')
            combined_sub=video.submit_cycle(copied,'vid-one','analysis_cycle','combined',combined_file)
            video.decide_cycle(copied,'vid-one','analysis_cycle','combined',combined_sub['submission_id'],'reject')
            self.h.run_cmd('decide','--idea-dir',str(copied),'--decision','revisit','--target','content_ideation','--round-id','round-0001')
            flagged=video.status(copied,'vid-one');self.assertEqual(flagged['status'],'paused')
            self.assertEqual(flagged['steps']['human_publication_action']['state'],'needs_review')
            self.h.run_cmd('decide','--idea-dir',str(copied),'--step','content_ideation','--round-id','round-0001','--decision','reaffirm')
            source=video.current_parent_source(copied,'vid-one')['current_source']
            inputs={k:v['submission_id'] for k,v in source['parent_inputs'].items()}
            self.assertTrue(video.reaffirm_parent_source(copied,'vid-one',source['selection_event_id'],source['workbook_sha256'],inputs,'review parent')['still_paused'])
            video.resume_rejected_cycle(copied,'vid-one','analysis_cycle','combined',combined_sub['submission_id'],'resume cycle review')
            with self.assertRaises(ValueError):video.decide_cycle(copied,'vid-one','analysis_cycle','combined',combined_sub['submission_id'],'changes')
            self.assertEqual(video.status(copied,'vid-one')['steps']['human_publication_action']['state'],'needs_review')
        video.start_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one')
        rel=graph['workflow']['artifact_root'].format(video_id='vid-one')+'/'+graph['steps']['analysis_cycle']['output'].format(cycle_id='rejected-one')
        cycle_file=self.h.idea/rel;cycle_file.parent.mkdir(parents=True,exist_ok=True);cycle_file.write_text('Fictional rejected analysis')
        rejected=video.submit_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',cycle_file)
        reject_event=video.decide_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',rejected['submission_id'],'reject')
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute("SELECT status FROM video_records WHERE video_id='derived-one'").fetchone()[0],'needs_review')
        with self.assertRaises(ValueError):video.resume_rejected_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',rejected['submission_id']+1,'revise')
        with self.assertRaises(ValueError):video.resume_rejected_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',rejected['submission_id'],'')
        recovered=video.resume_rejected_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',rejected['submission_id'],'review rejected analysis')
        self.assertTrue(recovered['requires_changes_decision']);self.assertFalse(recovered['approval_or_authorization_granted'])
        with self.assertRaises(ValueError):video.submit_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',cycle_file)
        with self.assertRaises(ValueError):video.decide_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',rejected['submission_id'],'reaffirm')
        video.decide_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',rejected['submission_id'],'changes')
        cycle_file.write_text('Revised fictional analysis')
        revision=video.submit_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',cycle_file)
        self.assertEqual(revision['version'],2)
        video.decide_cycle(self.h.idea,'vid-one','analysis_cycle','rejected-one',revision['submission_id'],'approve')
        video.reaffirm_derived_source(self.h.idea,'derived-one',source_context,'reviewed source after pause')
        video.decide(self.h.idea,'derived-one','video_brief',child_sub['submission_id'],'reaffirm')
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute('SELECT event_type FROM video_events WHERE id=?',(reject_event,)).fetchone()[0],'reject')
        self.assertEqual(len(video.status(self.h.idea,'vid-one')['human_actions']),4)
        media_path.write_bytes(b'changed after authorization')
        late_event=video.record_human_action(self.h.idea,'vid-one',late_upload,'completed','fixture reports late upload')
        after_late=video.status(self.h.idea,'vid-one')
        self.assertEqual(after_late['steps']['human_publication_action']['state'],'needs_review')
        self.assertTrue(all(c['state']=='needs_review' for c in after_late['cycles']))
        with self.assertRaises(ValueError):video.check_distribution_action(self.h.idea,'vid-one',pending['action_id'])
        stale=video.record_distribution_action(self.h.idea,'vid-one',pending['action_id'],'completed','fictional report of earlier action')
        self.assertTrue(stale['verification_issue']);self.assertEqual(stale['evidence_source'],'human_reported_not_independently_verified')
        dist_actions=video.status(self.h.idea,'vid-one')['distribution_actions']
        self.assertEqual(len(dist_actions),2);self.assertEqual(dist_actions[1]['outcome'],'completed')
        self.assertTrue(dist_actions[1]['verification_issue'])
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            details=json.loads(c.execute('SELECT details FROM video_events WHERE id=?',(late_event,)).fetchone()[0])
            self.assertIn('media changed',details['verification_issue'].lower())
            self.assertEqual(c.execute('SELECT outcome FROM video_actions WHERE id=?',(late_upload,)).fetchone()[0],'completed')
        args=(self.h.idea,'vid-one',publish,publish_event,package['submission_id'],package_decision)
        with self.assertRaises(ValueError):video.reaffirm_publication_report(*args,note='reviewed')
        media_path.write_bytes(original)
        with self.assertRaises(ValueError):video.reaffirm_publication_report(*args,note='')
        with self.assertRaises(ValueError):video.reaffirm_publication_report(self.h.idea,'vid-one',late_upload,publish_event,package['submission_id'],package_decision,'wrong action')
        with self.assertRaises(ValueError):video.reaffirm_publication_report(self.h.idea,'vid-one',publish,publish_event,package['submission_id'],package_decision+1,'stale decision')
        reaffirmed=video.reaffirm_publication_report(*args,note='Reviewed fictional human report and exact package')
        self.assertEqual(reaffirmed['evidence_source'],'human_reported_not_independently_verified')
        restored=video.status(self.h.idea,'vid-one')
        self.assertEqual(restored['steps']['human_publication_action']['state'],'confirmed_published')
        self.assertTrue(all(c['state']=='needs_review' for c in restored['cycles']))
        with self.assertRaises(ValueError):video.reaffirm_distribution_skip(self.h.idea,'vid-one','skip-1',skipped['event_id']+1,'review')
        retained_skip=video.reaffirm_distribution_skip(self.h.idea,'vid-one','skip-1',skipped['event_id'],'reviewed skipped distribution')
        self.assertFalse(retained_skip['external_action_authorized'])
        with self.assertRaises(ValueError):video.reaffirm_publication_report(*args,note='duplicate')
        media_path.unlink()
        revisit=video.revisit(self.h.idea,'vid-one','final_candidate',note='replace missing fixture media')
        self.assertTrue(revisit['media_issue'])
        replacement=submit_graph('final_candidate',media_bytes=b'new replacement fixture bytes')
        self.assertNotEqual(replacement['media_references'][0]['sha256'],final['media_references'][0]['sha256'])
        self.assertEqual(replacement['version'],3)
        with self.assertRaises(ValueError):video.approve_render(self.h.idea,'vid-one',replacement['submission_id'],reports,True,True,'old reports cannot approve replacement')
        # Rebuild a changed package and reopen publication without rewriting history.
        with tempfile.TemporaryDirectory() as tmp:
            tree=Path(tmp)/'fixture';shutil.copytree(self.h.idea,tree)
            def revised_submit(step,content=None):
                rel=graph['workflow']['artifact_root'].format(video_id='vid-one')+'/'+graph['steps'][step]['output']
                p=tree/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(content if content is not None else 'Fictional revised '+step)
                return video.submit(tree,'vid-one',step,p)
            new_reports={}
            for step in ('final_fact_review','rights_review','accessibility_review'):
                video.decide(tree,'vid-one',step,reports[step],'changes')
                new_report=revised_submit(step);video.decide(tree,'vid-one',step,new_report['submission_id'],'approve');new_reports[step]=new_report['submission_id']
            video.approve_render(tree,'vid-one',replacement['submission_id'],new_reports,True,True,'fictional revised review')
            video.decide(tree,'vid-one','publishing_copy',copy['submission_id'],'reaffirm')
            before=video.status(tree,'vid-one')
            for step in ('package_fact_review','package_rights_review','package_accessibility_review'):
                video.decide(tree,'vid-one',step,before['steps'][step]['submission_id'],'changes')
                new_report=revised_submit(step);video.decide(tree,'vid-one',step,new_report['submission_id'],'approve')
            video.record_package_preflight(tree,'vid-one',True,True,'revised fictional preflight')
            video.decide(tree,'vid-one','publishing_package',package['submission_id'],'changes')
            package3=revised_submit('publishing_package',json.dumps(video.expected_package(tree,'vid-one')))
            package3_decision=video.decide(tree,'vid-one','publishing_package',package3['submission_id'],'approve')
            with self.assertRaises(ValueError):video.reopen_human_publication(tree,'vid-one',package3['submission_id'],package3_decision+1,'wrong decision')
            reopened=video.reopen_human_publication(tree,'vid-one',package3['submission_id'],package3_decision,'reviewed current package and historical action')
            self.assertFalse(reopened['external_action_authorized']);self.assertGreater(reopened['historical_actions_retained'],0)
            self.assertNotEqual(video.status(tree,'vid-one')['steps']['human_publication_action']['state'],'confirmed_published')
            with self.assertRaises(ValueError):video.start_cycle(tree,'vid-one','analysis_cycle','not-yet')
            with closing(sqlite3.connect(tree/'workflow.db')) as c:
                self.assertEqual(c.execute('SELECT outcome FROM video_actions WHERE id=?',(publish,)).fetchone()[0],'completed')
            new_publish=video.authorize_human_action(tree,'vid-one','publish','fixture human','fixture channel',settings)
            video.record_human_action(tree,'vid-one',new_publish,'completed','fictional new human publication report')
            self.assertEqual(video.status(tree,'vid-one')['steps']['human_publication_action']['state'],'confirmed_published')
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            saved=json.loads(c.execute('SELECT reference_json FROM video_media WHERE submission_id=?',(final['submission_id'],)).fetchone()[0])
            self.assertEqual(saved,final['media_references'][0])
        video.revisit(self.h.idea,'vid-one','production_plan')
        after=video.status(self.h.idea,'vid-one')
        self.assertEqual(after['steps']['human_publication_action']['state'],'needs_review')
        self.assertTrue(all(x['state']=='needs_review' for x in after['cycles']))
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute('SELECT outcome FROM video_actions WHERE id=?',(publish,)).fetchone()[0],'completed')

    def test_parent_revisit_flags_video_before_reuse(self):
        self.start();brief=self.submit('video_brief');self.approve('video_brief',brief)
        self.h.cmd('decide','--decision','revisit','--target','brand_package')
        state=video.status(self.h.idea,'vid-one')
        self.assertEqual(state['status'],'needs_review');self.assertEqual(state['steps']['video_brief']['state'],'needs_review')
        with self.assertRaises(ValueError):self.submit('video_research')
    def test_parent_source_reaffirmation_requires_exact_current_source_and_downstream_review(self):
        self.start();brief=self.submit('video_brief');self.approve('video_brief',brief)
        research=self.submit('video_research');self.approve('video_research',research)
        self.h.cmd('decide','--decision','revisit','--target','content_ideation','--round-id','round-0001')
        self.assertEqual(video.status(self.h.idea,'vid-one')['status'],'needs_review')
        with self.assertRaises(ValueError):video.current_parent_source(self.h.idea,'vid-one')
        self.h.round_decide('round-0001','reaffirm')
        source=video.current_parent_source(self.h.idea,'vid-one')['current_source']
        inputs={k:v['submission_id'] for k,v in source['parent_inputs'].items()}
        args=(self.h.idea,'vid-one',source['selection_event_id'],source['workbook_sha256'],inputs)
        with self.assertRaises(ValueError):video.reaffirm_parent_source(*args,note='')
        with self.assertRaises(ValueError):video.reaffirm_parent_source(self.h.idea,'vid-one',source['selection_event_id']+1,source['workbook_sha256'],inputs,'reviewed')
        with self.assertRaises(ValueError):video.reaffirm_parent_source(self.h.idea,'vid-one',source['selection_event_id'],'0'*64,inputs,'reviewed')
        with self.assertRaises(ValueError):video.reaffirm_parent_source(self.h.idea,'vid-one',source['selection_event_id'],source['workbook_sha256'],{},'reviewed')
        # An intervening parent decision invalidates even a previously inspected source.
        self.h.cmd('decide','--decision','revisit','--target','content_ideation','--round-id','round-0001')
        self.h.round_decide('round-0001','reaffirm')
        with self.assertRaises(ValueError):video.reaffirm_parent_source(*args,note='stale review')
        source=video.current_parent_source(self.h.idea,'vid-one')['current_source']
        inputs={k:v['submission_id'] for k,v in source['parent_inputs'].items()}
        result=video.reaffirm_parent_source(self.h.idea,'vid-one',source['selection_event_id'],source['workbook_sha256'],inputs,note='Reviewed current selection and parent context')
        self.assertTrue(result['downstream_review_required'])
        st=video.status(self.h.idea,'vid-one');self.assertEqual(st['status'],'active')
        self.assertEqual(st['steps']['video_brief']['state'],'needs_review')
        self.assertEqual(st['steps']['video_research']['state'],'needs_review')
        with self.assertRaises(ValueError):video.decide(self.h.idea,'vid-one','video_research',research['submission_id'],'reaffirm')
        video.decide(self.h.idea,'vid-one','video_brief',brief['submission_id'],'reaffirm')
        video.decide(self.h.idea,'vid-one','video_research',research['submission_id'],'reaffirm')
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            details=json.loads(c.execute('SELECT details FROM video_events WHERE id=?',(result['event_id'],)).fetchone()[0])
            self.assertNotEqual(details['previous_source']['selection_event'],details['current_source']['selection_event_id'])

    def test_parent_reselection_cannot_rebind_a_deselected_video(self):
        self.start()
        self.h.cmd('decide','--decision','revisit','--target','content_ideation','--round-id','round-0001')
        video.status(self.h.idea,'vid-one')
        self.h.round_decide('round-0001','changes')
        self.h.write_round('round-0001',base.workbook([base.ROW,('ID-2','Other','Need','Angle','Source','Risk',None)]))
        self.h.round_decide('round-0001','approve','--select','ID-2')
        with self.assertRaises(ValueError):video.current_parent_source(self.h.idea,'vid-one')
        with self.assertRaises(ValueError):video.reaffirm_parent_source(self.h.idea,'vid-one',1,'0'*64,{},'attempt')
        self.assertEqual(video.status(self.h.idea,'vid-one')['status'],'needs_review')

    def test_explicit_resume_of_rejected_step_only_allows_revision(self):
        self.start();brief=self.submit('video_brief')
        reject=video.decide(self.h.idea,'vid-one','video_brief',brief['submission_id'],'reject')
        with self.assertRaises(ValueError):video.resume_rejected_step(self.h.idea,'vid-one','video_brief',brief['submission_id']+1,'revise')
        with self.assertRaises(ValueError):video.resume_rejected_step(self.h.idea,'vid-one','video_brief',brief['submission_id'],'')
        self.h.cmd('decide','--decision','pause','--note','fixture pause')
        with self.assertRaises(ValueError):video.resume_rejected_step(self.h.idea,'vid-one','video_brief',brief['submission_id'],'revise')
        self.h.cmd('decide','--decision','resume')
        resumed=video.resume_rejected_step(self.h.idea,'vid-one','video_brief',brief['submission_id'],'Revise the rejected brief')
        self.assertFalse(resumed['approval_or_authorization_granted'])
        status=video.status(self.h.idea,'vid-one');self.assertEqual(status['status'],'active')
        self.assertEqual(status['steps']['video_brief']['state'],'changes_requested')
        self.assertEqual(status['steps']['authorize_script_drafting']['state'],'not_started')
        with self.assertRaises(ValueError):video.decide(self.h.idea,'vid-one','video_brief',brief['submission_id'],'approve')
        new=self.submit('video_brief');self.assertEqual(new['version'],2);self.approve('video_brief',new)
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute('SELECT event_type FROM video_events WHERE id=?',(reject,)).fetchone()[0],'reject')

    def test_parent_revisit_does_not_unpause_rejected_video(self):
        self.start();brief=self.submit('video_brief')
        video.decide(self.h.idea,'vid-one','video_brief',brief['submission_id'],'reject')
        self.h.cmd('decide','--decision','revisit','--target','content_ideation','--round-id','round-0001')
        st=video.status(self.h.idea,'vid-one')
        self.assertEqual(st['status'],'paused');self.assertEqual(st['steps']['video_brief']['state'],'rejected')
        video.status(self.h.idea,'vid-one')
        with closing(sqlite3.connect(self.h.idea/'workflow.db')) as c:
            self.assertEqual(c.execute("SELECT count(*) FROM video_events WHERE event_type='parent_needs_review'").fetchone()[0],1)
        self.h.round_decide('round-0001','reaffirm')
        with self.assertRaises(ValueError):video.resume_rejected_step(self.h.idea,'vid-one','video_brief',brief['submission_id'],'cannot bypass changed selection')
        self.assertEqual(video.status(self.h.idea,'vid-one')['status'],'paused')
        source=video.current_parent_source(self.h.idea,'vid-one')['current_source']
        inputs={k:v['submission_id'] for k,v in source['parent_inputs'].items()}
        reaffirmed=video.reaffirm_parent_source(self.h.idea,'vid-one',source['selection_event_id'],source['workbook_sha256'],inputs,'reviewed parent')
        self.assertTrue(reaffirmed['still_paused'])
        self.assertEqual(video.status(self.h.idea,'vid-one')['steps']['video_brief']['state'],'rejected')
        video.resume_rejected_step(self.h.idea,'vid-one','video_brief',brief['submission_id'],'revise rejected brief')
        revised=self.submit('video_brief');self.approve('video_brief',revised)

    def test_rejected_research_with_changed_parent_needs_upstream_review(self):
        self.start();brief=self.submit('video_brief');self.approve('video_brief',brief)
        research=self.submit('video_research');video.decide(self.h.idea,'vid-one','video_research',research['submission_id'],'reject')
        self.h.cmd('decide','--decision','revisit','--target','content_ideation','--round-id','round-0001')
        st=video.status(self.h.idea,'vid-one')
        self.assertEqual(st['status'],'paused');self.assertEqual(st['steps']['video_brief']['state'],'needs_review')
        self.assertEqual(st['steps']['video_research']['state'],'rejected')
        self.h.round_decide('round-0001','reaffirm')
        src=video.current_parent_source(self.h.idea,'vid-one')['current_source']
        inputs={k:v['submission_id'] for k,v in src['parent_inputs'].items()}
        video.reaffirm_parent_source(self.h.idea,'vid-one',src['selection_event_id'],src['workbook_sha256'],inputs,'parent reviewed')
        video.resume_rejected_step(self.h.idea,'vid-one','video_research',research['submission_id'],'revise research')
        with self.assertRaises(ValueError):self.submit('video_research')
        video.decide(self.h.idea,'vid-one','video_brief',brief['submission_id'],'reaffirm')
        revision=self.submit('video_research');self.assertEqual(revision['version'],2);self.approve('video_research',revision)

    def test_tamper_and_marker_fail_closed(self):
        self.start();sub=self.submit('video_brief');(self.h.idea/sub['snapshot_path']).write_text('tampered')
        with self.assertRaises(ValueError):self.approve('video_brief',sub)
        (self.h.idea/'video-graph/graph-approval.json').write_text('{}')
        with self.assertRaises(ValueError):video.status(self.h.idea,'vid-one')
        (self.h.idea/video.MARKER).unlink()
        with self.assertRaises(ValueError):video.status(self.h.idea,'vid-one')

if __name__=='__main__':unittest.main()
