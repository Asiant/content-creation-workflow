#!/usr/bin/env python3
"""Experimental offline selective transfer planning and evidence validation.

No connector is contacted. A candidate inventory is NOT a completed save or
proof that a supplied baseline is complete, authentic, or still accessible.
"""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import stat
import sys
import uuid
from pathlib import Path
from urllib.parse import quote

import selective_capture as capture
import selective_workspace as ws

PLAN = 'arena-selective-workspace-v1/transfer-plan'
RECEIPT = 'arena-selective-workspace-v1/transfer-receipt'
MAX_PART = 100 * 1024**2
DEFAULT_PART = 90 * 1024**2
PART_NAME = re.compile(r'^part-[0-9]{8}$')


def fingerprint(value):
    payload = json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
    return hashlib.sha256(payload).hexdigest()


def _captured(stage, baseline):
    """Recheck capture metadata and actual file bytes, never trust change labels."""
    stage = ws._safe_dir(stage)
    record = ws.read_json(stage/'capture.json')
    keys = {'schema', 'project_id', 'baseline_generation', 'framework_commit', 'files', 'limitations'}
    if not isinstance(record, dict) or set(record) != keys or record['schema'] != capture.SCHEMA:
        ws.fail('Invalid capture record')
    if (record['project_id'], record['baseline_generation'], record['framework_commit']) != (baseline['project_id'], baseline['generation'], baseline['framework_commit']):
        ws.fail('Capture does not match baseline')
    if not isinstance(record['limitations'], list) or not all(isinstance(x, str) and '://' not in x for x in record['limitations']): ws.fail('Invalid limitations')
    if not isinstance(record['files'], list) or not record['files'] or len(record['files']) > ws.MAX_ENTRIES: ws.fail('Invalid capture entries')
    base_files = {x['path']: x for x in baseline['files']}; seen = set(); result = []
    source_root = ws._safe_dir(stage/'files')
    for item in record['files']:
        if not isinstance(item, dict) or set(item) != {'path', 'size', 'sha256', 'change'}: ws.fail('Invalid capture entry')
        path = ws.relative_path(item['path']); ws._size(item['size'], ws.MAX_FILE); ws._hash(item['sha256'])
        if path in seen: ws.fail('Duplicate capture path')
        seen.add(path)
        old = base_files.get(path)
        expected = 'new' if old is None else ('unchanged' if (old['size'], old['sha256']) == (item['size'], item['sha256']) else 'changed')
        if item['change'] != expected: ws.fail('Capture change classification does not match baseline')
        if expected == 'changed' and (path.startswith('snapshots/') or path.startswith('graph/') or path.startswith('video-graph/')):
            ws.fail('Existing snapshot or pinned graph changed')
        file = capture._source(source_root, path)
        if capture._hash(file) != (item['size'], item['sha256']): ws.fail('Captured file changed: ' + path)
        result.append((item, file))
    if 'workflow.db' not in seen: ws.fail('Capture must include a fresh workflow.db backup')
    database = capture._source(source_root, 'workflow.db')
    for suffix in ('-wal', '-shm', '-journal'):
        if (source_root/('workflow.db'+suffix)).exists() or (source_root/('workflow.db'+suffix)).is_symlink():
            ws.fail('Captured SQLite sidecar is not permitted')
    con = sqlite3.connect('file:' + quote(str(database), safe='/') + '?mode=ro&immutable=1', uri=True)
    try:
        if con.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or con.execute('PRAGMA foreign_key_check').fetchone():
            ws.fail('Captured SQLite integrity check failed')
    finally: con.close()
    return sorted(result, key=lambda item: item[0]['path'])


