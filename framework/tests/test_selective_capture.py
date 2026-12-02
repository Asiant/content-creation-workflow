"""Offline capture tests on disposable files and SQLite databases."""
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
import selective_capture as capture
import selective_workspace as workspace


def entry(path, payload, name):
    digest = hashlib.sha256(payload).hexdigest()
    return {'path': path, 'size': len(payload), 'sha256': digest,
            'objects': [{'file_id': name, 'size': len(payload), 'sha256': digest}]}


class SelectiveCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        self.idea = root/'idea'; self.idea.mkdir(); self.stage = root/'stage'; self.stage.mkdir()
        (self.idea/'snapshots').mkdir(); (self.idea/'snapshots/review.md').write_bytes(b'approved')
        (self.idea/'draft.md').write_bytes(b'old')
        self.db = sqlite3.connect(self.idea/'workflow.db')
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE t (value TEXT)')
        self.db.execute("INSERT INTO t VALUES ('committed in WAL')"); self.db.commit()
        self.manifest = {'schema': workspace.SCHEMA, 'project_id': 'fixture', 'generation': 'before',
                         'framework_commit': 'a'*40,
                         'files': [entry('draft.md', b'old', 'draft'),
                                   entry('snapshots/review.md', b'approved', 'snap'),
                                   entry('other-video.mp4', b'remote only', 'remote')]}
    def tearDown(self): self.db.close(); self.tmp.cleanup()

    def test_wal_backup_and_selected_changes(self):
        (self.idea/'draft.md').write_bytes(b'new')
        (self.idea/'new.md').write_bytes(b'new file')
        result = capture.capture(self.manifest, self.idea, self.stage, ['workflow.db','draft.md','new.md'], True)
        path = Path(result['stage']); record = json.loads((path/'capture.json').read_text())
        changes = {x['path']: x['change'] for x in record['files']}
        self.assertEqual(changes, {'draft.md':'changed', 'new.md':'new', 'workflow.db':'new'})
        self.assertFalse((path/'files/other-video.mp4').exists())
        self.assertFalse((path/'files/workflow.db-wal').exists())
        with sqlite3.connect(path/'files/workflow.db') as con:
            self.assertEqual(con.execute('select value from t').fetchone()[0], 'committed in WAL')
        self.assertIn('not a remote save', record['limitations'][1])

    def test_requires_paused_and_separate_staging(self):
        with self.assertRaisesRegex(ValueError, 'paused'): capture.capture(self.manifest, self.idea, self.stage, ['draft.md'])
        with self.assertRaisesRegex(ValueError, 'non-overlapping'): capture.capture(self.manifest, self.idea, self.idea, ['draft.md'], True)

    def test_missing_file_is_not_interpreted_as_deletion(self):
        with self.assertRaisesRegex(ValueError, 'Missing selected input'):
            capture.capture(self.manifest, self.idea, self.stage, ['other-video.mp4'], True)
        self.assertEqual(len(list(self.stage.glob('selective-capture-*'))), 1)

    def test_reject_changed_approved_snapshot(self):
        (self.idea/'snapshots/review.md').write_bytes(b'not approved')
        with self.assertRaisesRegex(ValueError, 'snapshot or pinned graph changed'):
            capture.capture(self.manifest, self.idea, self.stage, ['snapshots/review.md'], True)

    def test_reject_unsafe_source_and_credentials(self):
        (self.idea/'link').symlink_to(self.idea/'draft.md'); (self.idea/'.env').write_text('secret')
        for path in ('link', '../outside', '.env', 'workflow.db-wal'):
            with self.subTest(path=path), self.assertRaises(ValueError):
                capture.capture(self.manifest, self.idea, self.stage, [path], True)

    def test_unmodified_file_is_reported_unchanged(self):
        result = capture.capture(self.manifest, self.idea, self.stage, ['draft.md'], True)
        self.assertEqual(result['record']['files'][0]['change'], 'unchanged')

    def test_new_path_case_collision_rejected(self):
        (self.idea/'DRAFT.md').write_text('different')
        with self.assertRaisesRegex(ValueError, 'collision'):
            capture.capture(self.manifest, self.idea, self.stage, ['DRAFT.md'], True)


if __name__ == '__main__': unittest.main()
