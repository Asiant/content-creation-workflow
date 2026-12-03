"""Selective baseline/commit tests using a disposable real workflow fixture."""
import copy
import hashlib
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME=Path(__file__).resolve().parents[1]/'runtime';sys.path.insert(0,str(RUNTIME))
import selective_workspace as ws
import selective_capture as capture
import selective_transfer as transfer
import selective_seal as seal
from test_selective_validate import inventory


def evidence(fid,size,digest,parent='fixture-folder'):
    return {'file_id':fid,'parent_id':parent,'size':size,'sha256':digest,'verification':'remote_sha256','revision':None}


def file_evidence(fid,path):
    data=Path(path).read_bytes();return evidence(fid,len(data),hashlib.sha256(data).hexdigest())


class SelectiveSealTests(unittest.TestCase):
    def test_real_fixture_baseline_save_and_resume_record(self):
        import test_video_candidate_workflow as fixture
        case=fixture.FreshVideoCandidateWorkflowTests('test_additive_records_and_exact_source');case.setUp()
        with tempfile.TemporaryDirectory() as temp:
            try:
                case.start();submitted=case.submit('video_brief');root=case.h.idea;work=Path(temp)
                base=inventory(root);basefile=work/'base.json';basefile.write_text(json.dumps(base,indent=2)+'\n')
                evid=[evidence(obj['file_id'],obj['size'],obj['sha256']) for f in base['files'] for obj in f['objects']]
                manifest_ev=file_evidence('base-manifest',basefile)
                with self.assertRaisesRegex(ValueError,'complete inventory'):
                    seal.baseline(basefile,root,[],'fixture-folder',manifest_ev,evid,'vid-one',False,True)
                record=seal.baseline(basefile,root,[],'fixture-folder',manifest_ev,evid,'vid-one',True,True)
                self.assertEqual(record['identity']['graph_version'],'0.5.0');self.assertTrue(record['identity']['video'])
                previous=work/'previous.json';previous.write_text(json.dumps(record,indent=2)+'\n')
                seal.validate_marker(json.loads(previous.read_text()),basefile,'fixture-folder')
                bad=copy.deepcopy(record);bad['objects'].pop()
                with self.assertRaisesRegex(ValueError,'Missing content verification'):seal.validate_marker(bad,basefile,'fixture-folder')
                bad=copy.deepcopy(record);bad['objects'][0]['verification']='metadata_only'
                with self.assertRaisesRegex(ValueError,'content verification'):seal.validate_marker(bad,basefile,'fixture-folder')
                bad=copy.deepcopy(record);bad['identity']['graph_sha256']='f'*64
                with self.assertRaisesRegex(ValueError,'workflow identity'):seal.validate_marker(bad,basefile,'fixture-folder')
                bad=copy.deepcopy(record);bad['manifest']['size']+=1
                with self.assertRaisesRegex(ValueError,'size mismatch'):seal.validate_marker(bad,basefile,'fixture-folder')
                (root/'new-draft.md').write_bytes(b'synthetic draft change')
                cs=work/'capture';cs.mkdir();ts=work/'transfers';ts.mkdir()
                captured=capture.capture(base,root,cs,['workflow.db','new-draft.md'],True)
                prepared=transfer.prepare(base,captured['stage'],ts,part_size=300000)
                plan=prepared['plan'];stage=Path(prepared['stage'])
                parts=[part for f in plan['files'] for part in f['parts']]
                objs=[{'name':part['name'],'file_id':'uploaded-'+part['name'],'parent_id':'fixture-folder',
                       'size':part['size'],'sha256':part['sha256'],'verification':'remote_sha256','revision':None} for part in parts]
                receipt={'schema':transfer.RECEIPT,'plan_id':plan['plan_id'],'destination_folder_id':'fixture-folder','state':'verified','objects':objs}
                candidate=transfer.candidate(base,captured['stage'],stage,receipt)
                candfile=work/'candidate.json';candfile.write_text(json.dumps(candidate,indent=2)+'\n')
                core=work/'core';core.mkdir();shutil.copytree(root/'graph',core/'graph');shutil.copytree(root/'video-graph',core/'video-graph')
                shutil.copyfile(Path(captured['stage'])/'files/workflow.db',core/'workflow.db')
                old_ev=file_evidence('base-completion',previous);new_ev=file_evidence('new-manifest',candfile)
                with self.assertRaisesRegex(ValueError,'paused'):
                    seal.advance(basefile,previous,old_ev,captured['stage'],stage,receipt,candfile,core,[],new_ev,'vid-one',False)
                next_record=seal.advance(basefile,previous,old_ev,captured['stage'],stage,receipt,candfile,core,[],new_ev,'vid-one',True)
                self.assertEqual(next_record['previous']['file_id'],'base-completion')
                self.assertEqual(next_record['generation'],plan['plan_id'])
                self.assertEqual(next_record['identity']['graph_sha256'],record['identity']['graph_sha256'])
                self.assertEqual(seal.validate_marker(next_record,candfile,'fixture-folder')['last_task'],'vid-one')
                old_by_path={e['path']:e for e in base['files']};new_by_path={e['path']:e for e in candidate['files']}
                self.assertEqual(old_by_path[submitted['snapshot_path']],new_by_path[submitted['snapshot_path']])
                bad_receipt=copy.deepcopy(receipt);bad_receipt['state']='partial';bad_receipt['objects'].pop()
                with self.assertRaisesRegex(ValueError,'verified content'):
                    seal.advance(basefile,previous,old_ev,captured['stage'],stage,bad_receipt,candfile,core,[],new_ev,'vid-one',True)
                wrong=copy.deepcopy(old_ev);wrong['sha256']='0'*64
                with self.assertRaisesRegex(ValueError,'hash mismatch'):
                    seal.advance(basefile,previous,wrong,captured['stage'],stage,receipt,candfile,core,[],new_ev,'vid-one',True)
            finally:case.tearDown()


if __name__=='__main__':unittest.main()
