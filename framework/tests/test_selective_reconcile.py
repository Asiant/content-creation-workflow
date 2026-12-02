"""Review-only reconciliation using explicitly supplied fictional metadata."""
import copy
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
import selective_reconcile as reconcile
import selective_workspace as ws


def entry(path, content, fid):
    digest = hashlib.sha256(content).hexdigest()
    return {'path': path, 'size': len(content), 'sha256': digest,
            'objects': [{'file_id': fid, 'size': len(content), 'sha256': digest}]}


def inventory():
    return {'schema': ws.SCHEMA, 'project_id': 'fictional', 'generation': 'old', 'framework_commit': 'a'*40,
            'files': [entry('draft.md', b'old', 'draft'), entry('snapshots/review.md', b'reviewed', 'snap'),
                      entry('unhydrated.mp4', b'video', 'media')]}


def local_entry(path, content):
    e = entry(path, content, 'unused')
    return {k: e[k] for k in ('path', 'size', 'sha256')}


def local(entries):
    return {'schema': 'arena-selective-workspace-v1/local-observation', 'project_id': 'fictional',
            'framework_commit': 'a'*40, 'files': entries}


class ReconciliationTests(unittest.TestCase):
    def test_changed_snapshot_conflict_and_unknown_unhydrated_files(self):
        base = inventory(); remote = copy.deepcopy(base); remote['generation'] = 'observed'
        remote['files'][0] = entry('draft.md', b'remote', 'remote-draft')
        remote['files'][1] = entry('snapshots/review.md', b'changed', 'remote-snap')
        partial = local([local_entry('draft.md', b'local'), local_entry('new-local.md', b'new')])
        result = reconcile.report(base, remote, partial, True)
        self.assertEqual(result['potential_conflicts'], ['draft.md'])
        self.assertEqual(result['local_only_changes'], ['new-local.md'])
        changes = {x['path']: x for x in result['changes']}
        self.assertTrue(changes['draft.md']['potential_conflict'])
        self.assertTrue(changes['snapshots/review.md']['sensitive_state_or_snapshot'])
        self.assertIsNone(changes['snapshots/review.md']['local_change'])
        self.assertIsNone(changes['snapshots/review.md']['potential_conflict'])
        self.assertNotIn('unhydrated.mp4', result['local_only_changes'])
        self.assertTrue(all(x['disposition'] == 'requires_individual_human_review' for x in result['changes']))
        self.assertEqual(result['status'], 'review_only_no_changes_applied')

    def test_missing_and_mapping_change_are_only_observations(self):
        base = inventory(); remote = copy.deepcopy(base); remote['files'].pop()
        remote['files'][0]['objects'][0]['file_id'] = 'different-object'
        result = reconcile.report(base, remote)
        changes = {x['path']: x for x in result['changes']}
        self.assertFalse(result['listing_completeness_asserted'])
        self.assertEqual(changes['unhydrated.mp4']['remote_changes'], ['missing'])
        self.assertEqual(changes['draft.md']['remote_changes'], ['object_mapping_changed'])
        self.assertIsNone(changes['draft.md']['potential_conflict'])

    def test_observe_selected_actual_files_never_infers_missing(self):
        base = inventory()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); (root/'draft.md').write_bytes(b'local')
            observed = reconcile.observe_local(base, root, ['draft.md'], True)
            self.assertEqual(observed['files'], [local_entry('draft.md', b'local')])
            with self.assertRaisesRegex(ValueError, 'paused'):
                reconcile.observe_local(base, root, ['draft.md'], False)
            with self.assertRaisesRegex(ValueError, 'Missing selected'):
                reconcile.observe_local(base, root, ['unhydrated.mp4'], True)
            with self.assertRaisesRegex(ValueError, 'consistent SQLite backup'):
                reconcile.observe_local(base, root, ['workflow.db'], True)
            (root/'link').symlink_to(root/'draft.md')
            with self.assertRaisesRegex(ValueError, 'Symlinked'):
                reconcile.observe_local(base, root, ['link'], True)

    def test_cli_observe_and_report_do_not_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); workspace = root/'idea'; workspace.mkdir()
            (workspace/'draft.md').write_bytes(b'local')
            baseline = root/'baseline.json'; baseline.write_text(json.dumps(inventory()))
            remote_data = inventory(); remote_data['files'][0] = entry('draft.md', b'remote', 'remote')
            observed = root/'observed.json'; observed.write_text(json.dumps(remote_data))
            local_file = root/'local.json'; output = root/'review.json'
            cli = [sys.executable, str(RUNTIME/'selective_reconcile.py')]
            command = cli + ['observe-local', '--baseline', str(baseline), '--directory', str(workspace),
                             '--path', 'draft.md', '--writers-paused', '--output', str(local_file)]
            run = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            command = cli + ['report', '--baseline', str(baseline), '--observed', str(observed),
                             '--local', str(local_file), '--output', str(output)]
            run = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(output.read_text())['potential_conflicts'], ['draft.md'])
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
            self.assertEqual((workspace/'draft.md').read_bytes(), b'local')

    def test_identity_collision_and_invalid_assertions_fail(self):
        base = inventory(); other = copy.deepcopy(base); other['framework_commit'] = 'b'*40
        with self.assertRaisesRegex(ValueError, 'identity differs'): reconcile.report(base, other)
        with self.assertRaisesRegex(ValueError, 'boolean'): reconcile.report(base, base, listing_complete='yes')
        with self.assertRaisesRegex(ValueError, 'Duplicate'): reconcile.report(base, base, local([local_entry('draft.md', b'a'), local_entry('DRAFT.MD', b'b')]))
        bad = local([local_entry('draft.md', b'a')]); bad['files'][0]['sha256'] = 'bad'
        with self.assertRaises(ValueError): reconcile.report(base, base, bad)


if __name__ == '__main__':
    unittest.main()
