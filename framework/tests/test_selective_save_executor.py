"""End-to-end executor tests against a disposable, in-memory transport."""
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime'
sys.path.insert(0, str(RUNTIME))
import selective_capture as capture
import selective_save_executor as executor
import selective_seal as seal
import selective_transfer as transfer
from test_selective_validate import inventory


class FakeTransport:
    def __init__(self):
        self.files = {}; self.creates = []; self.reads = []; self.counter = 0
        self.fail_after = None; self.corrupt_reads = set(); self.corrupt_new = False; self.list_complete = True

    def seed(self, fid, parent, name, data):
        self.files[fid] = {'parent': parent, 'name': name, 'data': data}

    def stat(self, fid):
        item = self.files[fid]; data = item['data']
        return {'file_id': fid, 'parent_id': item['parent'], 'name': item['name'],
                'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}

    def read(self, fid):
        self.reads.append(fid)
        data = self.files[fid]['data']
        return b'corrupt' if fid in self.corrupt_reads else data

    def find(self, folder, name):
        return {'complete': self.list_complete,
                'file_ids': [fid for fid, item in self.files.items() if item['parent'] == folder and item['name'] == name]}

    def create(self, folder, name, data):
        self.counter += 1; fid = 'new-' + str(self.counter)
        self.seed(fid, folder, name, data); self.creates.append(name)
        if self.corrupt_new: self.corrupt_reads.add(fid)
        if self.fail_after and self.fail_after in name:
            self.fail_after = None
            raise TimeoutError('simulated uncertain result after creation')
        return fid


class ExecutorTests(unittest.TestCase):
    def setUp(self):
        import test_video_candidate_workflow as fixture
        self.case = fixture.FreshVideoCandidateWorkflowTests('test_additive_records_and_exact_source')
        self.case.setUp(); self.case.start(); self.case.submit('video_brief')
        self.tmp = tempfile.TemporaryDirectory(); self.work = Path(self.tmp.name); self.root = self.case.h.idea
        self.backend = FakeTransport(); self.base = inventory(self.root)
        for entry in self.base['files']:
            part = entry['objects'][0]
            self.backend.seed(part['file_id'], 'fixture-folder', entry['path'].replace('/', '_'), (self.root/entry['path']).read_bytes())
        self.base_file = self.work/'baseline.json'; self.base_file.write_text(json.dumps(self.base, indent=2)+'\n')
        base_bytes = self.base_file.read_bytes(); self.backend.seed('base-manifest', 'fixture-folder', 'baseline.json', base_bytes)
        def ev(fid):
            m = self.backend.stat(fid)
            return {'file_id': fid, 'parent_id': m['parent_id'], 'size': m['size'], 'sha256': m['sha256'],
                    'verification': 'remote_sha256', 'revision': None}
        evidence = [ev(p['file_id']) for entry in self.base['files'] for p in entry['objects']]
        self.record = seal.baseline(self.base_file, self.root, [], 'fixture-folder', ev('base-manifest'), evidence, 'vid-one', True, True)
        self.previous = self.work/'previous.json'; self.previous.write_text(json.dumps(self.record, indent=2)+'\n')
        self.backend.seed('previous-id', 'fixture-folder', 'previous.complete.json', self.previous.read_bytes())
        (self.root/'fictional-draft.md').write_bytes(b'fictional draft')
        capture_root = self.work/'capture'; capture_root.mkdir(); staging = self.work/'staging'; staging.mkdir()
        self.cap = capture.capture(self.base, self.root, capture_root, ['workflow.db', 'fictional-draft.md'], True)
        prepared = transfer.prepare(self.base, self.cap['stage'], staging, part_size=300000)
        self.stage = Path(prepared['stage']); self.plan = prepared['plan']
        self.core = self.work/'core'; self.core.mkdir()
        shutil.copytree(self.root/'graph', self.core/'graph'); shutil.copytree(self.root/'video-graph', self.core/'video-graph')
        shutil.copyfile(Path(self.cap['stage'])/'files/workflow.db', self.core/'workflow.db')
        self.proposals = []

    def tearDown(self):
        self.case.tearDown(); self.tmp.cleanup()

    def run_save(self, decision=True):
        def confirm(proposal):
            self.proposals.append(proposal)
            return decision
        return executor.execute(self.backend, self.base_file, self.previous, 'previous-id', self.cap['stage'],
                                self.stage, self.core, 'vid-one', confirm, True)

    def test_declined_and_missing_pause_never_write(self):
        with self.assertRaisesRegex(executor.IncompleteSave, 'not confirmed'):
            self.run_save(False)
        self.assertEqual(self.backend.creates, [])
        self.assertEqual(self.proposals[0]['destination_folder_id'], 'fixture-folder')
        with self.assertRaisesRegex(ValueError, 'paused'):
            executor.execute(self.backend, self.base_file, self.previous, 'previous-id', self.cap['stage'], self.stage, self.core, 'vid-one', lambda _: True, False)
        self.assertEqual(self.backend.creates, [])

    def test_completed_only_after_content_readback_and_marker_last(self):
        result = self.run_save()
        self.assertEqual(result['state'], 'completed_on_injected_transport')
        self.assertTrue(self.backend.creates[-1].endswith('.complete.json'))
        self.assertTrue(self.backend.creates[-2].endswith('-inventory.json'))
        completion = result['completion_evidence']['file_id']
        self.assertIn(completion, self.backend.reads)
        record = json.loads(self.backend.files[completion]['data'])
        self.assertEqual(seal.validate_marker(record, result['candidate_file'])['last_task'], 'vid-one')
        unchanged = {p['file_id'] for f in self.base['files'] for p in f['objects']}
        self.assertFalse(unchanged.intersection(self.backend.reads))

    def test_uncertain_part_requires_reconfirmation_then_inspects_and_reuses(self):
        self.backend.fail_after = 'part-00000000'
        with self.assertRaisesRegex(executor.IncompleteSave, 'outcome uncertain'):
            self.run_save()
        self.assertEqual(len(self.backend.creates), 1)
        result = self.run_save()
        self.assertEqual(result['state'], 'completed_on_injected_transport')
        self.assertEqual(len(self.proposals), 2)
        self.assertEqual(sum('part-00000000' in x for x in self.backend.creates), 1)

    def test_uncertain_final_marker_is_found_and_verified_on_retry(self):
        self.backend.fail_after = '.complete.json'
        with self.assertRaisesRegex(executor.IncompleteSave, 'outcome uncertain'):
            self.run_save()
        self.assertTrue(self.backend.creates[-1].endswith('.complete.json'))
        count = len(self.backend.creates)
        result = self.run_save()
        self.assertEqual(result['state'], 'completed_on_injected_transport')
        self.assertEqual(len(self.backend.creates), count)
        self.assertIn(result['completion_evidence']['file_id'], self.backend.reads)

    def test_corrupt_upload_readback_never_creates_completion(self):
        self.backend.corrupt_new = True
        with self.assertRaisesRegex(ValueError, 'readback content mismatch'):
            self.run_save()
        self.assertEqual(len(self.backend.creates), 1)
        self.assertFalse(any(x.endswith('.complete.json') for x in self.backend.creates))
        with self.assertRaisesRegex(ValueError, 'readback content mismatch'):
            self.run_save()
        self.assertEqual(len(self.backend.creates), 1)

    def test_missing_part_after_existing_completion_never_creates_replacement(self):
        self.backend.fail_after = '.complete.json'
        with self.assertRaises(executor.IncompleteSave):
            self.run_save()
        part_id = next(fid for fid, item in self.backend.files.items() if 'part-00000000' in item['name'])
        del self.backend.files[part_id]
        count = len(self.backend.creates)
        with self.assertRaisesRegex(executor.IncompleteSave, 'Completion already exists'):
            self.run_save()
        self.assertEqual(len(self.backend.creates), count)

    def test_duplicate_or_incomplete_name_listing_stops(self):
        name = 'arena-' + self.plan['plan_id'] + '-part-00000000'
        self.backend.seed('duplicate-one', 'fixture-folder', name, b'one')
        self.backend.seed('duplicate-two', 'fixture-folder', name, b'two')
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            self.run_save()
        self.assertEqual(self.backend.creates, [])
        self.backend.files.pop('duplicate-one'); self.backend.files.pop('duplicate-two'); self.backend.list_complete = False
        with self.assertRaisesRegex(ValueError, 'listing is incomplete'):
            self.run_save()
        self.assertEqual(self.backend.creates, [])

    def test_changed_capture_after_confirmation_stops_before_upload(self):
        def confirm(_proposal):
            (Path(self.cap['stage'])/'files/fictional-draft.md').write_bytes(b'altered')
            return True
        with self.assertRaisesRegex(ValueError, 'changed'):
            executor.execute(self.backend, self.base_file, self.previous, 'previous-id', self.cap['stage'], self.stage, self.core, 'vid-one', confirm, True)
        self.assertEqual(self.backend.creates, [])

    def test_prior_missing_or_altered_objects_block_before_confirmation(self):
        unchanged_id = self.base['files'][0]['objects'][0]['file_id']
        self.backend.files[unchanged_id]['data'] += b'bad'
        with self.assertRaisesRegex(ValueError, 'metadata mismatch'):
            self.run_save()
        self.assertEqual(self.proposals, []); self.assertEqual(self.backend.creates, [])


if __name__ == '__main__':
    unittest.main()
