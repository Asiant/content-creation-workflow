#!/usr/bin/env python3
"""Validate agent-supplied Drive transfer evidence; never contacts Drive."""
import argparse
import json
import sys
from pathlib import Path
from checkpoint import SCHEMA, checked_file, digest, fail, json_read, json_write, verify

RECEIPT = SCHEMA + '/receipt'
COMPLETION = SCHEMA + '/completion'


def validate_receipt(checkpoint, receipt, complete=False):
    root = Path(checkpoint)
    manifest = json_read(root / 'manifest.json')
    verify(root)
    if not isinstance(receipt, dict) or set(receipt) != {'schema', 'checkpoint_id', 'destination_folder_id', 'state', 'objects', 'limitations', 'completion_record_id'} or receipt['schema'] != RECEIPT:
        fail('Invalid receipt schema')
    if receipt['checkpoint_id'] != manifest['checkpoint_id']: fail('Receipt checkpoint ID mismatch')
    if not isinstance(receipt['destination_folder_id'], str) or not receipt['destination_folder_id'].strip() or '://' in receipt['destination_folder_id']: fail('Invalid folder ID')
    if receipt['state'] not in ('partial', 'uncertain', 'verified', 'completed'): fail('Invalid transfer state')
    if not isinstance(receipt['limitations'], list) or not all(isinstance(x, str) and '://' not in x for x in receipt['limitations']): fail('Invalid limitations; do not include transfer URLs')
    if not isinstance(receipt['objects'], list): fail('Invalid object results')
    objects = [dict(manifest['inventory']), *manifest['parts'], {'name': 'manifest.json', 'size': (root/'manifest.json').stat().st_size, 'sha256': digest(root/'manifest.json')}]
    expected = {x['name']: x for x in objects}; seen = set(); ids = set()
    for item in receipt['objects']:
        if not isinstance(item, dict) or set(item) != {'name', 'file_id', 'size', 'sha256', 'verification', 'revision'}: fail('Invalid connector result')
        name = item['name']; fid = item['file_id']
        if name not in expected or name in seen or not isinstance(fid, str) or not fid.strip() or '://' in fid or fid in ids: fail('Unexpected or duplicate object/ID')
        seen.add(name); ids.add(fid)
        if item['size'] != expected[name]['size'] or item['sha256'] != expected[name]['sha256']: fail('Remote size or hash mismatch')
        if item['verification'] not in ('remote_sha256', 'download_sha256', 'metadata_only', 'uncertain'): fail('Invalid verification method')
        if item['revision'] is not None and (not isinstance(item['revision'], str) or '://' in item['revision']): fail('Invalid revision')
    if complete:
        if receipt['state'] != 'verified' or receipt['completion_record_id'] is not None: fail('Only verified, not-yet-completed transfers can produce a completion record')
        if seen != set(expected) or any(x['verification'] not in ('remote_sha256', 'download_sha256') for x in receipt['objects']): fail('All objects require content verification before completion')
    if receipt['state'] == 'completed':
        if not isinstance(receipt['completion_record_id'], str) or not receipt['completion_record_id'] or '://' in receipt['completion_record_id'] or receipt['completion_record_id'] in ids: fail('Invalid completion record ID')
        if seen != set(expected) or any(x['verification'] not in ('remote_sha256', 'download_sha256') for x in receipt['objects']): fail('Completed receipt lacks content verification')
    elif receipt['completion_record_id'] is not None: fail('Incomplete receipt must not claim a completion record')
    return {'source': 'agent-supplied connector results; local utility did not contact Drive', 'state': receipt['state']}


def completion(checkpoint, receipt):
    validate_receipt(checkpoint, receipt, complete=True)
    return {'schema': COMPLETION, 'checkpoint_id': receipt['checkpoint_id'],
            'destination_folder_id': receipt['destination_folder_id'],
            'objects': receipt['objects'], 'limitations': receipt['limitations'],
            'evidence_source': 'agent-supplied connector results; local utility did not contact Drive'}


