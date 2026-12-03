"""Disposable offline tests: these do not establish a live Drive integration."""
import copy
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
import selective_workspace as sw


def sha(data): return hashlib.sha256(data).hexdigest()


def entry(path, parts):
    content = b''.join(value for _, value in parts)
    return {'path': path, 'size': len(content), 'sha256': sha(content),
            'objects': [{'file_id': fid, 'size': len(value), 'sha256': sha(value)} for fid, value in parts]}


class SelectiveWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.payload = self.root / 'payload'; self.payload.mkdir()
        self.data = {'db': b'fictional database', 'v1': b'first half', 'v2': b'second half',
                     'unused': b'unrelated video', 'empty': b''}
        for name, value in self.data.items(): (self.payload/name).write_bytes(value)
        self.manifest = {'schema': sw.SCHEMA, 'project_id': 'fixture', 'generation': 'g1',
                         'framework_commit': 'a'*40,
                         'files': [entry('workflow.db', [('db', self.data['db'])]),
                                   entry('05-videos/video-001/video.mp4', [('v1', self.data['v1']), ('v2', self.data['v2'])]),
                                   entry('05-videos/video-002/video.mp4', [('unused', self.data['unused'])]),
                                   entry('notes/empty.txt', [('empty', b'')])]}
    def tearDown(self): self.tmp.cleanup()

    def test_select_and_materialize_only_requested_objects(self):
        selected = sw.select(self.manifest, ['workflow.db'], ['05-videos/video-001'])
        self.assertEqual({x['path'] for x in selected}, {'workflow.db', '05-videos/video-001/video.mp4'})
        (self.payload/'unused').unlink()  # unselected files need not be present
        destination = self.root/'selected'
        result = sw.materialize(self.manifest, self.payload, destination, ['workflow.db'], ['05-videos/video-001'])
        self.assertIn('selected files only', result['scope'])
        self.assertEqual((destination/'workflow.db').read_bytes(), self.data['db'])
        self.assertEqual((destination/'05-videos/video-001/video.mp4').read_bytes(), self.data['v1']+self.data['v2'])
        self.assertFalse((destination/'05-videos/video-002').exists())

    def test_empty_file_and_no_overwrite(self):
        dest = self.root/'out'
        sw.materialize(self.manifest, self.payload, dest, ['notes/empty.txt'])
        self.assertEqual((dest/'notes/empty.txt').read_bytes(), b'')
        with self.assertRaisesRegex(ValueError, 'already exists'):
            sw.materialize(self.manifest, self.payload, dest, ['workflow.db'])
        self.assertFalse((dest/'workflow.db').exists())

    def test_missing_corrupt_and_symlink_payload_fail_without_promotion(self):
        for condition in ('missing', 'corrupt', 'symlink'):
            with self.subTest(condition=condition):
                path = self.payload/'v1'
                if path.exists() or path.is_symlink(): path.unlink()
                if condition == 'corrupt': path.write_bytes(b'changed!!!')
                if condition == 'symlink': path.symlink_to(self.payload/'v2')
                target = self.root/('target-'+condition)
                with self.assertRaisesRegex(ValueError, 'retained stage'):
                    sw.materialize(self.manifest, self.payload, target, [], ['05-videos/video-001'])
                self.assertFalse(target.exists())
        self.assertEqual(len(list(self.root.glob('.selective-stage-*'))), 3)

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'requires FIFO support')
    def test_fifo_payload_fails_without_blocking(self):
        (self.payload/'db').unlink(); os.mkfifo(self.payload/'db')
        with self.assertRaisesRegex(ValueError, 'payload type or size'):
            sw.materialize(self.manifest, self.payload, self.root/'out', ['workflow.db'])
        self.assertFalse((self.root/'out').exists())

    def test_reject_bad_paths_and_collisions(self):
        for bad in ('../escape', '/tmp/file', 'a//b', 'a/../b', 'a\\b', 'workflow.db-wal', 'line\nname'):
            broken = copy.deepcopy(self.manifest); broken['files'][0]['path'] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError): sw.validate_manifest(broken)
        broken = copy.deepcopy(self.manifest)
        broken['files'].append(entry('WORKFLOW.DB', [('db', self.data['db'])]))
        with self.assertRaisesRegex(ValueError, 'collision'): sw.validate_manifest(broken)
        broken = copy.deepcopy(self.manifest)
        broken['files'].append(entry('workflow.db/nested', [('db', self.data['db'])]))
        with self.assertRaisesRegex(ValueError, 'parent directory'): sw.validate_manifest(broken)
        broken = copy.deepcopy(self.manifest)
        broken['files'].append(entry('NOTES/another.txt', [('db', self.data['db'])]))
        with self.assertRaisesRegex(ValueError, 'component collision'): sw.validate_manifest(broken)

    def test_reject_forged_objects_and_incomplete_multipart(self):
        broken = copy.deepcopy(self.manifest); broken['files'][1]['objects'][0]['file_id'] = '../outside'
        with self.assertRaises(ValueError): sw.validate_manifest(broken)
        broken = copy.deepcopy(self.manifest); broken['files'][1]['objects'].pop()
        with self.assertRaises(ValueError): sw.validate_manifest(broken)
        broken = copy.deepcopy(self.manifest); broken['files'][1]['objects'][0]['file_id'] = 'db'
        with self.assertRaisesRegex(ValueError, 'different bytes'): sw.validate_manifest(broken)
        broken = copy.deepcopy(self.manifest); broken['files'][0]['size'] = True
        with self.assertRaises(ValueError): sw.validate_manifest(broken)

    def test_incremental_hydrate_preserves_existing_work(self):
        root = self.root/'work'; root.mkdir(); stage = self.root/'staging'; stage.mkdir()
        (root/'workflow.db').write_bytes(self.data['db'])
        result = sw.hydrate(self.manifest, self.payload, root, stage, ['workflow.db'], ['05-videos/video-001'])
        self.assertEqual(result['already_present'], ['workflow.db'])
        self.assertEqual(result['installed'], ['05-videos/video-001/video.mp4'])
        self.assertEqual((root/'05-videos/video-001/video.mp4').read_bytes(), self.data['v1']+self.data['v2'])
        (root/'workflow.db').write_bytes(b'local edits')
        with self.assertRaisesRegex(ValueError, 'review rather than overwrite'):
            sw.hydrate(self.manifest, self.payload, root, stage, ['workflow.db', 'notes/empty.txt'])
        self.assertFalse((root/'notes/empty.txt').exists())
        self.assertEqual((root/'workflow.db').read_bytes(), b'local edits')

    def test_hydrate_rejects_symlink_and_sqlite_sidecars(self):
        root = self.root/'work'; root.mkdir(); stage = self.root/'staging'; stage.mkdir()
        (root/'workflow.db-wal').write_bytes(b'pending')
        with self.assertRaisesRegex(ValueError, 'SQLite sidecars'): sw.hydrate(self.manifest, self.payload, root, stage, ['workflow.db'])
        (root/'workflow.db-wal').unlink()
        (root/'notes').symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Unsafe workspace directory'):
            sw.hydrate(self.manifest, self.payload, root, stage, ['notes/empty.txt'])
        self.assertFalse((self.root/'empty.txt').exists())

    def test_reconstructed_hash_checked_separately(self):
        broken = copy.deepcopy(self.manifest); broken['files'][1]['sha256'] = 'a'*64
        sw.validate_manifest(broken)
        with self.assertRaisesRegex(ValueError, 'Reconstructed file checksum mismatch'):
            sw.materialize(broken, self.payload, self.root/'out', [], ['05-videos/video-001'])
        self.assertFalse((self.root/'out').exists())

    def test_selection_is_explicit_and_missing_prefix_fails(self):
        for paths, prefixes in (([], []), (['not-there'], []), ([], ['not-there'])):
            with self.assertRaises(ValueError): sw.select(self.manifest, paths, prefixes)

    def test_compare_does_not_merge(self):
        observed = copy.deepcopy(self.manifest); observed['generation'] = 'g2'
        observed['files'][0] = entry('workflow.db', [('changed', b'new')])
        observed['files'][1]['objects'][0]['file_id'] = 'new-object'
        observed['files'].pop(); observed['files'].append(entry('new.txt', [('new', b'x')]))
        result = sw.compare(self.manifest, observed)
        self.assertEqual(result['changed_bytes'], ['workflow.db'])
        self.assertEqual(result['object_mapping_changed'], ['05-videos/video-001/video.mp4'])
        self.assertEqual(result['missing'], ['notes/empty.txt'])
        self.assertEqual(result['added'], ['new.txt'])
        observed['project_id'] = 'different'
        with self.assertRaises(ValueError): sw.compare(self.manifest, observed)

    def test_cli_plan_and_validate_are_honest(self):
        file = self.root/'inventory.json'; file.write_text(json.dumps(self.manifest))
        result = subprocess.run([sys.executable, str(RUNTIME/'selective_workspace.py'), 'plan', '--inventory', str(file), '--path', 'workflow.db'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('dependency completeness not established', json.loads(result.stdout)['note'])
        bad = subprocess.run([sys.executable, str(RUNTIME/'selective_workspace.py'), 'validate', '--inventory', str(self.root/'missing')], capture_output=True, text=True)
        self.assertNotEqual(bad.returncode, 0)

    @unittest.skipUnless(hasattr(os, 'symlink'), 'requires symlink support')
    def test_symlinked_payload_directory_rejected(self):
        link = self.root/'payload-link'; link.symlink_to(self.payload, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, 'Symlinked'): sw.materialize(self.manifest, link, self.root/'out', ['workflow.db'])


if __name__ == '__main__': unittest.main()
