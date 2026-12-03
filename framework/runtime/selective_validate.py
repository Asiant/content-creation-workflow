#!/usr/bin/env python3
"""Validate project core files and recorded references against an inventory.

The inventory and its connector evidence are supplied by the operator. No
remote access, workflow action, approval or project mutation is performed.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

import selective_capture as capture
import selective_workspace as ws
import workflow_helper as parent
import video_workflow_candidate as video


def validate_core(inventory, core_dir, gaps):
    ws.validate_manifest(inventory)
    root = ws._safe_dir(core_dir); entries = {x['path']: x for x in inventory['files']}
    if not isinstance(gaps, list): ws.fail('Historical gaps must be an explicit list')
    # Classification across all workflow dependency/action variants has not
    # been audited. Never accept an assertion that missing media is historical.
    if gaps: ws.fail('Historical media gaps are not yet supported; all recorded media are required')
    def match(path, sha, size=None):
        path = ws.relative_path(path); ws._hash(sha)
        item = entries.get(path)
        if not item or item['sha256'] != sha or (size is not None and item['size'] != size):
            ws.fail('Recorded file is missing or changed in inventory: ' + path)
    # Pinned files are small and must be downloaded and checked locally.
    mandatory = ['workflow.db'] + [p for p in entries if p.startswith('graph/') or p.startswith('video-graph/')]
    if 'graph/workflow.yaml' not in entries or 'graph/approval-provenance.json' not in entries: ws.fail('Missing parent pinned graph or provenance')
    for path in mandatory:
        item = entries.get(path)
        if not item: ws.fail('Missing core file: ' + path)
        source = capture._source(root,path)
        if capture._hash(source) != (item['size'],item['sha256']): ws.fail('Core file does not match inventory: ' + path)
    for suffix in ('-wal','-shm','-journal'):
        side = root/('workflow.db'+suffix)
        if side.exists() or side.is_symlink(): ws.fail('SQLite sidecars present in core copy')
    con = sqlite3.connect('file:' + quote(str(root/'workflow.db'), safe='/') + '?mode=ro&immutable=1', uri=True)
    con.row_factory = sqlite3.Row
    old_roots = (parent.IDEA_ROOT,parent.SNAP_ROOT,parent.OUTPUT_ROOT)
    try:
        con.execute('PRAGMA query_only=ON')
        if [x[0] for x in con.execute('PRAGMA integrity_check')] != ['ok'] or con.execute('PRAGMA foreign_key_check').fetchone(): ws.fail('SQLite integrity or foreign keys failed')
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'helper_runs','helper_submissions','events'}.issubset(tables): ws.fail('Unsupported parent schema')
        runs = con.execute('SELECT run_id FROM helper_runs').fetchall()
        if len(runs) != 1: ws.fail('Expected one parent workflow run')
        parent.IDEA_ROOT = parent.SNAP_ROOT = parent.OUTPUT_ROOT = root
        run, graph = parent.get_run(con, runs[0]['run_id'])
        for row in con.execute('SELECT snapshot_path,sha256 FROM helper_submissions'): match(row['snapshot_path'],row['sha256'])
        video_enabled = 'video_meta' in tables
        if not video_enabled:
            if gaps: ws.fail('Historical video gaps supplied for parent-only project')
            return {'run_id':runs[0]['run_id'],'graph_version':run['graph_version'],'graph_sha256':run['graph_sha256'],'video':False,'historical_gaps':[]}
        required = {'video_records','video_submissions','video_steps','video_media','video_cycles'}
        if not required.issubset(tables): ws.fail('Incomplete or unsupported video schema')
        video.check_pin(root,con)
        submissions = {r['id']:r for r in con.execute('SELECT id,video_id,snapshot_path,sha256,input_submissions FROM video_submissions')}
        for row in submissions.values(): match(row['snapshot_path'],row['sha256'])
        for row in con.execute('SELECT workbook_snapshot,workbook_sha256 FROM video_records'): match(row['workbook_snapshot'],row['workbook_sha256'])
        for row in con.execute('SELECT video_id,submission_id,relative_path,reference_json FROM video_media'):
            sid = row['submission_id']; sub = submissions.get(sid)
            if not sub or sub['video_id'] != row['video_id']: ws.fail('Invalid media submission identity')
            try: ref = json.loads(row['reference_json'])
            except (ValueError,TypeError): ws.fail('Invalid recorded media reference')
            if not isinstance(ref,dict) or set(ref) != {'relative_path','size','sha256','media_type'} or ref['relative_path'] != row['relative_path']:
                ws.fail('Invalid recorded media reference')
            path = ws.relative_path(ref['relative_path']); ws._size(ref['size'], ws.MAX_FILE); ws._hash(ref['sha256'])
            if ref['size'] < 1 or not isinstance(ref['media_type'],str): ws.fail('Invalid media reference size or type')
            entry = entries.get(path)
            if entry and (entry['size'],entry['sha256']) == (ref['size'],ref['sha256']): continue
            ws.fail('Recorded media missing or changed; historical gaps are not yet supported: ' + path)
        return {'run_id':runs[0]['run_id'],'graph_version':run['graph_version'],'graph_sha256':run['graph_sha256'],'video':True,
                'historical_gaps':[]}

    finally:
        con.close()
        parent.IDEA_ROOT,parent.SNAP_ROOT,parent.OUTPUT_ROOT = old_roots


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--inventory',required=True); p.add_argument('--core-dir',required=True); p.add_argument('--gaps',required=True)
    a=p.parse_args()
    try:
        print(json.dumps({'identity':validate_core(ws.read_json(a.inventory),a.core_dir,ws.read_json(a.gaps)),
                          'note':'Local core bytes and supplied inventory checked; connector evidence, external files and authorization authenticity not independently established.'},indent=2))
    except (ValueError,OSError,sqlite3.Error,json.JSONDecodeError) as exc:
        print('Error: '+str(exc),file=sys.stderr); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
