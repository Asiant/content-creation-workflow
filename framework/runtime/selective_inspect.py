#!/usr/bin/env python3
"""Suggest recorded video inputs from a verified local SQLite snapshot.

This read-only inspection is not workflow validation or complete dependency
analysis. It never grants approval and never contacts Drive.
"""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

import selective_capture as capture
import selective_workspace as ws


def inspect_video(inventory, database, video_id):
    ws.validate_manifest(inventory); ws._id(video_id)
    by_path = {e['path']:e for e in inventory['files']}
    db_entry = by_path.get('workflow.db')
    if not db_entry: ws.fail('Inventory has no workflow.db')
    database = Path(database)
    parent = ws._safe_dir(database.parent)
    if database.name != 'workflow.db': ws.fail('Expected a local SQLite backup named workflow.db')
    db = capture._source(parent, 'workflow.db')
    for suffix in ('-wal','-shm','-journal'):
        sidecar = parent/('workflow.db'+suffix)
        if sidecar.exists() or sidecar.is_symlink(): ws.fail('Local SQLite sidecars present; use a verified standalone backup')
    if capture._hash(db) != (db_entry['size'], db_entry['sha256']): ws.fail('Local database does not match inventory')
    con = sqlite3.connect('file:' + quote(str(db), safe='/') + '?mode=ro&immutable=1', uri=True)
    con.row_factory = sqlite3.Row
    try:
        if [r[0] for r in con.execute('PRAGMA integrity_check')] != ['ok'] or con.execute('PRAGMA foreign_key_check').fetchone():
            ws.fail('SQLite integrity check failed')
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required = {'helper_runs','helper_submissions','video_records','video_submissions','video_steps','video_media','video_meta'}
        if not required.issubset(tables): ws.fail('Unsupported or incomplete video workflow database')
        runs = con.execute('SELECT graph_version,graph_sha256,graph_yaml FROM helper_runs').fetchall()
        if len(runs) != 1: ws.fail('Expected exactly one parent workflow run')
        run = runs[0]
        if run['graph_version'] not in ('0.4.0','0.5.0'): ws.fail('Unsupported parent graph version')
        ws._hash(run['graph_sha256'])
        if not isinstance(run['graph_yaml'], str) or hashlib.sha256(run['graph_yaml'].encode('utf-8')).hexdigest() != run['graph_sha256']:
            ws.fail('Database graph identity mismatch')
        graph = by_path.get('graph/workflow.yaml')
        if not graph or graph['sha256'] != run['graph_sha256']: ws.fail('Inventory parent graph identity mismatch')
        for name in ('graph/approval-provenance.json','video-graph/workflow.yaml','video-graph/graph-approval.json','video-graph/design-approval.json'):
            if name not in by_path: ws.fail('Missing required graph or provenance inventory entry: ' + name)
        video = con.execute('SELECT video_id,display_name,status,workbook_snapshot,workbook_sha256 FROM video_records WHERE video_id=?', (video_id,)).fetchone()
        if not video: ws.fail('Unknown video ID')
        selected = set(); reasons = {}
        def add(path, reason, digest=None, size=None):
            path = ws.relative_path(path)
            entry = by_path.get(path)
            if not entry: ws.fail('Recorded required file missing from inventory: ' + path)
            if digest is not None:
                ws._hash(digest)
                if entry['sha256'] != digest: ws.fail('Recorded required file hash differs from inventory: ' + path)
            if size is not None and entry['size'] != size: ws.fail('Recorded required file size differs from inventory: ' + path)
            selected.add(path); reasons.setdefault(path, set()).add(reason)
        add('workflow.db','database')
        for path in by_path:
            if path.startswith('graph/') or path.startswith('video-graph/'):
                add(path, 'pinned workflow file')
        for path in ('AGENTS.md','idea.md','03-branding/production-defaults.md'):
            if path in by_path: add(path, 'project instructions/defaults')
        for row in con.execute('SELECT snapshot_path,sha256 FROM helper_submissions'):
            add(row['snapshot_path'], 'parent submission snapshot', row['sha256'])
        add(video['workbook_snapshot'], 'video selection workbook snapshot', video['workbook_sha256'])
        for row in con.execute('SELECT snapshot_path,sha256 FROM video_submissions WHERE video_id=?', (video_id,)):
            add(row['snapshot_path'], 'video submission snapshot', row['sha256'])
        active = set()
        for row in con.execute('SELECT latest_submission,approved_submission FROM video_steps WHERE video_id=?', (video_id,)):
            active.update(value for value in row if value is not None)
        media = []; historical = []
        query = '''SELECT m.submission_id,m.relative_path,m.reference_json,s.video_id AS owner
                   FROM video_media m LEFT JOIN video_submissions s ON s.id=m.submission_id
                   WHERE m.video_id=? ORDER BY m.id'''
        for row in con.execute(query, (video_id,)):
            if row['owner'] != video_id: ws.fail('Media reference has invalid submission owner')
            try: ref = json.loads(row['reference_json'])
            except (ValueError, TypeError): ws.fail('Invalid media reference JSON')
            if not isinstance(ref,dict) or set(ref) != {'relative_path','size','sha256','media_type'} or ref['relative_path'] != row['relative_path']:
                ws.fail('Invalid recorded media reference')
            path = ws.relative_path(ref['relative_path']); ws._size(ref['size'], ws.MAX_FILE); ws._hash(ref['sha256'])
            if ref['size'] == 0 or not isinstance(ref['media_type'],str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9.+-]*/[A-Za-z0-9][A-Za-z0-9.+-]*',ref['media_type']): ws.fail('Invalid recorded media type or size')
            entry = by_path.get(path)
            state = 'missing' if not entry else ('matches' if (entry['size'],entry['sha256']) == (ref['size'],ref['sha256']) else 'different')
            detail = {'path':path,'submission_id':row['submission_id'],'inventory_status':state}
            if row['submission_id'] in active:
                add(path,'current or approved video media',ref['sha256'],ref['size']); media.append(detail)
            else: historical.append(detail)
        return {'video': {'id':video['video_id'],'display_name':video['display_name'],'status':video['status']},
                'files': [{'path':path,'reasons':sorted(reasons[path])} for path in sorted(selected)],
                'current_media':media, 'historical_media_not_selected':historical,
                'limitations':['Inventory and database content are supplied; remote existence and authenticity are not verified.',
                               'Hints include recorded parent/video snapshots and current or approved media only; task dependencies, cross-video and unrecorded inputs are not fully discovered.',
                               'Historical media is not downloaded or excused; mismatches may require separate review.',
                               'Graph and workflow approvals, eligibility, video pin and project completeness are not validated.']}
    finally: con.close()


def main():
    p = argparse.ArgumentParser(description=__doc__); p.add_argument('--inventory', required=True); p.add_argument('--database', required=True); p.add_argument('--video', required=True)
    a = p.parse_args()
    try: print(json.dumps(inspect_video(ws.read_json(a.inventory), a.database, a.video), indent=2, ensure_ascii=False))
    except (ValueError, OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print('Error: ' + str(exc), file=sys.stderr); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
