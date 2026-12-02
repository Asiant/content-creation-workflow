#!/usr/bin/env python3
"""Offline planning/evidence checks for a separate browsable current view.

Does not contact Drive or modify a projection. User-provided listings and
connector results are not independently authenticated.
"""
import argparse
import json
import sys
import uuid
from pathlib import Path, PurePosixPath

import selective_capture as capture
import selective_seal as seal
import selective_workspace as ws

PLAN='arena-selective-workspace-v1/projection-plan'
RECEIPT='arena-selective-workspace-v1/projection-receipt'


def _current(obj):
    if not isinstance(obj,dict) or set(obj)!={'file_id','parent_id','name','size','sha256','verification'}: ws.fail('Invalid current-view evidence')
    ws._id(obj['file_id']);ws._id(obj['parent_id']);ws._size(obj['size'],ws.MAX_FILE);ws._hash(obj['sha256'])
    if not isinstance(obj['name'],str) or not obj['name'] or '/' in obj['name'] or any(ord(c)<32 for c in obj['name']): ws.fail('Invalid current-view name')
    if obj['verification'] not in ('remote_sha256','download_sha256'): ws.fail('Current-view bytes not verified')
    return obj


def make_plan(record, inventory_file, path, source, current_folder, history_folder, observed, prior, listing_complete, limit):
    seal.validate_marker(record,inventory_file)
    ws._id(current_folder);ws._id(history_folder)
    if current_folder==history_folder: ws.fail('Current and history folders must differ')
    if listing_complete is not True: ws.fail('A complete current-name listing is required')
    ws._size(limit,transfer_limit());
    if limit<1: ws.fail('Invalid transfer limit')
    inventory=ws.read_json(inventory_file);path=ws.relative_path(path)
    entry=next((e for e in inventory['files'] if e['path']==path),None)
    if not entry: ws.fail('Path not found in completed inventory')
    if entry['size']>limit: ws.fail('File exceeds connector limit; request a manual playable copy or use managed chunks')
    root=ws._safe_dir(Path(source).parent);source_path=capture._source(root,Path(source).name)
    if capture._hash(source_path)!=(entry['size'],entry['sha256']): ws.fail('Projection source does not match inventory')
    name=PurePosixPath(path).name
    if not isinstance(observed,list) or len(observed)>1: ws.fail('Ambiguous current-name listing')
    if not observed:
        if prior is not None: ws.fail('Prior managed current file is missing; manual review required')
        old=None
    else:
        old=_current(observed[0])
        if prior is None: ws.fail('Existing file is not a recognized managed projection')
        validate_receipt(prior)
        if prior['project_id']!=inventory['project_id'] or prior['path']!=path or prior['current']!=old:
            ws.fail('Current view changed outside the framework; review rather than overwrite')
        if old['name']!=name or old['parent_id']!=current_folder: ws.fail('Current projection name or parent mismatch')
    pid=uuid.uuid4().hex
    return {'schema':PLAN,'plan_id':pid,'project_id':inventory['project_id'],'generation':inventory['generation'],
            'path':path,'name':name,'size':entry['size'],'sha256':entry['sha256'],
            'current_folder_id':current_folder,'history_folder_id':history_folder,
            'stage_name':'.arena-stage-'+pid,'archive_name':'.arena-previous-'+pid,'old':old}


def transfer_limit():
    # Callers must select the *discovered* limit, which may be smaller.
    return 100*1024**2


def _plan(plan):
    fields={'schema','plan_id','project_id','generation','path','name','size','sha256','current_folder_id','history_folder_id','stage_name','archive_name','old'}
    if not isinstance(plan,dict) or set(plan)!=fields or plan['schema']!=PLAN: ws.fail('Invalid projection plan')
    for name in ('plan_id','project_id','generation','current_folder_id','history_folder_id'): ws._id(plan[name])
    path=ws.relative_path(plan['path']);ws._size(plan['size'],transfer_limit());ws._hash(plan['sha256'])
    if plan['name']!=PurePosixPath(path).name or plan['stage_name']!='.arena-stage-'+plan['plan_id'] or plan['archive_name']!='.arena-previous-'+plan['plan_id'] or plan['current_folder_id']==plan['history_folder_id']: ws.fail('Invalid projection names or folders')
    if plan['old'] is not None:
        _current(plan['old'])
        if plan['old']['name']!=plan['name'] or plan['old']['parent_id']!=plan['current_folder_id']: ws.fail('Invalid previous projection')
    return plan


