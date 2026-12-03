"""Offline tests on disposable projects and invented transfer results."""
import json
import io
import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

FRAMEWORK = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(FRAMEWORK / 'runtime'))
import checkpoint as cp
import checkpoint_receipts as receipts


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        f = self.root / 'team' / 'framework'; f.mkdir(parents=True)
        shutil.copytree(FRAMEWORK/'runtime', f/'runtime', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(FRAMEWORK/'workflows', f/'workflows')
        result = subprocess.run([sys.executable, str(f/'runtime/workflow_helper.py'), 'start', '--idea', 'sample', '--display-name', 'Fixture'], cwd=f.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.idea = f.parent/'ideas'/'sample'; self.staging = self.root/'staging'
        (self.idea/'empty').write_bytes(b''); (self.idea/'review-cache-audit.txt').write_bytes(b'notes\x00')
        (self.idea/'unused-dir').mkdir()
    def tearDown(self): self.tmp.cleanup()
    def prepared(self): return cp.prepare(self.idea, self.staging, 16384)
    def test_roundtrip(self):
        checkpoint = self.prepared(); result = cp.verify(checkpoint)
        self.assertEqual(result['identity']['graph_version'], '0.5.0')
        destination = self.root/'restored'; r = cp.restore(checkpoint, destination)
        self.assertEqual(r['idea_dir'], str(destination)); self.assertEqual((destination/'review-cache-audit.txt').read_bytes(), b'notes\x00')
        self.assertEqual((destination/'empty').read_bytes(), b''); self.assertTrue((destination/'unused-dir').is_dir())
        status = subprocess.run([sys.executable, str(self.idea.parents[1]/'framework/runtime/workflow_helper.py'), 'status', '--idea-dir', str(destination)], capture_output=True, text=True)
        self.assertEqual(status.returncode, 0, status.stderr)
        for root in (self.idea, destination):
            with sqlite3.connect(root/'workflow.db') as con:
                self.assertEqual(con.execute('select count(*) from helper_runs').fetchone()[0], 1)
        with self.assertRaises(ValueError): cp.restore(checkpoint, destination)
        self.assertEqual((destination/'review-cache-audit.txt').read_bytes(), b'notes\x00')
    def test_backup_includes_committed_wal_with_paused_writer(self):
        connection = sqlite3.connect(self.idea/'workflow.db')
        try:
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('CREATE TABLE checkpoint_fixture(value TEXT)')
            connection.execute("INSERT INTO checkpoint_fixture VALUES('committed in WAL')")
            connection.commit()  # no further writes during capture
            c = self.prepared(); target = self.root/'wal-restored'; cp.restore(c, target)
            with sqlite3.connect(target/'workflow.db') as restored:
                self.assertEqual(restored.execute('SELECT value FROM checkpoint_fixture').fetchone()[0], 'committed in WAL')
            inventory = json.loads((c/'inventory.json').read_text())
            self.assertNotIn('workflow.db-wal', {x['path'] for x in inventory['entries']})
        finally: connection.close()

    def test_staging_and_credentials(self):
        with self.assertRaises(ValueError): cp.prepare(self.idea, self.idea/'stage', 100)
        (self.idea/'.env').write_text('secret')
        with self.assertRaises(ValueError): self.prepared()
    def test_parts_corrupt_missing_unexpected(self):
        c = self.prepared(); part = c/'archive.part00000'; raw = part.read_bytes()
        part.write_bytes(raw[:-1])
        with self.assertRaises(ValueError): cp.verify(c)
        part.write_bytes(raw); (c/'archive.part99999').write_bytes(b'extra')
        with self.assertRaises(ValueError): cp.verify(c)
        (c/'archive.part99999').unlink(); part.unlink()
        with self.assertRaises(ValueError): cp.verify(c)
    def test_symlink_and_special(self):
        (self.idea/'link').symlink_to('empty')
        with self.assertRaises(ValueError): self.prepared()
        (self.idea/'link').unlink(); os.mkfifo(self.idea/'fifo')
        with self.assertRaises(ValueError): self.prepared()
    def test_missing_snapshot(self):
        with sqlite3.connect(self.idea/'workflow.db') as con:
            con.execute("insert into helper_submissions(run_id,step,version,original_path,snapshot_path,sha256,input_versions,created_at) values(?,?,?,?,?,?,?,?)", ('idea','initial_channel_brief',1,'x','snapshots/missing','0'*64,'{}','now'))
        with self.assertRaises(ValueError): self.prepared()
    def test_missing_referenced_video_media_fails(self):
        f = self.idea.parents[1]/'framework'
        result = subprocess.run([sys.executable, str(f/'runtime/video_candidate_cli.py'), 'fresh', '--team-dir', str(f.parent), '--slug', 'video', '--display-name', 'Fixture'], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        root = f.parent/'ideas'/'video'
        (root/'snapshots'/'test').write_bytes(b'snapshot')
        with sqlite3.connect(root/'workflow.db') as con:
            con.execute("insert into video_records values(?,?,?,?,?,?,?,?,?,?,?,?,?)", ('v', 'V', 'r', 'i', 1, 1, 1, 1, 'x', 'x', '{}', 'active', 'now'))
            con.execute("insert into video_submissions values(?,?,?,?,?,?,?,?)", (1, 'v', 'render', 1, 'snapshots/test', hashlib.sha256(b'snapshot').hexdigest(), '{}', 'now'))
            con.execute("insert into video_events values(?,?,?,?,?,?,?,?)", (1, 'v', 'render', 'media_reference', 'agent', 1, '{}', 'now'))
            ref = dict(relative_path='media/missing.mp4', size=2, sha256=hashlib.sha256(b'hi').hexdigest(), media_type='video/mp4')
            con.execute("insert into video_media values(?,?,?,?,?,?,?)", (1, 'v', 'render', 1, ref['relative_path'], json.dumps(ref), 1))
        with self.assertRaisesRegex(ValueError, 'media|Media'): cp.prepare(root, self.staging, 16384)

    def test_receipt_requires_content_verification(self):
        c = self.prepared(); m = json.loads((c/'manifest.json').read_text())
        records = [m['inventory'], *m['parts'], cp.record(c/'manifest.json', 'manifest.json')]
        objs = [dict(name=x['name'], file_id='id'+str(i), size=x['size'], sha256=x['sha256'], verification='remote_sha256', revision=None) for i,x in enumerate(records)]
        r = dict(schema=receipts.RECEIPT, checkpoint_id=m['checkpoint_id'], destination_folder_id='folder', state='verified', objects=objs, limitations=[], completion_record_id=None)
        completed = receipts.completion(c,r)
        self.assertEqual(completed['checkpoint_id'],m['checkpoint_id'])
        record = c/'completion.json'; cp.json_write(record, completed)
        checked = subprocess.run([sys.executable, str(FRAMEWORK/'runtime/checkpoint_receipts.py'), 'completion-check', '--receipt', str(record), '--checkpoint-dir', str(c)], capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        objs[0]['verification'] = 'metadata_only'
        with self.assertRaises(ValueError): receipts.completion(c,r)
        objs[0]['verification'] = 'remote_sha256'; objs[0]['size'] += 1
        with self.assertRaises(ValueError): receipts.completion(c,r)
        objs[0]['size'] -= 1; r['state'] = 'uncertain'
        with self.assertRaises(ValueError): receipts.completion(c,r)
    def rewrite_archive(self, c, make):
        m = json.loads((c/'manifest.json').read_text())
        payload = b''.join((c/x['name']).read_bytes() for x in m['parts'])
        stream = io.BytesIO(payload)
        with tarfile.open(fileobj=stream, mode='r:') as tar:
            entries = [(x, tar.extractfile(x).read() if x.isfile() else None) for x in tar]
        out = io.BytesIO()
        with tarfile.open(fileobj=out, mode='w') as tar:
            for info, data in entries: tar.addfile(info, io.BytesIO(data) if data is not None else None)
            make(tar, entries)
        for x in m['parts']: (c/x['name']).unlink()
        part = c/'archive.part00000'; part.write_bytes(out.getvalue())
        m['parts'] = [cp.record(part, part.name)]; cp.json_write(c/'manifest.json', m)

    def test_reject_duplicate_traversal_links_and_unexpected_members(self):
        for kind in ('duplicate', 'traversal', 'symlink', 'extra'):
            with self.subTest(kind=kind):
                c = self.prepared()
                def inject(tar, entries):
                    if kind == 'duplicate':
                        info, data = entries[0]; tar.addfile(info, io.BytesIO(data) if data is not None else None)
                    else:
                        info = tarfile.TarInfo('../escape' if kind == 'traversal' else 'unlisted')
                        if kind == 'symlink': info.type=tarfile.SYMTYPE; info.linkname='empty'
                        tar.addfile(info)
                self.rewrite_archive(c, inject)
                with self.assertRaises(ValueError): cp.verify(c)

    def test_inventory_collisions_and_bomb_limits(self):
        for change in ('collision', 'expansion'):
            c = self.prepared(); manifest = json.loads((c/'manifest.json').read_text()); inv = json.loads((c/'inventory.json').read_text())
            if change == 'collision': inv['entries'].append(dict(inv['entries'][0]))
            else:
                item = next(x for x in inv['entries'] if x['type'] == 'file'); item['size'] = cp.MAX_FILE + 1
            cp.json_write(c/'inventory.json', inv); manifest['inventory'] = cp.record(c/'inventory.json', 'inventory.json'); cp.json_write(c/'manifest.json', manifest)
            with self.assertRaises(ValueError): cp.verify(c)

    def test_completion_candidates_ignore_partial(self):
        c = self.prepared(); m = json.loads((c/'manifest.json').read_text())
        records = [m['inventory'], *m['parts'], cp.record(c/'manifest.json', 'manifest.json')]
        objects = [dict(name=x['name'], file_id='id'+str(i), size=x['size'], sha256=x['sha256'], verification='download_sha256', revision=None) for i,x in enumerate(records)]
        r = dict(schema=receipts.RECEIPT, checkpoint_id=m['checkpoint_id'], destination_folder_id='folder', state='verified', objects=objects, limitations=[], completion_record_id=None)
        completed = receipts.completion(c,r)
        self.assertEqual(receipts.completion_candidate(completed), m['checkpoint_id'])
        with self.assertRaises(ValueError): receipts.completion_candidate(r)
        completed['objects'][0]['verification'] = 'metadata_only'
        with self.assertRaises(ValueError): receipts.completion_candidate(completed)

    def test_unknown_version(self):
        from unittest.mock import patch
        with patch.object(cp.subprocess, 'run', side_effect=OSError('git unavailable')): self.assertEqual(cp.version(), 'unknown')

if __name__ == '__main__': unittest.main()
