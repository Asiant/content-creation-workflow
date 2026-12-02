"""Offline fixture tests: supplied evidence is not a real Drive result."""
import copy
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime'
sys.path.insert(0, str(RUNTIME))
import selective_workspace as ws
import selective_capture as capture
import selective_transfer as transfer


def entry(path, data, fid):
    digest = hashlib.sha256(data).hexdigest()
    return {'path': path, 'size': len(data), 'sha256': digest,
            'objects': [{'file_id': fid, 'size': len(data), 'sha256': digest}]}


class SelectiveTransferTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.idea = self.root/'idea'; self.idea.mkdir(); self.capture_base = self.root/'capture'; self.capture_base.mkdir()
        self.transfer_base = self.root/'transfer'; self.transfer_base.mkdir()
        with sqlite3.connect(self.idea/'workflow.db') as con:
            con.execute('CREATE TABLE fixture (value TEXT)'); con.execute("INSERT INTO fixture VALUES ('fictional')")
        (self.idea/'draft.md').write_bytes(b'old draft')
        (self.idea/'draft.md').write_bytes(b'new draft' * 2000)
        self.remote = entry('05-videos/unrelated/movie.mp4', b'remote-video', 'old-video')
        self.baseline = {'schema': ws.SCHEMA, 'project_id': 'fixture', 'generation': 'base',
                         'framework_commit': 'a'*40,
                         'files': [entry('workflow.db', (self.idea/'workflow.db').read_bytes(), 'old-db'),
                                   entry('draft.md', b'old draft', 'old-draft'), self.remote]}
        cap = capture.capture(self.baseline, self.idea, self.capture_base, ['workflow.db','draft.md'], True)
        self.capture = Path(cap['stage'])
        result = transfer.prepare(self.baseline, self.capture, self.transfer_base, part_size=4096)
        self.stage = Path(result['stage']); self.plan = result['plan']
        self.receipt = {'schema': transfer.RECEIPT, 'plan_id': self.plan['plan_id'],
                        'destination_folder_id': 'fixture-folder', 'state':'verified', 'objects': []}
        for item in self.plan['files']:
            for part in item['parts']:
                self.receipt['objects'].append({'name': part['name'], 'file_id': 'uploaded-'+part['name'],
                    'parent_id':'fixture-folder', 'size': part['size'], 'sha256': part['sha256'],
                    'verification':'remote_sha256', 'revision':None})
    def tearDown(self): self.tmp.cleanup()

    def test_partial_selection_preserves_remote_and_reconstructs_changed_chunks(self):
        result = transfer.candidate(self.baseline, self.capture, self.stage, self.receipt)
        files = {x['path']:x for x in result['files']}
        self.assertEqual(files[self.remote['path']], self.remote)
        self.assertGreater(len(files['draft.md']['objects']), 1)
        self.assertEqual(files['draft.md']['sha256'], hashlib.sha256((b'new draft'*2000)).hexdigest())
        self.assertEqual(result['generation'], self.plan['plan_id'])
        self.assertNotEqual(result['generation'], self.baseline['generation'])
        # Reconstructed chunks are checked by the materializer before promotion.
        payload = self.root/'payload'; payload.mkdir()
        for obj in self.receipt['objects']:
            (payload/obj['file_id']).write_bytes((self.stage/obj['name']).read_bytes())
        out = self.root/'partial'
        ws.materialize(result, payload, out, ['draft.md'])
        self.assertEqual((out/'draft.md').read_bytes(), b'new draft'*2000)
        self.assertFalse((out/'05-videos').exists())

    def test_partial_uncertain_and_metadata_only_never_form_candidate(self):
        for state in ('partial', 'uncertain'):
            receipt = copy.deepcopy(self.receipt); receipt['state'] = state; receipt['objects'].pop()
            transfer.validate_receipt(self.plan, self.baseline, receipt)
            with self.assertRaises(ValueError): transfer.candidate(self.baseline, self.capture, self.stage, receipt)
        receipt = copy.deepcopy(self.receipt); receipt['objects'][0]['verification'] = 'metadata_only'
        with self.assertRaisesRegex(ValueError, 'verified content'): transfer.candidate(self.baseline, self.capture, self.stage, receipt)

    def test_bad_id_parent_hash_duplicate_and_receipt_state(self):
        cases = []
        r = copy.deepcopy(self.receipt); r['objects'][0]['file_id'] = 'old-video'; cases.append(r)
        r = copy.deepcopy(self.receipt); r['objects'][0]['parent_id'] = 'different'; cases.append(r)
        r = copy.deepcopy(self.receipt); r['objects'][0]['sha256'] = 'a'*64; cases.append(r)
        r = copy.deepcopy(self.receipt); r['objects'].append(dict(r['objects'][0])); cases.append(r)
        r = copy.deepcopy(self.receipt); r['state'] = 'completed'; cases.append(r)
        r = copy.deepcopy(self.receipt); r['objects'][0]['revision'] = 'https://secret'; cases.append(r)
        for r in cases:
            with self.subTest(r=r), self.assertRaises(ValueError): transfer.candidate(self.baseline, self.capture, self.stage, r)

    def test_changed_or_missing_staged_part_fails(self):
        part = self.stage/self.receipt['objects'][0]['name']; original = part.read_bytes()
        part.write_bytes(b'x'*len(original))
        with self.assertRaisesRegex(ValueError, 'hash mismatch'): transfer.candidate(self.baseline, self.capture, self.stage, self.receipt)
        part.unlink()
        with self.assertRaises(ValueError): transfer.candidate(self.baseline, self.capture, self.stage, self.receipt)

    def test_mutated_capture_or_plan_cannot_be_committed(self):
        (self.capture/'files/draft.md').write_bytes(b'altered')
        with self.assertRaisesRegex(ValueError, 'Captured file changed'): transfer.candidate(self.baseline, self.capture, self.stage, self.receipt)
        (self.capture/'files/draft.md').write_bytes(b'new draft'*2000)
        path = self.stage/'plan.json'; plan = json.loads(path.read_text()); plan['files'][0]['path'] = 'different.md'; path.write_text(json.dumps(plan))
        with self.assertRaisesRegex(ValueError, 'captured changes'): transfer.candidate(self.baseline, self.capture, self.stage, self.receipt)

    def test_baseline_mismatch_and_missing_database(self):
        wrong = copy.deepcopy(self.baseline); wrong['generation'] = 'other'
        with self.assertRaisesRegex(ValueError, 'baseline mismatch'): transfer.candidate(wrong, self.capture, self.stage, self.receipt)
        capture_file = self.capture/'capture.json'; record = json.loads(capture_file.read_text())
        record['files'] = [x for x in record['files'] if x['path'] != 'workflow.db']; capture_file.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, 'must include'): transfer.prepare(self.baseline, self.capture, self.transfer_base)

    def test_snapshot_protection_even_with_forged_capture(self):
        baseline = copy.deepcopy(self.baseline)
        baseline['files'].append(entry('snapshots/approved.md', b'approved', 'approved-snapshot'))
        root = self.capture/'files/snapshots'; root.mkdir(); (root/'approved.md').write_bytes(b'changed')
        record_path = self.capture/'capture.json'; record = json.loads(record_path.read_text())
        record['files'].append({'path':'snapshots/approved.md', 'size':7, 'sha256':hashlib.sha256(b'changed').hexdigest(), 'change':'changed'})
        record_path.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, 'snapshot'): transfer.prepare(baseline, self.capture, self.transfer_base)

    def test_cli_receipt_and_candidate_are_explicitly_not_completion(self):
        baseline = self.root/'baseline.json'; baseline.write_text(json.dumps(self.baseline))
        receipt = self.root/'receipt.json'; receipt.write_text(json.dumps(self.receipt))
        common = ['--baseline',str(baseline),'--stage',str(self.stage),'--receipt',str(receipt)]
        cmd = [sys.executable,str(RUNTIME/'selective_transfer.py')]
        checked = subprocess.run(cmd+['validate-receipt']+common,capture_output=True,text=True)
        self.assertEqual(checked.returncode,0,checked.stderr)
        output = self.root/'candidate.json'
        candidate = subprocess.run(cmd+['candidate']+common+['--capture-dir',str(self.capture),'--output',str(output)],capture_output=True,text=True)
        self.assertEqual(candidate.returncode,0,candidate.stderr)
        self.assertIn('no completion record',json.loads(candidate.stdout)['note'])
        again = subprocess.run(cmd+['candidate']+common+['--capture-dir',str(self.capture),'--output',str(output)],capture_output=True,text=True)
        self.assertNotEqual(again.returncode,0)

    def test_too_many_parts_and_invalid_part_size_fail(self):
        for size in (0, transfer.MAX_PART+1, -1, True):
            with self.subTest(size=size), self.assertRaises(ValueError): transfer.prepare(self.baseline, self.capture, self.transfer_base, size)
        with self.assertRaisesRegex(ValueError, 'Too many transfer objects'):
            transfer.prepare(self.baseline, self.capture, self.transfer_base, 1)


if __name__ == '__main__': unittest.main()