def completion_candidate(data):
    """Validate a downloaded record's shape only, not remote existence or bytes."""
    import uuid
    if not isinstance(data, dict) or set(data) != {'schema', 'checkpoint_id', 'destination_folder_id', 'objects', 'limitations', 'evidence_source'} or data['schema'] != COMPLETION:
        fail('Invalid completion record')
    try:
        if str(uuid.UUID(data['checkpoint_id'])) != data['checkpoint_id']: fail('Invalid checkpoint ID')
    except (ValueError, TypeError, AttributeError): fail('Invalid checkpoint ID')
    if not isinstance(data['destination_folder_id'], str) or not data['destination_folder_id'] or '://' in data['destination_folder_id']: fail('Invalid destination')
    if not isinstance(data['limitations'], list) or not all(isinstance(x, str) and '://' not in x for x in data['limitations']): fail('Invalid limitations')
    if data['evidence_source'] != 'agent-supplied connector results; local utility did not contact Drive': fail('Invalid evidence source')
    objs = data['objects']
    if not isinstance(objs, list) or len(objs) < 3: fail('Incomplete object list')
    names, ids = set(), set()
    for obj in objs:
        if not isinstance(obj, dict) or set(obj) != {'name', 'file_id', 'size', 'sha256', 'verification', 'revision'}: fail('Invalid object')
        name, fid = obj['name'], obj['file_id']
        if not isinstance(name, str) or '/' in name or name in names or not isinstance(fid, str) or not fid or '://' in fid or fid in ids: fail('Invalid object identity')
        names.add(name); ids.add(fid)
        if type(obj['size']) is not int or obj['size'] < 0 or not isinstance(obj['sha256'], str) or not __import__('re').fullmatch(r'[0-9a-f]{64}', obj['sha256']) or obj['verification'] not in ('remote_sha256', 'download_sha256'): fail('Object not content verified')
        if obj['revision'] is not None and (not isinstance(obj['revision'], str) or '://' in obj['revision']): fail('Invalid revision')
    parts = {x for x in names if __import__('re').fullmatch(r'archive\.part[0-9]{5}', x)}
    if not parts or names != parts | {'manifest.json', 'inventory.json'} or parts != {'archive.part%05d' % i for i in range(len(parts))}: fail('Incomplete object names')
    return data['checkpoint_id']


def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('command', choices=['validate', 'completion', 'candidate', 'completion-check']); p.add_argument('--checkpoint-dir'); p.add_argument('--receipt', required=True); p.add_argument('--output')
    a = p.parse_args()
    try:
        r = json_read(Path(a.receipt))
        if a.command == 'candidate':
            result = {'checkpoint_id': completion_candidate(r), 'note': 'Candidate only; remote objects and bytes not checked.'}
        elif a.command == 'completion-check':
            if not a.checkpoint_dir: fail('checkpoint directory required')
            completion_candidate(r)
            receipt = {'schema': RECEIPT, 'checkpoint_id': r['checkpoint_id'], 'destination_folder_id': r['destination_folder_id'], 'state': 'verified', 'objects': r['objects'], 'limitations': r['limitations'], 'completion_record_id': None}
            validate_receipt(a.checkpoint_dir, receipt, complete=True)
            result = {'checkpoint_id': r['checkpoint_id'], 'note': 'Downloaded bytes match completion hashes; remote existence and record authenticity not independently established.'}
        elif a.command == 'completion':
            if not a.checkpoint_dir: fail('checkpoint directory required')
            if not a.output: fail('completion requires --output')
            out = Path(a.output)
            if out.exists(): fail('Refusing to overwrite completion record')
            result = completion(a.checkpoint_dir, r); json_write(out, result)
        else:
            if not a.checkpoint_dir: fail('checkpoint directory required')
            result = validate_receipt(a.checkpoint_dir, r)
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('Receipt failed: ' + str(exc), file=sys.stderr); return 1
    return 0

if __name__ == '__main__': sys.exit(main())
