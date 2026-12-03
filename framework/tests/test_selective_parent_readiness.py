"""Actual parent-workflow fixture checks with no external operations."""
import copy
import sqlite3
import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime';sys.path.insert(0,str(RUNTIME))
import selective_parent_readiness as readiness
from test_selective_validate import inventory
import test_idea_workflow as fixture


class ParentReadinessTests(unittest.TestCase):
    def setUp(self):
        self.case = fixture.IdeaWorkflowTests('test_isolation_collision_and_safe_paths'); self.case.setUp()
        self.root = self.case.start()

    def tearDown(self): self.case.tearDown()

    def test_unapproved_prerequisite_is_blocked_then_exact_snapshot_verified(self):
        result = readiness.inspect(inventory(self.root), self.root, 'audience_research')
        self.assertEqual(result['status'], 'blocked')
        self.assertIn('initial_channel_brief', result['blocked_recorded_prerequisites'])
        self.case.submit(self.root, 'initial_channel_brief', '01-strategy/initial-brief.md', 'fictional')
        self.case.approve('initial_channel_brief')
        inv = inventory(self.root)
        result = readiness.inspect(inv, self.root, 'audience_research')
        self.assertEqual(result['status'], 'recorded_prerequisites_verified_not_task_authorization')
        snapshot = result['recorded_prerequisites'][0]['path']
        path = self.root/snapshot; before=path.read_bytes(); path.write_bytes(b'tampered')
        result = readiness.inspect(inv, self.root, 'audience_research')
        self.assertEqual(result['status'], 'blocked');self.assertEqual(result['recorded_prerequisites'][0]['local_status'], 'different')
        path.unlink();result = readiness.inspect(inv, self.root, 'audience_research')
        self.assertEqual(result['recorded_prerequisites'][0]['local_status'], 'missing_or_unsafe')
        path.write_bytes(before)
        other = copy.deepcopy(inv);next(e for e in other['files'] if e['path']==snapshot)['sha256'] = '0'*64
        obj = next(e for e in other['files'] if e['path']==snapshot)['objects'][0];obj['sha256']='0'*64
        result = readiness.inspect(other, self.root, 'audience_research')
        self.assertEqual(result['recorded_prerequisites'][0]['inventory_status'], 'different')

    def test_core_tampering_sidecar_and_unknown_step_fail_closed(self):
        inv = inventory(self.root)
        with self.assertRaisesRegex(ValueError, 'Unknown parent'):readiness.inspect(inv,self.root,'invalid')
        side=self.root/'workflow.db-wal';side.write_bytes(b'')
        with self.assertRaisesRegex(ValueError, 'sidecars'):readiness.inspect(inv,self.root,'initial_channel_brief')
        side.unlink();graph=self.root/'graph/workflow.yaml';graph.write_bytes(graph.read_bytes()+b'tamper')
        with self.assertRaisesRegex(ValueError, 'Core file changed'):readiness.inspect(inv,self.root,'initial_channel_brief')

    def test_absent_prerequisite_in_inventory_and_specialized_step(self):
        self.case.submit(self.root, 'initial_channel_brief', '01-strategy/initial-brief.md', 'fictional')
        self.case.approve('initial_channel_brief')
        inv = inventory(self.root)
        result = readiness.inspect(inv, self.root, 'audience_research')
        snapshot = result['recorded_prerequisites'][0]['path']
        inv['files'] = [entry for entry in inv['files'] if entry['path'] != snapshot]
        result = readiness.inspect(inv, self.root, 'audience_research')
        self.assertEqual(result['status'], 'blocked')
        self.assertEqual(result['recorded_prerequisites'][0]['inventory_status'], 'missing')
        with self.assertRaisesRegex(ValueError, 'specialized ideation'):
            readiness.inspect(inv, self.root, 'content_ideation_phase')

    def test_specialized_runnable_ideation_fails_closed(self):
        import test_ideation
        case = test_ideation.IdeationFlow('test_v05_requires_approval_and_pinned_guidance')
        case.setUp()
        try:
            with self.assertRaisesRegex(ValueError, 'specialized ideation'):
                readiness.inspect(inventory(case.idea), case.idea, 'content_ideation')
        finally:
            case.tearDown()

    def test_missing_guidance_inventory_entry_fails_closed(self):
        inv = inventory(self.root)
        graph = readiness.parent.yaml.safe_load((self.root/'graph/workflow.yaml').read_text())
        guidance = (Path('graph')/graph['workflow']['guidance']['path']).as_posix()
        inv['files'] = [entry for entry in inv['files'] if entry['path'] != guidance]
        with self.assertRaisesRegex(ValueError, 'recorded guidance'):
            readiness.inspect(inv, self.root, 'initial_channel_brief')

    def test_malformed_database_fails_closed(self):
        database = self.root/'workflow.db'
        database.write_bytes(b'not a sqlite database')
        with self.assertRaises(sqlite3.DatabaseError):
            readiness.inspect(inventory(self.root), self.root, 'initial_channel_brief')

    def test_preflight_does_not_write_and_restores_helper_globals(self):
        inv = inventory(self.root)
        roots = (readiness.parent.IDEA_ROOT, readiness.parent.SNAP_ROOT, readiness.parent.OUTPUT_ROOT)
        readiness.inspect(inv, self.root, 'initial_channel_brief')
        self.assertEqual(inventory(self.root), inv)
        self.assertEqual((readiness.parent.IDEA_ROOT, readiness.parent.SNAP_ROOT, readiness.parent.OUTPUT_ROOT), roots)
        self.assertFalse(any((self.root/('workflow.db'+s)).exists() for s in ('-wal', '-shm', '-journal')))

    def test_video_enabled_workflow_is_explicitly_unsupported(self):
        with sqlite3.connect(self.root/'workflow.db') as con:
            con.execute('create table video_meta(version text)')
        with self.assertRaisesRegex(ValueError, 'Video-enabled'):
            readiness.inspect(inventory(self.root), self.root, 'initial_channel_brief')

    def test_paused_workflow_is_blocked(self):
        with sqlite3.connect(self.root/'workflow.db') as con:
            con.execute("update helper_runs set paused=1, pause_reason='fixture'")
        result=readiness.inspect(inventory(self.root),self.root,'initial_channel_brief')
        self.assertIn('workflow_paused',result['blocked_recorded_prerequisites'])


if __name__ == '__main__':unittest.main()
