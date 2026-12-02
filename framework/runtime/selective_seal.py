#!/usr/bin/env python3
"""Offline validation and completion records for selective Drive workspaces.

Connector results and human assertions are supplied, not independently queried
or authenticated. The caller uploads the resulting record last and verifies it.
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

import selective_capture as capture
import selective_transfer as transfer
import selective_validate as validate
import selective_workspace as ws

SCHEMA = 'arena-selective-workspace-v1/completion'
EVIDENCE_SOURCE = 'operator-supplied connector evidence; no independent remote access'


def _evidence(obj, expected_id=None, expected_size=None, expected_hash=None, parent=None):
    fields = {'file_id','parent_id','size','sha256','verification','revision'}
    if not isinstance(obj,dict) or set(obj) != fields: ws.fail('Invalid connector evidence')
    ws._id(obj['file_id']); ws._id(obj['parent_id']); ws._size(obj['size'],ws.MAX_FILE); ws._hash(obj['sha256'])
    if obj['verification'] not in ('remote_sha256','download_sha256'): ws.fail('Object requires content verification')
    if obj['revision'] is not None and (not isinstance(obj['revision'],str) or len(obj['revision']) > 256 or '://' in obj['revision']): ws.fail('Invalid revision')
    if expected_id is not None and obj['file_id'] != expected_id: ws.fail('Object ID mismatch')
    if expected_size is not None and obj['size'] != expected_size: ws.fail('Object size mismatch')
    if expected_hash is not None and obj['sha256'] != expected_hash: ws.fail('Object hash mismatch')
    if parent is not None and obj['parent_id'] != parent: ws.fail('Object parent mismatch')
    return obj


def _objects(inventory, evidence):
    ws.validate_manifest(inventory)
    expected = {}
    for file in inventory['files']:
        for obj in file['objects']:
            expected[obj['file_id']] = (obj['size'],obj['sha256'])
    if not isinstance(evidence,list): ws.fail('Object evidence must be a list')
    seen = {}
    for item in evidence:
        _evidence(item)
        fid=item['file_id']
        if fid in seen or fid not in expected: ws.fail('Unexpected or duplicate object evidence')
        size,digest=expected[fid]; _evidence(item,fid,size,digest)
        seen[fid]=item
    if set(seen) != set(expected): ws.fail('Missing content verification for inventory object')
    return seen


def _inventory_file(inventory_file):
    path=Path(inventory_file)
    value=ws.read_json(path); ws.validate_manifest(value)
    size,digest=capture._hash(path)
    if size > 32*1024**2: ws.fail('Inventory exceeds local JSON limit')
    return value,size,digest


def _task(value):
    if value is not None and (not isinstance(value,str) or not value.strip() or len(value)>256 or '://' in value or any(ord(c)<32 for c in value)):
        ws.fail('Invalid last-task hint')


def _identity(value):
    fields={'run_id','graph_version','graph_sha256','video','historical_gaps'}
    if not isinstance(value,dict) or set(value)!=fields: ws.fail('Invalid workflow identity')
    ws._id(value['run_id']); ws._hash(value['graph_sha256'])
    if value['graph_version'] not in ('0.4.0','0.5.0') or type(value['video']) is not bool or not isinstance(value['historical_gaps'],list): ws.fail('Invalid workflow identity')
    if value['historical_gaps']: ws.fail('Historical media gaps are not yet supported')


def validate_marker(record, inventory_file, folder=None):
    """Check a downloaded marker and inventory; not its authenticity/existence."""
    fields={'schema','project_id','generation','destination_folder_id','manifest','objects','identity','last_task','previous','evidence_source','limitations'}
    if not isinstance(record,dict) or set(record)!=fields or record['schema'] != SCHEMA: ws.fail('Invalid completion record')
    inventory,size,digest=_inventory_file(inventory_file)
    ws._id(record['project_id']); ws._id(record['generation']); ws._id(record['destination_folder_id'])
    if (record['project_id'],record['generation']) != (inventory['project_id'],inventory['generation']): ws.fail('Completion identity mismatch')
    if folder is not None and record['destination_folder_id'] != folder: ws.fail('Completion destination mismatch')
    _evidence(record['manifest'],expected_size=size,expected_hash=digest,parent=record['destination_folder_id'])
    evidence=_objects(inventory,record['objects'])
    if record['manifest']['file_id'] in evidence: ws.fail('Manifest ID duplicates a project object')
    _identity(record['identity']); _task(record['last_task'])
    paths={item['path']:item for item in inventory['files']}
    if 'workflow.db' not in paths or 'graph/workflow.yaml' not in paths or 'graph/approval-provenance.json' not in paths or paths['graph/workflow.yaml']['sha256'] != record['identity']['graph_sha256']:
        ws.fail('Completion workflow identity does not match inventory')
    if record['identity']['video'] and not {'video-graph/workflow.yaml','video-graph/graph-approval.json','video-graph/design-approval.json'}.issubset(paths):
        ws.fail('Completion video pin is missing from inventory')
    previous=record['previous']
    if previous is not None:
        if not isinstance(previous,dict) or set(previous)!={'file_id','size','sha256','generation'}: ws.fail('Invalid prior completion')
        ws._id(previous['file_id']);ws._size(previous['size'],32*1024**2);ws._hash(previous['sha256']);ws._id(previous['generation'])
        if previous['generation']==record['generation'] or previous['file_id'] in evidence or previous['file_id']==record['manifest']['file_id']: ws.fail('Invalid prior completion identity')
    if record['evidence_source']!=EVIDENCE_SOURCE: ws.fail('Invalid evidence source')
    if not isinstance(record['limitations'],list) or not all(isinstance(x,str) and x and '://' not in x for x in record['limitations']): ws.fail('Invalid limitations')
    return {'project_id':record['project_id'],'generation':record['generation'],'last_task':record['last_task'],
            'note':'Candidate record and inventory bytes checked; remote existence and authenticity not independently verified.'}


def _new_record(inventory_file, core_dir, gaps, folder, manifest_evidence, objects, last_task, previous):
    ws._id(folder); _task(last_task)
    inventory,size,digest=_inventory_file(inventory_file)
    _evidence(manifest_evidence,expected_size=size,expected_hash=digest,parent=folder)
    object_map=_objects(inventory,objects)
    if manifest_evidence['file_id'] in object_map: ws.fail('Manifest ID duplicates project object')
    identity=validate.validate_core(inventory,core_dir,gaps)
    record={'schema':SCHEMA,'project_id':inventory['project_id'],'generation':inventory['generation'],
            'destination_folder_id':folder,'manifest':manifest_evidence,'objects':sorted(objects,key=lambda x:x['file_id']),
            'identity':identity,'last_task':last_task,'previous':previous,'evidence_source':EVIDENCE_SOURCE,
            'limitations':['Human supplied evidence and inventory completeness assertions are not independently authenticated.',
                           'Prior remote object availability is not guaranteed; verify each selected download.',
                           'Single active session and paused writers are externally coordinated.',
                           'Unrecorded external dependencies and secrets require separate review.']}
    validate_marker(record,inventory_file,folder)
    return record


def baseline(inventory_file, core_dir, gaps, folder, manifest_evidence, objects, last_task,
             scope_reviewed=False, writers_paused=False):
    if scope_reviewed is not True or writers_paused is not True: ws.fail('Confirm complete inventory scope and paused writers')
    return _new_record(inventory_file,core_dir,gaps,folder,manifest_evidence,objects,last_task,None)


def advance(baseline_file, previous_file, previous_evidence, capture_dir, stage, receipt,
            candidate_file, core_dir, gaps, manifest_evidence, last_task, writers_paused=False):
    if writers_paused is not True: ws.fail('Confirm writers are paused')
    base,_,_=_inventory_file(baseline_file)
    prior=ws.read_json(previous_file); validate_marker(prior,baseline_file)
    previous_size,previous_sha=capture._hash(Path(previous_file))
    _evidence(previous_evidence,expected_size=previous_size,expected_hash=previous_sha,parent=prior['destination_folder_id'])
    if previous_evidence['file_id']==prior['manifest']['file_id'] or previous_evidence['file_id'] in {e['file_id'] for e in prior['objects']}: ws.fail('Previous completion ID collides with a stored object')
    candidate=transfer.candidate(base,capture_dir,stage,receipt)
    actual,_,_=_inventory_file(candidate_file)
    if actual != candidate: ws.fail('Uploaded candidate inventory does not match the validated transfer')
    if receipt['destination_folder_id']!=prior['destination_folder_id']: ws.fail('Transfer destination differs from baseline')
    old={e['file_id']:e for e in prior['objects']}; new={}
    for obj in receipt['objects']:
        new[obj['file_id']]={k:obj[k] for k in ('file_id','parent_id','size','sha256','verification','revision')}
    needed={obj['file_id'] for f in candidate['files'] for obj in f['objects']}
    objects=[]
    for fid in sorted(needed):
        if fid in new: objects.append(new[fid])
        elif fid in old: objects.append(old[fid])
        else: ws.fail('Candidate object has no verified evidence')
    previous={'file_id':previous_evidence['file_id'],'size':previous_size,'sha256':previous_sha,'generation':prior['generation']}
    return _new_record(candidate_file,core_dir,gaps,prior['destination_folder_id'],manifest_evidence,objects,last_task,previous)


def _write_new(path,data):
    path=Path(path)
    with path.open('x',encoding='utf-8') as f: json.dump(data,f,indent=2,ensure_ascii=False);f.write('\n')


def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest='command',required=True)
    b=sub.add_parser('baseline'); b.add_argument('--inventory',required=True); b.add_argument('--core-dir',required=True); b.add_argument('--gaps',required=True); b.add_argument('--folder',required=True); b.add_argument('--manifest-evidence',required=True); b.add_argument('--object-evidence',required=True); b.add_argument('--last-task'); b.add_argument('--scope-reviewed',action='store_true'); b.add_argument('--writers-paused',action='store_true'); b.add_argument('--output',required=True)
    a=sub.add_parser('advance'); a.add_argument('--baseline',required=True); a.add_argument('--previous',required=True); a.add_argument('--previous-evidence',required=True); a.add_argument('--capture-dir',required=True); a.add_argument('--stage',required=True); a.add_argument('--receipt',required=True); a.add_argument('--candidate',required=True); a.add_argument('--core-dir',required=True); a.add_argument('--gaps',required=True); a.add_argument('--manifest-evidence',required=True); a.add_argument('--last-task'); a.add_argument('--writers-paused',action='store_true'); a.add_argument('--output',required=True)
    c=sub.add_parser('check'); c.add_argument('--record',required=True); c.add_argument('--inventory',required=True); c.add_argument('--folder',required=True)
    args=p.parse_args()
    try:
        if args.command=='check': result=validate_marker(ws.read_json(args.record),args.inventory,args.folder)
        elif args.command=='baseline':
            value=baseline(args.inventory,args.core_dir,ws.read_json(args.gaps),args.folder,ws.read_json(args.manifest_evidence),ws.read_json(args.object_evidence),args.last_task,args.scope_reviewed,args.writers_paused)
            _write_new(args.output,value); result={'record':args.output,'note':'Local record only; upload it last, verify upload and keep previous versions.'}
        else:
            value=advance(args.baseline,args.previous,ws.read_json(args.previous_evidence),args.capture_dir,args.stage,ws.read_json(args.receipt),args.candidate,args.core_dir,ws.read_json(args.gaps),ws.read_json(args.manifest_evidence),args.last_task,args.writers_paused)
            _write_new(args.output,value); result={'record':args.output,'note':'Local record only; upload it last, verify upload and keep previous versions.'}
        print(json.dumps(result,indent=2))
    except (ValueError,OSError,sqlite3.Error,json.JSONDecodeError) as exc:
        print('Error: '+str(exc),file=sys.stderr); return 1
    return 0


if __name__=='__main__':sys.exit(main())