def validate_receipt(receipt):
    fields={'schema','project_id','generation','path','current'}
    if not isinstance(receipt,dict) or set(receipt)!=fields or receipt['schema']!=RECEIPT: ws.fail('Invalid projection receipt')
    ws._id(receipt['project_id']);ws._id(receipt['generation']);ws.relative_path(receipt['path']);_current(receipt['current'])
    if receipt['current']['name']!=PurePosixPath(receipt['path']).name: ws.fail('Projection name mismatch')
    return receipt


def complete(plan, staged, archived, current, final_listing, listing_complete):
    """Check supplied evidence for an already-performed view update; no operations run."""
    _plan(plan);staged=_current(staged);current=_current(current)
    if listing_complete is not True or not isinstance(final_listing,list) or len(final_listing)!=1 or final_listing[0]!=current:
        ws.fail('A complete final listing must show exactly the verified current object')
    if (staged['name'],staged['parent_id'],staged['size'],staged['sha256']) != (plan['stage_name'],plan['current_folder_id'],plan['size'],plan['sha256']): ws.fail('Staged projection evidence mismatch')
    if (current['file_id'],current['name'],current['parent_id'],current['size'],current['sha256']) != (staged['file_id'],plan['name'],plan['current_folder_id'],plan['size'],plan['sha256']): ws.fail('Final projection evidence mismatch')
    if plan['old'] is None:
        if archived is not None: ws.fail('Unexpected archived object')
    else:
        if archived is None: ws.fail('Archived projection evidence is required')
        archived=_current(archived);old=plan['old']
        if (archived['file_id'],archived['parent_id'],archived['name'],archived['size'],archived['sha256']) != (old['file_id'],plan['history_folder_id'],plan['archive_name'],old['size'],old['sha256']): ws.fail('Archived projection evidence mismatch')
        if archived['file_id']==current['file_id']: ws.fail('Archived and current IDs must differ')
    return validate_receipt({'schema':RECEIPT,'project_id':plan['project_id'],'generation':plan['generation'],'path':plan['path'],'current':current})


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    s=sub.add_parser('plan');s.add_argument('--record',required=True);s.add_argument('--inventory',required=True);s.add_argument('--path',required=True);s.add_argument('--source',required=True);s.add_argument('--current-folder',required=True);s.add_argument('--history-folder',required=True);s.add_argument('--observed',required=True);s.add_argument('--prior',required=True);s.add_argument('--listing-complete',action='store_true');s.add_argument('--limit',type=int,required=True);s.add_argument('--output',required=True)
    c=sub.add_parser('complete');c.add_argument('--plan',required=True);c.add_argument('--staged',required=True);c.add_argument('--archived',required=True);c.add_argument('--current',required=True);c.add_argument('--final-listing',required=True);c.add_argument('--listing-complete',action='store_true');c.add_argument('--output',required=True)
    a=p.parse_args()
    try:
        if a.command=='plan': result=make_plan(ws.read_json(a.record),a.inventory,a.path,a.source,a.current_folder,a.history_folder,ws.read_json(a.observed),ws.read_json(a.prior),a.listing_complete,a.limit)
        else: result=complete(ws.read_json(a.plan),ws.read_json(a.staged),ws.read_json(a.archived),ws.read_json(a.current),ws.read_json(a.final_listing),a.listing_complete)
        with Path(a.output).open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,ensure_ascii=False);f.write('\n')
        print(json.dumps({'output':a.output,'note':'Supplied evidence only; no Drive operation was performed.'},indent=2))
    except (ValueError,OSError,json.JSONDecodeError) as exc:
        print('Error: '+str(exc),file=sys.stderr);return 1
    return 0


if __name__=='__main__':sys.exit(main())
