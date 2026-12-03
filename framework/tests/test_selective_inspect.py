"""Read-only inventory planning tests on a fictional SQLite project."""
import copy
import hashlib
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime'
sys.path.insert(0, str(RUNTIME))
import selective_inspect as inspect
import selective_workspace as ws


def sha(data): return hashlib.sha256(data).hexdigest()


def entry(path, data, fid):
    digest = sha(data)
    return {'path':path,'size':len(data),'sha256':digest,'objects':[{'file_id':fid,'size':len(data),'sha256':digest}]}


class SelectiveInspectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name); self.db = self.root/'workflow.db'
        self.graph = b'workflow: fictional graph\n'; self.snapshot = b'approved snapshot'; self.media = b'active wav'
        with sqlite3.connect(self.db) as con:
            con.executescript('''
                CREATE TABLE helper_runs(graph_version TEXT, graph_sha256 TEXT, graph_yaml TEXT);
                CREATE TABLE helper_submissions(snapshot_path TEXT, sha256 TEXT);
                CREATE TABLE video_meta(version TEXT);
                CREATE TABLE video_records(video_id TEXT, display_name TEXT, status TEXT, workbook_snapshot TEXT, workbook_sha256 TEXT);
                CREATE TABLE video_submissions(id INTEGER PRIMARY KEY, video_id TEXT, snapshot_path TEXT, sha256 TEXT);
                CREATE TABLE video_steps(video_id TEXT, latest_submission INTEGER, approved_submission INTEGER);
                CREATE TABLE video_media(id INTEGER, video_id TEXT, submission_id INTEGER, relative_path TEXT, reference_json TEXT);
            ''')
            con.execute('insert into helper_runs values(?,?,?)', ('0.5.0',sha(self.graph),self.graph.decode()))
            con.execute('insert into helper_submissions values(?,?)', ('snapshots/parent.md',sha(self.snapshot)))
            con.execute('insert into video_records values(?,?,?,?,?)', ('video-001','Fictional','active','snapshots/book.xlsx',sha(b'workbook')))
            con.execute('insert into video_records values(?,?,?,?,?)', ('video-002','Other','active','snapshots/book.xlsx',sha(b'workbook')))
            con.execute('insert into video_submissions values(?,?,?,?)',(1,'video-001','snapshots/video/v1.md',sha(self.snapshot)))
            con.execute('insert into video_submissions values(?,?,?,?)',(2,'video-001','snapshots/video/v0.md',sha(self.snapshot)))
            con.execute('insert into video_submissions values(?,?,?,?)',(3,'video-002','snapshots/other.md',sha(self.snapshot)))
            con.execute('insert into video_steps values(?,?,?)',('video-001',1,1))
            ref = dict(relative_path='05-videos/video-001/audio.wav',size=len(self.media),sha256=sha(self.media),media_type='audio/wav')
            old = dict(relative_path='05-videos/video-001/old.wav',size=4,sha256=sha(b'gone'),media_type='audio/wav')
            con.execute('insert into video_media values(?,?,?,?,?)',(1,'video-001',1,ref['relative_path'],json.dumps(ref)))
            con.execute('insert into video_media values(?,?,?,?,?)',(2,'video-001',2,old['relative_path'],json.dumps(old)))
        files = [('workflow.db',self.db.read_bytes()),('graph/workflow.yaml',self.graph),
                 ('graph/approval-provenance.json',b'p'),('video-graph/workflow.yaml',b'v'),
                 ('video-graph/graph-approval.json',b'g'),('video-graph/design-approval.json',b'd'),
                 ('AGENTS.md',b'agents'),('03-branding/production-defaults.md',b'defaults'),
                 ('snapshots/parent.md',self.snapshot),('snapshots/book.xlsx',b'workbook'),
                 ('snapshots/video/v1.md',self.snapshot),('snapshots/video/v0.md',self.snapshot),
                 ('snapshots/other.md',self.snapshot),('05-videos/video-001/audio.wav',self.media),
                 ('05-videos/video-002/large.mp4',b'untouched')]
        self.inv = {'schema':ws.SCHEMA,'project_id':'fixture','generation':'generation', 'framework_commit':'a'*40,
                    'files':[entry(path,data,'object'+str(i)) for i,(path,data) in enumerate(files)]}
    def tearDown(self): self.tmp.cleanup()

    def test_hints_include_recorded_inputs_but_not_other_video_media(self):
        result = inspect.inspect_video(self.inv,self.db,'video-001')
        paths = {x['path'] for x in result['files']}
        self.assertIn('workflow.db',paths); self.assertIn('snapshots/parent.md',paths)
        self.assertIn('snapshots/video/v0.md',paths); self.assertIn('05-videos/video-001/audio.wav',paths)
        self.assertIn('03-branding/production-defaults.md',paths)
        self.assertNotIn('snapshots/other.md',paths); self.assertNotIn('05-videos/video-002/large.mp4',paths)
        self.assertEqual(result['historical_media_not_selected'][0]['inventory_status'],'missing')
        self.assertIn('not fully discovered',result['limitations'][1])

    def test_unknown_video_missing_active_and_snapshot_hash_fail(self):
        with self.assertRaisesRegex(ValueError,'Unknown video'): inspect.inspect_video(self.inv,self.db,'video-unknown')
        inv = copy.deepcopy(self.inv); inv['files'] = [x for x in inv['files'] if x['path']!='05-videos/video-001/audio.wav']
        with self.assertRaisesRegex(ValueError,'missing from inventory'): inspect.inspect_video(inv,self.db,'video-001')
        inv = copy.deepcopy(self.inv)
        i = next(i for i,e in enumerate(inv['files']) if e['path']=='snapshots/video/v1.md')
        inv['files'][i] = entry('snapshots/video/v1.md', b'tampered', 'newid')
        with self.assertRaisesRegex(ValueError,'hash differs'): inspect.inspect_video(inv,self.db,'video-001')

    def test_database_mismatch_graph_mismatch_and_sidecars_fail(self):
        original = self.db.read_bytes(); self.db.write_bytes(original+b'tamper')
        with self.assertRaisesRegex(ValueError,'does not match'): inspect.inspect_video(self.inv,self.db,'video-001')
        self.db.write_bytes(original)
        inv = copy.deepcopy(self.inv)
        i = next(i for i,e in enumerate(inv['files']) if e['path']=='graph/workflow.yaml')
        inv['files'][i] = entry('graph/workflow.yaml',b'changed','changed')
        with self.assertRaisesRegex(ValueError,'graph identity'): inspect.inspect_video(inv,self.db,'video-001')
        (self.root/'workflow.db-wal').write_bytes(b'wal')
        with self.assertRaisesRegex(ValueError,'sidecars'): inspect.inspect_video(self.inv,self.db,'video-001')

    def test_historical_mismatch_is_reported_not_excused(self):
        inv = copy.deepcopy(self.inv); inv['files'].append(entry('05-videos/video-001/old.wav',b'changed','historic'))
        result = inspect.inspect_video(inv,self.db,'video-001')
        self.assertEqual(result['historical_media_not_selected'][0]['inventory_status'],'different')
        self.assertNotIn('05-videos/video-001/old.wav',{x['path'] for x in result['files']})


class ActualWorkflowFixtureTests(unittest.TestCase):
    def test_hints_from_real_disposable_workflow_schema(self):
        import test_video_candidate_workflow as fixture
        case = fixture.FreshVideoCandidateWorkflowTests('test_additive_records_and_exact_source')
        case.setUp()
        try:
            case.start(); submitted = case.submit('video_brief')
            root = case.h.idea; files = []
            for i, path in enumerate(sorted(p for p in root.rglob('*') if p.is_file())):
                if path.name in ('workflow.db-wal', 'workflow.db-shm', 'workflow.db-journal'): continue
                files.append(entry(path.relative_to(root).as_posix(), path.read_bytes(), 'id'+str(i)))
            files.append(entry('05-videos/unrelated/huge.mp4',b'not fetched','remote-other'))
            inventory = {'schema':ws.SCHEMA,'project_id':'fictional','generation':'g1','framework_commit':'a'*40,'files':files}
            result = inspect.inspect_video(inventory,root/'workflow.db','vid-one')
            selected = {x['path'] for x in result['files']}
            self.assertIn(submitted['snapshot_path'], selected)
            self.assertNotIn('05-videos/unrelated/huge.mp4', selected)
        finally:
            case.tearDown()


if __name__ == '__main__': unittest.main()
