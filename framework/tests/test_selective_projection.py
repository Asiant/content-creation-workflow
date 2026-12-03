"""Offline projection planning; no Drive writes."""
import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME=Path(__file__).resolve().parents[1]/'runtime';sys.path.insert(0,str(RUNTIME))
import selective_workspace as ws
import selective_seal as seal
import selective_projection as projection


def sha(value):return hashlib.sha256(value).hexdigest()
def evidence(fid,size,digest):return {'file_id':fid,'parent_id':'folder','size':size,'sha256':digest,'verification':'remote_sha256','revision':None}
def entry(path,data,fid):return {'path':path,'size':len(data),'sha256':sha(data),'objects':[{'file_id':fid,'size':len(data),'sha256':sha(data)}]}
def current(fid,parent,name,data):return {'file_id':fid,'parent_id':parent,'name':name,'size':len(data),'sha256':sha(data),'verification':'remote_sha256'}


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.source=self.root/'source';self.source.write_bytes(b'new')
        self.inventory={'schema':ws.SCHEMA,'project_id':'fixture','generation':'g1','framework_commit':'a'*40,
                        'files':[entry('workflow.db',b'db','db'),entry('graph/workflow.yaml',b'graph','graph'),entry('graph/approval-provenance.json',b'provenance','provenance'),entry('draft.md',b'new','draft')]}
        self.inv=self.root/'inventory.json';self.inv.write_text(json.dumps(self.inventory))
        objects=[evidence(x['objects'][0]['file_id'],x['size'],x['sha256']) for x in self.inventory['files']]
        self.marker={'schema':seal.SCHEMA,'project_id':'fixture','generation':'g1','destination_folder_id':'folder',
                     'manifest':evidence('manifest',self.inv.stat().st_size,sha(self.inv.read_bytes())), 'objects':objects,
                     'identity':{'run_id':'idea','graph_version':'0.5.0','graph_sha256':sha(b'graph'),'video':False,'historical_gaps':[]},
                     'last_task':None,'previous':None,'evidence_source':seal.EVIDENCE_SOURCE,'limitations':['fixture only']}
    def tearDown(self):self.temp.cleanup()

    def test_initial_projection_and_refresh_preserve_history(self):
        plan=projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[],None,True,1024)
        staged=current('new-id','current-folder',plan['stage_name'],b'new')
        final=current('new-id','current-folder','draft.md',b'new')
        prior=projection.complete(plan,staged,None,final,[final],True)
        self.assertEqual(prior['current']['file_id'],'new-id')
        # A later projection must prove its old current is the recognized object.
        plan2=projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[final],prior,True,1024)
        staged2=current('next-id','current-folder',plan2['stage_name'],b'new')
        old=current('new-id','history-folder',plan2['archive_name'],b'new')
        final2=current('next-id','current-folder','draft.md',b'new')
        new=projection.complete(plan2,staged2,old,final2,[final2],True)
        self.assertEqual(new['current']['file_id'],'next-id');self.assertEqual(old['file_id'],'new-id')
        with self.assertRaisesRegex(ValueError,'Archived'):projection.complete(plan2,staged2,None,final2,[final2],True)

    def test_unrecognized_or_external_change_is_not_overwritten(self):
        old=current('old','current-folder','draft.md',b'old')
        with self.assertRaisesRegex(ValueError,'not a recognized'):projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[old],None,True,1024)
        prior={'schema':projection.RECEIPT,'project_id':'fixture','generation':'g0','path':'draft.md','current':old}
        changed=current('old','current-folder','draft.md',b'changed outside')
        with self.assertRaisesRegex(ValueError,'changed outside'):projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[changed],prior,True,1024)
        with self.assertRaisesRegex(ValueError,'missing'):projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[],prior,True,1024)
        with self.assertRaisesRegex(ValueError,'Ambiguous'):projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[old,old],prior,True,1024)

    def test_limit_listing_and_evidence_fail_closed(self):
        with self.assertRaisesRegex(ValueError,'complete current-name'):projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[],None,False,1024)
        with self.assertRaisesRegex(ValueError,'exceeds connector'):projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[],None,True,2)
        plan=projection.make_plan(self.marker,self.inv,'draft.md',self.source,'current-folder','history-folder',[],None,True,1024)
        staged=current('new-id','current-folder',plan['stage_name'],b'new');final=current('different-id','current-folder','draft.md',b'new')
        with self.assertRaisesRegex(ValueError,'Final projection'):projection.complete(plan,staged,None,final,[final],True)
        with self.assertRaisesRegex(ValueError,'complete final listing'):projection.complete(plan,staged,None,final,[final,final],True)
        with self.assertRaisesRegex(ValueError,'complete final listing'):projection.complete(plan,staged,None,final,[final],False)
        bad=copy.deepcopy(staged);bad['verification']='metadata_only'
        with self.assertRaisesRegex(ValueError,'not verified'):projection.complete(plan,bad,None,final,[final],True)


if __name__=='__main__':unittest.main()
