import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
import video_snapshot_store as store


class SnapshotStore(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.root=Path(self.tmp.name)/'fictional-idea';self.root.mkdir()
        self.source=self.root/'05-videos/video-one/working'; self.source.mkdir(parents=True)
        (self.source/'a').mkdir(); (self.source/'a/voice.wav').write_bytes(b'example audio')
        (self.source/'image.png').write_bytes(b'example image')
        items=[]
        for p,typ in [('a/voice.wav','audio/wav'),('image.png','image/png')]:
            data=(self.source/p).read_bytes()
            items.append({'path':p,'size':len(data),'sha256':hashlib.sha256(data).hexdigest(),'media_type':typ})
        self.manifest=json.dumps({'version':1,'files':items},sort_keys=True).encode()
        self.db=self.root/'fixture.db';self.con=store.connect_fixture(self.db);store.init_fixture_schema(self.con)
    def tearDown(self):
        self.con.close();self.tmp.cleanup()
    def snap(self):return store.snapshot_bundle(self.con,self.root,'video-one','rough_cut',self.source,self.manifest)
    def test_exact_bytes_versions_and_no_approval(self):
        a=self.snap();b=self.snap();self.assertEqual((a['version'],b['version']),(1,2))
        self.assertFalse(a['approved']);self.assertNotEqual(a['snapshot_path'],b['snapshot_path'])
        folder=self.root/a['snapshot_path'];self.assertEqual((folder/'manifest.json').read_bytes(),self.manifest)
        self.assertEqual((folder/'files/a/voice.wav').read_bytes(),b'example audio')
        self.assertEqual((folder/'files/image.png').read_bytes(),b'example image')
        self.assertEqual(self.con.execute('SELECT count(*) FROM video_snapshot_items').fetchone()[0],4)
        (self.source/'image.png').write_bytes(b'changed')
        self.assertEqual((folder/'files/image.png').read_bytes(),b'example image')
        self.assertEqual(store.pending_operations(self.con,self.root),[])
    def test_failure_before_rename_preserves_partial_and_never_approves(self):
        with patch.object(store,'_copy_exact',side_effect=OSError('disk full')):
            with self.assertRaises(store.SnapshotInterrupted) as caught:self.snap()
        op=caught.exception.operation_id
        self.assertEqual(store.pending_operations(self.con,self.root)[0]['state'],'partial_staging')
        with self.assertRaises(ValueError):store.recover_finalized_copy(self.con,self.root,op)
        self.assertEqual(self.con.execute('SELECT count(*) FROM video_snapshot_submissions').fetchone()[0],0)
        self.assertEqual(len(store.pending_operations(self.con,self.root)),1)
        # No implicit deletion of incomplete files.
        self.assertTrue(any((self.root/'snapshots').rglob('manifest.json')))
    def test_interrupted_after_rename_recovery_revalidates(self):
        original=store._finalize
        with patch.object(store,'_finalize',side_effect=OSError('simulated interruption')):
            with self.assertRaises(store.SnapshotInterrupted) as caught:self.snap()
        op=caught.exception.operation_id
        self.assertEqual(store.pending_operations(self.con,self.root)[0]['state'],'final_present')
        result=store.recover_finalized_copy(self.con,self.root,op)
        self.assertFalse(result['approved']);self.assertEqual(result['version'],1)
        self.assertEqual(store.pending_operations(self.con,self.root),[])
        with self.assertRaises(ValueError):store.recover_finalized_copy(self.con,self.root,op)
    def test_tampered_interrupted_copy_cannot_be_recovered(self):
        with patch.object(store,'_finalize',side_effect=OSError('interrupted')):
            with self.assertRaises(store.SnapshotInterrupted) as caught:self.snap()
        row=self.con.execute('SELECT final_path FROM video_snapshot_pending WHERE operation_id=?',(caught.exception.operation_id,)).fetchone()
        (self.root/row['final_path']/'files/image.png').write_bytes(b'changed')
        with self.assertRaises(ValueError):store.recover_finalized_copy(self.con,self.root,caught.exception.operation_id)
        self.assertEqual(self.con.execute('SELECT count(*) FROM video_snapshot_submissions').fetchone()[0],0)
        self.assertEqual(len(store.pending_operations(self.con,self.root)),1)
    def test_unsafe_ids_sources_or_corrupted_manifest_do_not_reserve(self):
        for ident in ('../bad','bad/path','', 'bad id'):
            with self.subTest(ident=ident):
                with self.assertRaises(ValueError):store.snapshot_bundle(self.con,self.root,ident,'rough_cut',self.source,self.manifest)
        with tempfile.TemporaryDirectory() as outside:
            with self.assertRaises(ValueError):store.snapshot_bundle(self.con,self.root,'video','step',outside,self.manifest)
        with self.assertRaises(ValueError):store.snapshot_bundle(self.con,self.root,'video','step',self.source,b'{}')
        self.assertEqual(len(store.pending_operations(self.con,self.root)),0)
    def test_refuses_existing_nonempty_database(self):
        other=store.connect_fixture(self.root/'parent.db');other.execute('CREATE TABLE existing_parent(id INTEGER)')
        with self.assertRaises(ValueError):store.init_fixture_schema(other)
        self.assertIsNotNone(other.execute("SELECT name FROM sqlite_master WHERE name='existing_parent'").fetchone());other.close()
    def test_parallel_reservations_have_unique_versions(self):
        def worker(_):
            c=store.connect_fixture(self.db)
            try:return store.snapshot_bundle(c,self.root,'video-one','rough_cut',self.source,self.manifest)
            finally:c.close()
        with ThreadPoolExecutor(max_workers=2) as pool: results=list(pool.map(worker,range(2)))
        self.assertEqual(sorted(r['version'] for r in results),[1,2])
        self.assertEqual(len({r['snapshot_path'] for r in results}),2)
        self.assertEqual(store.pending_operations(self.con,self.root),[])

if __name__=='__main__':unittest.main()