def prepare(baseline, capture_dir, staging_dir, part_size=DEFAULT_PART):
    ws.validate_manifest(baseline)
    ws._size(part_size, MAX_PART)
    if part_size < 1: ws.fail('Part size must be positive')
    capture_root = ws._safe_dir(capture_dir); staging_root = ws._safe_dir(staging_dir)
    if staging_root == capture_root or staging_root.is_relative_to(capture_root) or capture_root.is_relative_to(staging_root):
        ws.fail('Transfer staging and capture must be separate')
    files = _captured(capture_root, baseline)
    changed = [(item, path) for item, path in files if item['change'] != 'unchanged']
    counts = [max(1, (item['size'] + part_size - 1)//part_size) for item, _ in changed]
    if any(count > ws.MAX_PARTS for count in counts) or sum(counts) > ws.MAX_ENTRIES: ws.fail('Too many transfer objects')
    pid = uuid.uuid4().hex
    stage = staging_root/('selective-transfer-' + pid); stage.mkdir(mode=0o700)
    try:
        entries = []; index = 0
        for item, source in changed:
            whole = hashlib.sha256(); whole_size = 0; parts = []
            if not hasattr(os, 'O_NOFOLLOW'): ws.fail('Safe no-follow open unavailable')
            fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
            with os.fdopen(fd, 'rb') as inp:
                before = os.fstat(inp.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size != item['size']: ws.fail('Invalid captured file')
                remaining = item['size']
                while remaining or not parts:
                    name = 'part-%08d' % index; index += 1
                    want = min(part_size, remaining); count_part = 0; ph = hashlib.sha256()
                    with (stage/name).open('xb') as out:
                        while count_part < want:
                            data = inp.read(min(ws.BLOCK, want-count_part))
                            if not data: ws.fail('Captured file truncated while splitting')
                            out.write(data); ph.update(data); whole.update(data)
                            count_part += len(data); whole_size += len(data)
                    parts.append({'name': name, 'size': count_part, 'sha256': ph.hexdigest()})
                    remaining -= count_part
                if inp.read(1): ws.fail('Captured file grew while splitting')
                after = os.fstat(inp.fileno())
                if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) != (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns): ws.fail('Captured file changed while splitting')
            if whole_size != item['size'] or whole.hexdigest() != item['sha256']: ws.fail('Captured file hash changed')
            entries.append({'path': item['path'], 'size': item['size'], 'sha256': item['sha256'], 'parts': parts})
        plan = {'schema': PLAN, 'plan_id': pid, 'project_id': baseline['project_id'],
                'baseline_generation': baseline['generation'], 'baseline_sha256': fingerprint(baseline),
                'framework_commit': baseline['framework_commit'], 'files': entries}
        with (stage/'plan.json').open('x', encoding='utf-8') as f: json.dump(plan, f, indent=2); f.write('\n')
        return {'stage': str(stage), 'plan': plan, 'note': 'Local upload plan only; baseline completeness and remote status not verified.'}
    except (OSError, ValueError) as exc:
        raise ValueError('Transfer preparation failed; retained stage ' + str(stage) + ': ' + str(exc)) from exc


def _validate_plan(plan, baseline):
    ws.validate_manifest(baseline)
    if not isinstance(plan, dict) or set(plan) != {'schema','plan_id','project_id','baseline_generation','baseline_sha256','framework_commit','files'} or plan['schema'] != PLAN: ws.fail('Invalid transfer plan')
    ws._id(plan['plan_id']); ws._hash(plan['baseline_sha256'])
    if (plan['project_id'], plan['baseline_generation'], plan['framework_commit'], plan['baseline_sha256']) != (baseline['project_id'], baseline['generation'], baseline['framework_commit'], fingerprint(baseline)):
        ws.fail('Transfer plan baseline mismatch')
    if plan['plan_id'] == baseline['generation']: ws.fail('New generation must differ from baseline')
    if not isinstance(plan['files'], list) or len(plan['files']) > ws.MAX_ENTRIES: ws.fail('Invalid plan files')
    paths = set(); names = set(); parts = {}; total = 0
    old = {e['path']: e for e in baseline['files']}
    for item in plan['files']:
        if not isinstance(item, dict) or set(item) != {'path','size','sha256','parts'}: ws.fail('Invalid plan file')
        path = ws.relative_path(item['path']); ws._size(item['size'], ws.MAX_FILE); ws._hash(item['sha256'])
        if path in paths: ws.fail('Duplicate plan path')
        paths.add(path); total += item['size']
        if total > ws.MAX_TOTAL: ws.fail('Plan exceeds size limit')
        if path in old and (path.startswith('snapshots/') or path.startswith('graph/') or path.startswith('video-graph/')): ws.fail('Changed snapshot or pinned graph not allowed')
        if not isinstance(item['parts'], list) or not item['parts'] or len(item['parts']) > ws.MAX_PARTS: ws.fail('Invalid plan parts')
        size = 0
        for part in item['parts']:
            if not isinstance(part, dict) or set(part) != {'name','size','sha256'} or not isinstance(part['name'], str) or not PART_NAME.fullmatch(part['name']) or part['name'] in names: ws.fail('Invalid or duplicate part name')
            names.add(part['name']); ws._size(part['size'], MAX_PART); ws._hash(part['sha256']); size += part['size']; parts[part['name']] = part
            if len(parts) > ws.MAX_ENTRIES: ws.fail('Too many parts')
        if size != item['size'] or (len(item['parts']) > 1 and any(x['size'] == 0 for x in item['parts'])): ws.fail('Invalid plan part sizes')
    return parts


def validate_receipt(plan, baseline, receipt, require_verified=False):
    expected = _validate_plan(plan, baseline)
    if not isinstance(receipt, dict) or set(receipt) != {'schema','plan_id','destination_folder_id','state','objects'} or receipt['schema'] != RECEIPT: ws.fail('Invalid transfer receipt')
    if receipt['plan_id'] != plan['plan_id']: ws.fail('Receipt plan mismatch')
    ws._id(receipt['destination_folder_id'])
    if receipt['state'] not in ('partial','uncertain','verified'): ws.fail('Invalid transfer state')
    if not isinstance(receipt['objects'], list): ws.fail('Invalid receipt objects')
    seen = set(); ids = set(); oldids = {obj['file_id'] for entry in baseline['files'] for obj in entry['objects']}
    for obj in receipt['objects']:
        if not isinstance(obj, dict) or set(obj) != {'name','file_id','parent_id','size','sha256','verification','revision'}: ws.fail('Invalid evidence object')
        name = obj['name']; fid = obj['file_id']
        if not isinstance(name, str) or name not in expected or name in seen: ws.fail('Unexpected or duplicate part')
        ws._id(fid); ws._id(obj['parent_id'])
        if fid in ids or fid in oldids: ws.fail('New upload ID must not reuse a baseline or receipt object ID')
        if obj['parent_id'] != receipt['destination_folder_id']: ws.fail('Upload parent mismatch')
        ws._size(obj['size'], MAX_PART); ws._hash(obj['sha256'])
        if (obj['size'],obj['sha256']) != (expected[name]['size'],expected[name]['sha256']): ws.fail('Upload size or hash mismatch')
        if obj['verification'] not in ('remote_sha256','download_sha256','metadata_only','uncertain'): ws.fail('Invalid verification')
        if obj['revision'] is not None and (not isinstance(obj['revision'],str) or len(obj['revision']) > 256 or '://' in obj['revision']): ws.fail('Invalid revision')
        seen.add(name); ids.add(fid)
    if require_verified or receipt['state'] == 'verified':
        if receipt['state'] != 'verified' or seen != set(expected) or any(obj['verification'] not in ('remote_sha256','download_sha256') for obj in receipt['objects']):
            ws.fail('All parts need verified content evidence')
    return expected


def candidate(baseline, capture_dir, stage, receipt):
    """Build a candidate inventory; it is not a published completion record."""
    stage = ws._safe_dir(stage); plan = ws.read_json(stage/'plan.json')
    validate_receipt(plan, baseline, receipt, require_verified=True)
    captured = _captured(capture_dir, baseline)
    expected = {item['path']: (item['size'], item['sha256']) for item, _ in captured if item['change'] != 'unchanged'}
    planned = {item['path']: (item['size'], item['sha256']) for item in plan['files']}
    if planned != expected: ws.fail('Transfer plan does not match the captured changes')
    evidence = {x['name']: x for x in receipt['objects']}; replacements = {}
    for item in plan['files']:
        whole = hashlib.sha256(); size = 0; objects = []
        for part in item['parts']:
            source = capture._source(stage, part['name']); datahash = hashlib.sha256(); count = 0
            if not hasattr(os, 'O_NOFOLLOW'): ws.fail('Safe no-follow open unavailable')
            fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
            with os.fdopen(fd, 'rb') as stream:
                before = os.fstat(stream.fileno())
                if not stat.S_ISREG(before.st_mode) or before.st_size != part['size']: ws.fail('Staged part type or size mismatch')
                for data in iter(lambda: stream.read(ws.BLOCK), b''):
                    count += len(data)
                    if count > part['size']: ws.fail('Staged part exceeds expected size')
                    datahash.update(data); whole.update(data)
                after = os.fstat(stream.fileno())
                if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns) != (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns): ws.fail('Staged part changed')
            if count != part['size'] or datahash.hexdigest() != part['sha256']: ws.fail('Staged part hash mismatch')
            size += count; obj = evidence[part['name']]
            objects.append({'file_id': obj['file_id'], 'size': obj['size'], 'sha256': obj['sha256']})
        if size != item['size'] or whole.hexdigest() != item['sha256']: ws.fail('Reconstructed staged file mismatch')
        replacements[item['path']] = {'path': item['path'], 'size': size, 'sha256': item['sha256'], 'objects': objects}
    files = {x['path']: x for x in baseline['files']}; files.update(replacements)
    result = {'schema': ws.SCHEMA, 'project_id': baseline['project_id'], 'generation': plan['plan_id'],
              'framework_commit': baseline['framework_commit'], 'files': sorted(files.values(), key=lambda x:x['path'])}
    ws.validate_manifest(result)
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__); sub = p.add_subparsers(dest='command', required=True)
    s = sub.add_parser('prepare'); s.add_argument('--baseline', required=True); s.add_argument('--capture-dir', required=True); s.add_argument('--staging-dir', required=True); s.add_argument('--part-size', type=int, default=DEFAULT_PART)
    v = sub.add_parser('validate-receipt'); v.add_argument('--baseline', required=True); v.add_argument('--stage', required=True); v.add_argument('--receipt', required=True)
    c = sub.add_parser('candidate'); c.add_argument('--baseline', required=True); c.add_argument('--capture-dir', required=True); c.add_argument('--stage', required=True); c.add_argument('--receipt', required=True); c.add_argument('--output', required=True)
    a = p.parse_args()
    try:
        baseline = ws.read_json(a.baseline)
        if a.command == 'prepare': result = prepare(baseline, a.capture_dir, a.staging_dir, a.part_size)
        elif a.command == 'validate-receipt':
            plan = ws.read_json(Path(a.stage)/'plan.json'); receipt = ws.read_json(a.receipt)
            validate_receipt(plan, baseline, receipt)
            result = {'state': receipt['state'], 'note': 'Supplied evidence only; remote objects not contacted.'}
        else:
            inventory = candidate(baseline, a.capture_dir, a.stage, ws.read_json(a.receipt))
            out = Path(a.output)
            with out.open('x', encoding='utf-8') as f: json.dump(inventory, f, indent=2); f.write('\n')
            result = {'candidate': str(out), 'note': 'Candidate only; no completion record, no baseline or remote verification.'}
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print('Error: ' + str(exc), file=sys.stderr); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
