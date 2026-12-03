#!/usr/bin/env python3
"""Inspect recorded parent-step prerequisites without changing workflow state.

This is not authorization to perform the step, proof of a complete inventory,
or discovery of user-provided or external inputs. Video workflows and special
ideation operations are intentionally unsupported by this preflight.
"""
import argparse
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

import selective_capture as capture
import selective_workspace as ws
import workflow_helper as parent


def inspect(inventory, idea_dir, step):
    ws.validate_manifest(inventory)
    if not isinstance(step, str) or not step or len(step) > 256 or any(ord(c) < 32 for c in step):
        ws.fail('Invalid step name')
    root = ws._safe_dir(idea_dir)
    entries = {e['path']: e for e in inventory['files']}
    for path in ('workflow.db', 'graph/workflow.yaml', 'graph/approval-provenance.json'):
        if path not in entries:
            ws.fail('Missing recorded core file: ' + path)
    for path in [p for p in entries if p == 'workflow.db' or p.startswith('graph/')]:
        if capture._hash(capture._source(root, path)) != (entries[path]['size'], entries[path]['sha256']):
            ws.fail('Core file changed: ' + path)
    for suffix in ('-wal', '-shm', '-journal'):
        sidecar = root/('workflow.db'+suffix)
        if sidecar.exists() or sidecar.is_symlink():
            ws.fail('Database sidecars present; inspect a standalone backup')
    con = sqlite3.connect('file:' + quote(str(root/'workflow.db'), safe='/') + '?mode=ro&immutable=1', uri=True)
    con.row_factory = sqlite3.Row
    old_roots = (parent.IDEA_ROOT, parent.SNAP_ROOT, parent.OUTPUT_ROOT)
    try:
        con.execute('PRAGMA query_only=ON')
        if [r[0] for r in con.execute('PRAGMA integrity_check')] != ['ok']:
            ws.fail('Database integrity check failed')
        if con.execute('PRAGMA foreign_key_check').fetchone():
            ws.fail('Database foreign key check failed')
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {'helper_runs', 'helper_steps', 'helper_submissions', 'events'}.issubset(tables):
            ws.fail('Unsupported parent workflow schema')
        if 'video_meta' in tables:
            ws.fail('Video-enabled project preflight is not supported here')
        runs = con.execute('SELECT run_id FROM helper_runs').fetchall()
        if len(runs) != 1:
            ws.fail('Expected one parent workflow run')
        parent.IDEA_ROOT = parent.SNAP_ROOT = parent.OUTPUT_ROOT = root
        run, graph = parent.get_run(con, runs[0]['run_id'])
        guidance = parent.verify_guidance(graph, root/'graph'/'workflow.yaml')
        guidance_path = guidance.relative_to(root).as_posix()
        item = entries.get(guidance_path)
        if item is None or capture._hash(capture._source(root, guidance_path)) != (item['size'], item['sha256']):
            ws.fail('Missing or changed recorded guidance')
        if step not in graph['steps']:
            ws.fail('Unknown parent workflow step')
        definition = graph['steps'][step]
        if definition.get('type') != 'runnable' or step == 'content_ideation':
            ws.fail('Unsupported step type or specialized ideation operation')
        states = parent.states(con, runs[0]['run_id'])
        if set(states) != set(graph['steps']):
            ws.fail('Workflow step state does not match pinned graph')
        prereqs = definition.get('prerequisites', [])
        if not isinstance(prereqs, list) or len(prereqs) != len(set(prereqs)):
            ws.fail('Invalid workflow prerequisites')
        results = []
        for name in prereqs:
            if name not in states:
                ws.fail('Unknown prerequisite in graph')
            state = states[name]
            detail = {'step': name, 'state': state['state'], 'submission_id': state['approved_submission'],
                      'path': None, 'inventory_status': 'not_checked', 'local_status': 'not_checked'}
            sid = state['approved_submission']
            if state['state'] == 'approved':
                if type(sid) is not int or sid < 1:
                    ws.fail('Approved prerequisite lacks a valid submission ID')
                row = con.execute('SELECT run_id,step,snapshot_path,sha256 FROM helper_submissions WHERE id=?', (sid,)).fetchone()
                if row is None or row['run_id'] != runs[0]['run_id'] or row['step'] != name:
                    ws.fail('Approved prerequisite submission identity mismatch')
                path = ws.relative_path(row['snapshot_path']); ws._hash(row['sha256'])
                detail['path'] = path
                item = entries.get(path)
                if item is None:
                    detail['inventory_status'] = 'missing'
                elif item['sha256'] != row['sha256']:
                    detail['inventory_status'] = 'different'
                else:
                    detail['inventory_status'] = 'matches'
                    try:
                        actual = capture._hash(capture._source(root, path))
                    except (ValueError, OSError):
                        detail['local_status'] = 'missing_or_unsafe'
                    else:
                        detail['local_status'] = 'verified' if actual == (item['size'], item['sha256']) else 'different'
            results.append(detail)
        blocked = [r['step'] for r in results if r['state'] != 'approved' or r['inventory_status'] != 'matches' or r['local_status'] != 'verified']
        if run['paused']:
            blocked.append('workflow_paused')
        return {'run_id': runs[0]['run_id'], 'step': step, 'step_state': states[step]['state'],
                'graph_sha256': run['graph_sha256'], 'recorded_prerequisites': results,
                'blocked_recorded_prerequisites': blocked,
                'status': 'blocked' if blocked else 'recorded_prerequisites_verified_not_task_authorization',
                'limitations': ['Only direct recorded parent prerequisites are considered; unrecorded inputs and specialized operations require separate review.',
                                'A supplied inventory and graph approval provenance do not authenticate a user or establish remote availability.',
                                'Existing workflow helpers must enforce state and approval gates; this report does not grant permission to act.']}
    finally:
        con.close()
        parent.IDEA_ROOT, parent.SNAP_ROOT, parent.OUTPUT_ROOT = old_roots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory', required=True); parser.add_argument('--idea-dir', required=True); parser.add_argument('--step', required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(ws.read_json(args.inventory), args.idea_dir, args.step), indent=2))
    except (ValueError, OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print('Error: '+str(exc), file=sys.stderr); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
