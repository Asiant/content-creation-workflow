"""Full pinned-core validation on a disposable actual workflow fixture."""
import copy
import hashlib
import json
import sqlite3
import sys
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime'
sys.path.insert(0,str(RUNTIME))
import selective_workspace as ws
import selective_validate as validate


def sha(data): return hashlib.sha256(data).hexdigest()


def inventory(root):
    entries=[]
    for i,path in enumerate(sorted(p for p in root.rglob('*') if p.is_file())):
        if path.name in ('workflow.db-wal','workflow.db-shm','workflow.db-journal'): continue
        data=path.read_bytes(); h=sha(data)
        entries.append({'path':path.relative_to(root).as_posix(),'size':len(data),'sha256':h,
                        'objects':[{'file_id':'fixture-'+str(i),'size':len(data),'sha256':h}]})
    return {'schema':ws.SCHEMA,'project_id':'fictional','generation':'base','framework_commit':'a'*40,'files':entries}


class SelectiveCoreTests(unittest.TestCase):
    def test_real_disposable_workflow_rejects_unverified_gaps(self):
        import test_video_candidate_workflow as fixture
        case=fixture.FreshVideoCandidateWorkflowTests('test_additive_records_and_exact_source');case.setUp()
        try:
            case.start(); current=case.submit('video_brief'); root=case.h.idea
            historical_rel='snapshots/video/vid-one/video_brief/v2-fake.md'; historical=root/historical_rel
            historical.parent.mkdir(parents=True,exist_ok=True);historical.write_bytes(b'old fictional snapshot')
            missing='05-videos/vid-one/old-removed.wav'; missing_hash=sha(b'old wav')
            with sqlite3.connect(root/'workflow.db') as con:
                cursor=con.execute('insert into video_submissions(video_id,step,version,snapshot_path,sha256,input_submissions,created_at) values(?,?,?,?,?,?,?)',
                    ('vid-one','video_brief',2,historical_rel,sha(historical.read_bytes()),'{}','now'))
                old_id=cursor.lastrowid
                cursor=con.execute('insert into video_events(video_id,step,event_type,actor,submission_id,details,created_at) values(?,?,?,?,?,?,?)',
                    ('vid-one','video_brief','media_reference','agent',old_id,'{}','now'))
                ref=dict(relative_path=missing,size=7,sha256=missing_hash,media_type='audio/wav')
                con.execute('insert into video_media(video_id,step,submission_id,relative_path,reference_json,event_id) values(?,?,?,?,?,?)',
                    ('vid-one','video_brief',old_id,missing,json.dumps(ref),cursor.lastrowid))
            inv=inventory(root)
            with self.assertRaisesRegex(ValueError,'Recorded media missing'): validate.validate_core(inv,root,[])
            gap={'video_id':'vid-one','submission_id':old_id,'path':missing,'size':7,'sha256':missing_hash,
                 'reason':'Fictional prior removal','authorization':'fictional explicit fixture authorization'}
            # Even a claimed authorization cannot yet prove the media is inactive.
            with self.assertRaisesRegex(ValueError,'gaps are not yet supported'):
                validate.validate_core(inv,root,[gap])
            # Actual pinned bytes must still match even when metadata is supplied.
            file=root/'graph/workflow.yaml'; before=file.read_bytes();file.write_bytes(before+b'bad')
            with self.assertRaisesRegex(ValueError,'Core file does not match'):validate.validate_core(inv,root,[])
        finally:case.tearDown()


if __name__=='__main__':unittest.main()
