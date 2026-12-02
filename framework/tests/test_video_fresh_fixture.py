import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import hashlib
import json
import multiprocessing
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
import video_fresh_fixture as fresh
import video_fresh_inspect as inspection
import video_workflow_fixture as video
import test_ideation as base


def race_worker(team,barrier,queue):
    original=fresh._promote_noreplace
    def synchronized(stage,destination):
        barrier.wait(timeout=30)
        return original(stage,destination)
    try:
        with patch.object(fresh,'_promote_noreplace',side_effect=synchronized):
            result=fresh.create_fresh_fixture(team,'same-idea','Fictional race')
        queue.put(('ok',str(result)))
    except Exception as exc:
        queue.put(('error',str(exc)))


def interrupt_worker(team,slug,phase,connection):
    original=fresh._promote_noreplace
    def stop_at_boundary(stage,destination):
        if phase=='after':original(stage,destination)
        connection.send(str(stage))
        connection.recv()  # Parent kills this disposable worker at the boundary.
        if phase=='before':original(stage,destination)
    with patch.object(fresh,'_promote_noreplace',side_effect=stop_at_boundary):
        fresh.create_fresh_fixture(team,slug,'Fictional interrupted setup')


class FreshVideoFixtureTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.team=Path(self.tmp.name)/'team';self.w=self.team/'workflow';self.w.mkdir(parents=True)
        for f in ('workflow_helper.py','workflow_log.py','branding_review.py','ideation_review.py','framework_paths.py'):shutil.copy(ROOT/f,self.w/f)
        shutil.copytree(ROOT.parent/'workflows',self.w/'workflow-versions')
        (self.team/fresh.TEAM_MARKER).write_text(fresh.TEAM_MARKER_TEXT)
    def tearDown(self):self.tmp.cleanup()
    def test_new_idea_has_one_db_and_both_pins_no_video(self):
        idea=fresh.create_fresh_fixture(self.team,'fresh-sky','Fresh fictional sky')
        self.assertTrue((idea/'graph/workflow.yaml').is_file());self.assertTrue((idea/'video-graph/workflow.yaml').is_file())
        self.assertEqual(len(list(idea.rglob('*.db'))),1)
        with closing(sqlite3.connect(idea/'workflow.db')) as con:
            self.assertEqual(con.execute('SELECT count(*) FROM fixture_videos').fetchone()[0],0)
            self.assertEqual(con.execute('SELECT count(*) FROM helper_ideation_rounds').fetchone()[0],0)
            self.assertEqual(con.execute("SELECT state FROM helper_steps WHERE step='initial_channel_brief'").fetchone()[0],'in_progress')
        r=subprocess.run([sys.executable,str(self.w/'workflow_helper.py'),'status','--idea','fresh-sky'],cwd=self.team,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(json.loads(r.stdout)['graph_version'],'0.5.0')
    def test_fresh_fixture_through_parent_selection_and_video_brief(self):
        idea=fresh.create_fresh_fixture(self.team,'fresh-sky','Fictional fresh idea')
        h=base.IdeationFlow('test_manual_rounds_selection_and_revisions')
        h.root=self.team;h.w=self.w;h.idea=idea
        # The parent test utility addresses its conventional fixed slug.
        # Use --idea-dir so this exercises the newly promoted fresh directory.
        def cmd(op,*args,ok=True):return h.run_cmd(op,'--idea-dir',str(idea),*args,ok=ok)
        h.cmd=cmd
        h.setup_brand();h.start_round()
        h.write_round('round-0001',base.workbook([base.ROW]))
        h.round_decide('round-0001','approve','--select','ID-1')
        source=video.create_video(idea,'fresh-video','Fictional video','round-0001','ID-1')
        self.assertEqual(source['selected_idea_id'],'ID-1')
        path=idea/'05-videos/fresh-video/01-brief/video-brief.md';path.parent.mkdir(parents=True,exist_ok=True);path.write_text('Fictional brief')
        sub=video.submit(idea,'fresh-video','video_brief',path)
        video.decide(idea,'fresh-video','video_brief',sub['submission_id'],'approve')
        self.assertEqual(video.status(idea,'fresh-video')['steps']['video_brief']['state'],'approved')
        self.assertEqual(video.status(idea,'fresh-video')['steps']['authorize_script_drafting']['state'],'not_started')
    def test_old_fixture_schema_fails_closed_without_migration(self):
        idea=fresh.create_fresh_fixture(self.team,'fresh-sky','Fictional')
        for old_version in ('fixture-v1','fixture-v2'):
            with closing(sqlite3.connect(idea/'workflow.db')) as con:
                con.execute('UPDATE fixture_video_meta SET version=?',(old_version,));con.commit()
            result=inspection.inspect_fixture(self.team,'fresh-sky')
            self.assertFalse(result['checks_passed']);self.assertTrue(any('Unsupported fixture schema' in i for i in result['issues']))
            with closing(sqlite3.connect(idea/'workflow.db')) as con:
                self.assertEqual(con.execute('SELECT version FROM fixture_video_meta').fetchone()[0],old_version)
    def test_refuses_existing_idea_no_adoption(self):
        idea=fresh.create_fresh_fixture(self.team,'fresh-sky','Fresh fictional sky')
        db=idea/'workflow.db';before=hashlib.sha256(db.read_bytes()).hexdigest()
        with self.assertRaises(ValueError):fresh.create_fresh_fixture(self.team,'fresh-sky','Again')
        self.assertEqual(before,hashlib.sha256(db.read_bytes()).hexdigest())
    def test_failed_initialization_retains_separate_stage_and_retry_is_fresh(self):
        with patch.object(fresh.video,'init_fixture',side_effect=RuntimeError('fixture interruption')):
            with self.assertRaises(RuntimeError) as exc:fresh.create_fresh_fixture(self.team,'fresh-sky','Fresh fictional sky')
        self.assertFalse((self.team/'ideas'/'fresh-sky').exists())
        stages=list((self.team/'ideas').glob(fresh.STAGING_PREFIX+'*'));self.assertEqual(len(stages),1)
        self.assertIn(str(stages[0]),str(exc.exception))
        self.assertTrue((stages[0]/'workflow.db').exists())
        result=inspection.inspect_fixture(self.team,stages[0].name)
        self.assertFalse(result['checks_passed']);self.assertTrue(result['issues'])
        fresh.create_fresh_fixture(self.team,'fresh-sky','Retry')
        self.assertTrue(stages[0].exists());self.assertTrue(inspection.inspect_fixture(self.team,'fresh-sky')['checks_passed'])
    def test_destination_race_never_overwrites_and_keeps_stage(self):
        original=fresh._promote_noreplace
        def race(stage,dest):
            dest.mkdir();(dest/'do-not-touch').write_text('original')
            return original(stage,dest)
        with patch.object(fresh,'_promote_noreplace',side_effect=race):
            with self.assertRaises(RuntimeError):fresh.create_fresh_fixture(self.team,'fresh-sky','Fixture')
        target=self.team/'ideas/fresh-sky'
        self.assertEqual((target/'do-not-touch').read_text(),'original')
        self.assertFalse((target/'workflow.db').exists())
        stages=list((self.team/'ideas').glob(fresh.STAGING_PREFIX+'*'));self.assertEqual(len(stages),1)
        self.assertTrue(inspection.inspect_fixture(self.team,stages[0].name)['checks_passed'])
    @unittest.skipUnless(sys.platform.startswith('linux'),'Linux no-replace rename test')
    def test_concurrent_initializers_atomically_refuse_the_loser(self):
        ctx=multiprocessing.get_context('fork');barrier=ctx.Barrier(2);queue=ctx.Queue()
        processes=[ctx.Process(target=race_worker,args=(self.team,barrier,queue)) for _ in range(2)]
        try:
            for p in processes:p.start()
            for p in processes:p.join(45)
            self.assertTrue(all(not p.is_alive() and p.exitcode==0 for p in processes))
            outcomes=[queue.get(timeout=5) for _ in processes]
            self.assertEqual(sorted(x[0] for x in outcomes),['error','ok'])
            self.assertTrue(inspection.inspect_fixture(self.team,'same-idea')['checks_passed'])
            stages=list((self.team/'ideas').glob(fresh.STAGING_PREFIX+'*'))
            self.assertEqual(len(stages),1);self.assertTrue(inspection.inspect_fixture(self.team,stages[0].name)['checks_passed'])
            self.assertIn(str(stages[0]),next(x[1] for x in outcomes if x[0]=='error'))
        finally:
            for p in processes:
                if p.is_alive():p.terminate();p.join(5)
            queue.close();queue.join_thread()
    @unittest.skipUnless(sys.platform.startswith('linux'),'Linux no-replace rename test')
    def test_killed_process_on_either_side_of_promotion(self):
        ctx=multiprocessing.get_context('fork')
        for phase in ('before','after'):
            with self.subTest(phase=phase):
                slug='interrupted-'+phase;parent_conn,child_conn=ctx.Pipe()
                process=ctx.Process(target=interrupt_worker,args=(self.team,slug,phase,child_conn));process.start();child_conn.close()
                try:
                    self.assertTrue(parent_conn.poll(30),'worker did not reach promotion boundary')
                    stage=Path(parent_conn.recv())
                    process.kill();process.join(10)
                    self.assertFalse(process.is_alive())
                    target=self.team/'ideas'/slug
                    if phase=='before':
                        self.assertFalse(target.exists());self.assertTrue(stage.exists())
                        self.assertTrue(inspection.inspect_fixture(self.team,stage.name)['checks_passed'])
                        fresh.create_fresh_fixture(self.team,slug,'Retry after interruption')
                        self.assertTrue(stage.exists())
                    else:
                        self.assertTrue(target.exists());self.assertFalse(stage.exists())
                        self.assertTrue(inspection.inspect_fixture(self.team,slug)['checks_passed'])
                        with self.assertRaises(ValueError):fresh.create_fresh_fixture(self.team,slug,'No overwrite')
                finally:
                    if process.is_alive():process.kill();process.join(5)
                    parent_conn.close()
    def test_no_atomic_rename_fails_closed_with_stage_retained(self):
        with patch.object(fresh,'_promote_noreplace',side_effect=OSError('not supported')):
            with self.assertRaises(RuntimeError):fresh.create_fresh_fixture(self.team,'fresh-sky','Fixture')
        self.assertFalse((self.team/'ideas/fresh-sky').exists())
        self.assertEqual(len(list((self.team/'ideas').glob(fresh.STAGING_PREFIX+'*'))),1)
    def test_reserved_staging_prefix_is_not_a_user_slug(self):
        with self.assertRaises(ValueError):fresh.create_fresh_fixture(self.team,'fresh-stage-test','Fixture')
    def test_cli_fresh_and_refusal_to_overwrite(self):
        command=[sys.executable,str(ROOT.parent/'experiments'/'video_fixture_cli.py'),'fresh','--team-dir',str(self.team),
                 '--slug','cli-sky','--display-name','Fictional test']
        result=subprocess.run(command,capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertTrue(json.loads(result.stdout)['fixture_only'])
        self.assertTrue((self.team/'ideas/cli-sky/workflow.db').is_file())
        self.assertTrue(inspection.inspect_fixture(self.team,'cli-sky')['checks_passed'])
        check=subprocess.run([sys.executable,str(ROOT.parent/'experiments'/'video_fixture_cli.py'),'inspect-fresh','--team-dir',str(self.team),'--slug','cli-sky'],capture_output=True,text=True)
        self.assertEqual(check.returncode,0,check.stderr)
        self.assertTrue(json.loads(check.stdout)['result']['checks_passed'])
        before=hashlib.sha256((self.team/'ideas/cli-sky/workflow.db').read_bytes()).hexdigest()
        result=subprocess.run(command,capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertEqual(before,hashlib.sha256((self.team/'ideas/cli-sky/workflow.db').read_bytes()).hexdigest())
    def test_refuses_symlinked_ideas_directory(self):
        outside=Path(self.tmp.name)/'outside';outside.mkdir()
        (self.team/'ideas').symlink_to(outside,target_is_directory=True)
        with self.assertRaises(ValueError):fresh.create_fresh_fixture(self.team,'fresh-sky','Fictional')
        with self.assertRaises(ValueError):inspection.inspect_fixture(self.team,'fresh-sky')
        self.assertEqual(list(outside.iterdir()),[])
    def test_requires_explicit_test_marker(self):
        (self.team/fresh.TEAM_MARKER).unlink()
        with self.assertRaises(ValueError):fresh.create_fresh_fixture(self.team,'fresh-sky','Fresh fictional sky')
        self.assertFalse((self.team/'ideas'/'fresh-sky').exists())

if __name__=='__main__':unittest.main()
