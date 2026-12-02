"""Selective open against disposable Git and in-memory transport fixtures."""
import copy
import json
import shutil
from contextlib import redirect_stdout
from io import StringIO
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime'; sys.path.insert(0, str(RUNTIME))
import selective_capture as capture
import selective_mailbox as mailbox
import selective_open_executor as opening
import selective_projection as projection
import selective_projection_executor as view
import selective_save_executor as saving
import selective_seal as seal
import selective_transfer as transfer
from test_selective_save_executor import FakeTransport
from test_selective_projection_executor import ViewTransport
from test_selective_mailbox import Operator
from test_selective_validate import inventory


class SelectiveOpenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import test_video_candidate_workflow as fixture
        cls.case = fixture.FreshVideoCandidateWorkflowTests('test_additive_records_and_exact_source')
        cls.case.setUp(); cls.case.start(); cls.case.submit('video_brief')
        cls.temp = tempfile.TemporaryDirectory(); cls.work = Path(cls.temp.name); cls.root = cls.case.h.idea
        cls.checkout = cls.work/'framework'; cls.checkout.mkdir()
        def git(*args):
            return subprocess.check_output(['git', '-C', str(cls.checkout), *args], stderr=subprocess.DEVNULL, text=True).strip()
        git('init', '-q'); (cls.checkout/'framework.txt').write_text('fictional framework')
        git('add', 'framework.txt'); git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'fixture')
        cls.commit = git('rev-parse', 'HEAD')
        (cls.root/'draft.md').write_bytes(b'fictional draft')
        (cls.root/'unrelated.mp4').write_bytes(b'unrelated media')
        cls.base = inventory(cls.root); cls.base['framework_commit'] = cls.commit
        cls.backend = FakeTransport()
        for entry in cls.base['files']:
            cls.backend.seed(entry['objects'][0]['file_id'], 'fixture-folder', entry['path'].replace('/', '_'), (cls.root/entry['path']).read_bytes())
        cls.base_file = cls.work/'baseline.json'; cls.base_file.write_text(json.dumps(cls.base, indent=2)+'\n')
        cls.backend.seed('base-manifest', 'fixture-folder', 'baseline.json', cls.base_file.read_bytes())
        def ev(fid):
            m = cls.backend.stat(fid)
            return {'file_id': fid, 'parent_id': m['parent_id'], 'size': m['size'], 'sha256': m['sha256'],
                    'verification': 'remote_sha256', 'revision': None}
        evidence = [ev(p['file_id']) for entry in cls.base['files'] for p in entry['objects']]
        cls.record = seal.baseline(cls.base_file, cls.root, [], 'fixture-folder', ev('base-manifest'), evidence, 'vid-one', True, True)
        cls.previous = cls.work/'previous.json'; cls.previous.write_text(json.dumps(cls.record, indent=2)+'\n')
        cls.backend.seed('completion', 'fixture-folder', 'completion.json', cls.previous.read_bytes())
        cls.staging = cls.work/'opening-staging'; cls.staging.mkdir()

    @classmethod
    def tearDownClass(cls):
        cls.case.tearDown(); cls.temp.cleanup()

    def setUp(self):
        self.backend.reads.clear(); self.destination = self.work/('opened-'+self._testMethodName)

    def open(self, paths):
        return opening.open_workspace(self.backend, 'completion', 'fixture-folder', self.checkout, self.staging, self.destination, paths)

    def test_selective_open_verifies_content_suggests_task_and_skips_media(self):
        result = self.open(['draft.md'])
        self.assertEqual((self.destination/'draft.md').read_bytes(), b'fictional draft')
        self.assertEqual(result['suggested_task'], 'vid-one')
        self.assertEqual(result['status'], 'partial_workspace_not_workflow_ready')
        self.assertIn('workflow.db', result['selected_paths'])
        self.assertTrue((self.destination/'graph/workflow.yaml').is_file())
        remote_media = next(x['objects'][0]['file_id'] for x in self.base['files'] if x['path'] == 'unrelated.mp4')
        self.assertNotIn(remote_media, self.backend.reads)
        self.assertFalse((self.destination/'unrelated.mp4').exists())

    def test_confirm_save_then_reopen_only_selected_files(self):
        backend = ViewTransport(); backend.files = copy.deepcopy(self.backend.files)
        draft = self.root/'draft.md'; original = draft.read_bytes()
        try:
            draft.write_bytes(b'new fictional draft')
            tmp = self.work/'save-roundtrip'; tmp.mkdir()
            capture_dir = tmp/'capture'; capture_dir.mkdir()
            transfer_dir = tmp/'transfer'; transfer_dir.mkdir()
            captured = capture.capture(self.base, self.root, capture_dir, ['workflow.db', 'draft.md'], True)
            prepared = transfer.prepare(self.base, captured['stage'], transfer_dir, 300000)
            core = tmp/'core'; core.mkdir()
            shutil.copytree(self.root/'graph', core/'graph'); shutil.copytree(self.root/'video-graph', core/'video-graph')
            shutil.copyfile(Path(captured['stage'])/'files/workflow.db', core/'workflow.db')
            confirmed = []
            result = saving.execute(backend, self.base_file, self.previous, 'completion', captured['stage'],
                                    prepared['stage'], core, 'vid-one', lambda p: confirmed.append(p) or True, True)
            self.assertEqual(len(confirmed), 1)
            completion = json.loads(backend.files[result['completion_evidence']['file_id']]['data'])
            plan = projection.make_plan(completion, result['candidate_file'], 'draft.md', draft,
                                        'fixture-view', 'fixture-history', [], None, True, 300000)
            journals = tmp/'journals'; journals.mkdir(); view_confirmed = []
            refreshed = view.execute(backend, plan, draft, journals, lambda p: view_confirmed.append(p) or True)
            self.assertEqual(len(view_confirmed), 1)
            self.assertEqual(backend.files[refreshed['receipt']['current']['file_id']]['data'], b'new fictional draft')
            backend.reads.clear()
            reopened = opening.open_workspace(backend, result['completion_evidence']['file_id'], 'fixture-folder',
                                              self.checkout, self.staging, self.destination, ['draft.md'])
            self.assertEqual((self.destination/'draft.md').read_bytes(), b'new fictional draft')
            self.assertEqual(reopened['suggested_task'], 'vid-one')
            remote_media = next(x['objects'][0]['file_id'] for x in self.base['files'] if x['path'] == 'unrelated.mp4')
            self.assertNotIn(remote_media, backend.reads)
        finally:
            draft.write_bytes(original)

    def test_open_through_disposable_mailbox_operator(self):
        directory = self.work/'open-mailbox'; directory.mkdir()
        backend = copy.deepcopy(self.backend); operator = Operator(directory, backend); operator.start()
        try:
            with redirect_stdout(StringIO()):
                box = mailbox.Mailbox(directory, timeout=5, poll_interval=.01)
                result = opening.open_workspace(box, 'completion', 'fixture-folder', self.checkout, self.staging, self.destination, ['draft.md'])
            self.assertEqual(result['suggested_task'], 'vid-one')
            self.assertEqual((self.destination/'draft.md').read_bytes(), b'fictional draft')
            self.assertNotIn('create', operator.operations)
            self.assertFalse(operator.errors)
        finally: operator.close()

    def test_existing_destination_and_missing_selection_rejected(self):
        self.destination.mkdir()
        with self.assertRaisesRegex(ValueError, 'already exists'): self.open(['draft.md'])
        self.destination.rmdir()
        with self.assertRaisesRegex(ValueError, 'not in inventory'): self.open(['missing.txt'])
        self.assertFalse(self.destination.exists())

    def test_corrupt_selected_bytes_stop_before_install(self):
        fid = next(x['objects'][0]['file_id'] for x in self.base['files'] if x['path'] == 'draft.md')
        self.backend.corrupt_reads.add(fid)
        try:
            with self.assertRaisesRegex(ValueError, 'readback content mismatch'): self.open(['draft.md'])
            self.assertFalse(self.destination.exists())
        finally: self.backend.corrupt_reads.remove(fid)

    def test_dirty_checkout_and_wrong_commit_stop(self):
        extra = self.checkout/'untracked.txt'; extra.write_text('dirty')
        try:
            with self.assertRaisesRegex(ValueError, 'uncommitted or untracked'): self.open([])
        finally: extra.unlink()
        other = self.work/'different-checkout'; other.mkdir()
        subprocess.run(['git', '-C', str(other), 'init', '-q'], check=True)
        (other/'other.txt').write_text('other')
        subprocess.run(['git', '-C', str(other), 'add', 'other.txt'], check=True)
        subprocess.run(['git', '-C', str(other), '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid', 'commit', '-qm', 'other'], check=True)
        with self.assertRaisesRegex(ValueError, 'does not match'):
            opening.open_workspace(self.backend, 'completion', 'fixture-folder', other, self.staging, self.destination, [])
        self.assertFalse(self.destination.exists())

    def test_wrong_folder_and_mutated_inventory_block_open(self):
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            opening.open_workspace(self.backend, 'completion', 'wrong-folder', self.checkout, self.staging, self.destination, [])
        original = self.backend.files['base-manifest']['data']
        self.backend.files['base-manifest']['data'] = original+b'bad'
        try:
            with self.assertRaisesRegex(ValueError, 'metadata mismatch'): self.open([])
        finally: self.backend.files['base-manifest']['data'] = original
        self.assertFalse(self.destination.exists())


if __name__ == '__main__':
    unittest.main()
