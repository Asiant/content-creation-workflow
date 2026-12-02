#!/usr/bin/env python3
"""Read-only preflight for a proposed video extension; no adoption or video creation.

This is an intentionally incomplete first implementation slice. It does not alter
ideas, create tables, start videos, run the proposed YAML, or authorize actions.
"""
import argparse
import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import yaml
import workflow_helper as parent
from ideation_review import workbook_ideas

ROOT = Path(__file__).resolve().parent
VERSIONS = parent.VERSIONS_ROOT
GRAPH = VERSIONS / 'video-workflow-0.1.0.yaml'
GUIDE = VERSIONS / 'video-workflow-guidance-proposal.md'
RECEIPT = VERSIONS / 'video-workflow-0.1.0.approval.json'
DESIGN = VERSIONS / 'video-extension-implementation-design-1.0.0.md'
DESIGN_RECEIPT = VERSIONS / 'video-extension-implementation-design-1.0.0.approval.json'
# Exactly the artifacts approved as the design basis; no other graph is supported.
GRAPH_SHA256 = '931056d99d7df63f8f7853a6f5024d835d1102f8eef2e212220b5c6e97acf1b8'
GUIDE_SHA256 = 'd83dd5a757956943425891b187485065ad26159bb8522174bfb1eee8b991f2b0'
DESIGN_SHA256 = 'fb7f2c91c324bd92d7339c54643790610533cd4881bff6535df24f5fbc7162ab'
REQUIRED_COLUMNS = {
    'events': {'id','run_id','event_type','step','actor','decision','artifact','artifact_version','details'},
    'helper_runs': {'run_id','graph_version','graph_sha256','graph_yaml','paused','pause_reason'},
    'helper_steps': {'run_id','step','state','latest_submission','approved_submission'},
    'helper_submissions': {'id','run_id','step','version','snapshot_path','sha256','input_versions'},
    'helper_ideation_rounds': {'run_id','round_id','state','review_origin','selected_submission','input_versions'},
    'helper_ideation_selections': {'id','run_id','round_id','submission_id','selected_ids','event_id','input_versions'},
    'helper_ideation_submissions': {'submission_id','run_id','round_id'},
}


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def verified_design():
    for path, digest in ((GRAPH, GRAPH_SHA256), (GUIDE, GUIDE_SHA256), (DESIGN, DESIGN_SHA256)):
        if not path.is_file() or sha(path) != digest:
            raise ValueError('Missing or changed reviewed design artifact: ' + str(path))
    graph = yaml.safe_load(GRAPH.read_bytes())
    ref = graph.get('workflow', {}).get('guidance', {})
    if ref.get('path') != GUIDE.name or ref.get('sha256') != GUIDE_SHA256:
        raise ValueError('Graph guidance reference mismatch.')
    try:
        receipt = json.loads(RECEIPT.read_text(encoding='utf-8'))
        design_receipt = json.loads(DESIGN_RECEIPT.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError('Missing or invalid design approval receipt.') from exc
    if (receipt.get('decision') != 'approved' or receipt.get('actor') != 'channel-leader'
        or receipt.get('graph_sha256') != GRAPH_SHA256 or receipt.get('guidance_sha256') != GUIDE_SHA256
        or design_receipt.get('decision') != 'approved' or design_receipt.get('actor') != 'channel-leader'
        or design_receipt.get('reviewed_design_sha256') != DESIGN_SHA256):
        raise ValueError('Design approval receipt does not match reviewed artifacts.')
    return graph


def open_parent(idea_dir):
    root = Path(idea_dir).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Existing idea directory is required.')
    db = root / 'workflow.db'
    if not db.is_file() or not db.resolve().is_relative_to(root):
        raise ValueError('Existing safe idea-local workflow.db is required.')
    # No CREATE/DDL; URI read-only mode. Begin one consistent read transaction.
    con = sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA query_only=ON')
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('BEGIN')
    try:
        tables = {r['name'] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table, columns in REQUIRED_COLUMNS.items():
            if table not in tables:
                raise ValueError('Unsupported parent schema: missing ' + table)
            # table is from the constant allowlist above, never from user input.
            actual = {r['name'] for r in con.execute('PRAGMA table_info(' + table + ')')}
            if not columns.issubset(actual):
                raise ValueError('Unsupported parent schema columns: ' + table)
        if con.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('Parent SQLite quick_check failed.')
        if con.execute('PRAGMA foreign_key_check').fetchone() is not None:
            raise ValueError('Parent SQLite foreign_key_check failed.')
        parent.IDEA_ROOT = parent.SNAP_ROOT = parent.OUTPUT_ROOT = root
        run, graph = parent.get_run(con, 'idea')
        if str(graph['workflow']['version']) != '0.5.0':
            raise ValueError('Only v0.5.0 parent ideas are included in this preview.')
        return root, con, run, graph
    except Exception:
        con.close()
        raise


def approved_inputs(con, graph):
    st = parent.states(con, 'idea')
    parent.check_ideation_ready(con, 'idea', graph, st)
    result = {}
    for step in graph['steps']['content_ideation']['prerequisites']:
        sub, _ = parent.verified_submission(con, st[step]['approved_submission'])
        result[step] = {'submission_id': sub['id'], 'version': sub['version'],
                        'snapshot_path': sub['snapshot_path'], 'sha256': sub['sha256']}
    return result


def selection(con, run, graph, round_id, idea_id):
    if run['paused']:
        raise ValueError('Parent idea is paused.')
    inputs = approved_inputs(con, graph)
    row = parent.find_round(con, 'idea', round_id)
    if row['state'] != 'completed' or not row['selected_submission']:
        raise ValueError('Round is not completed and currently usable.')
    latest = con.execute('''SELECT * FROM helper_ideation_selections
        WHERE run_id=? AND round_id=? ORDER BY id DESC LIMIT 1''', ('idea', round_id)).fetchone()
    if not latest or latest['submission_id'] != row['selected_submission']:
        raise ValueError('Current selection does not match the round selected submission.')
    sub, data = parent.verified_submission(con, latest['submission_id'])
    membership = con.execute('''SELECT 1 FROM helper_ideation_submissions
        WHERE submission_id=? AND run_id=? AND round_id=?''', (sub['id'], 'idea', round_id)).fetchone()
    if not membership or sub['run_id'] != 'idea' or sub['step'] != 'content_ideation':
        raise ValueError('Selected workbook is not a submission of this round.')
    valid = workbook_ideas(data)
    ids = json.loads(latest['selected_ids'])
    if not isinstance(ids, list) or not ids or len(ids) != len(set(ids)) or any(x not in valid for x in ids):
        raise ValueError('Invalid selection IDs in the parent record.')
    if idea_id not in ids:
        raise ValueError('Exact idea ID was not selected in the current decision.')
    ev = con.execute('SELECT * FROM events WHERE id=?', (latest['event_id'],)).fetchone()
    if not ev:
        raise ValueError('Selection decision event is missing.')
    detail = json.loads(ev['details'])
    if (ev['run_id'] != 'idea' or ev['step'] != 'content_ideation' or ev['event_type'] != 'decision'
        or ev['actor'] != 'channel-leader' or ev['decision'] not in ('approved','reaffirmed')
        or ev['artifact'] != sub['snapshot_path'] or str(ev['artifact_version']) != str(sub['version'])
        or detail.get('round_id') != round_id or detail.get('selected_idea_ids') != ids
        or detail.get('sha256') != sub['sha256']):
        raise ValueError('Selection record and decision event do not match.')
    recorded_inputs = json.loads(latest['input_versions'])
    round_inputs = json.loads(row['input_versions'])
    current = {name: item['submission_id'] for name, item in inputs.items()}
    if recorded_inputs != current or round_inputs != current:
        raise ValueError('Selection input provenance does not match current parent approvals.')
    return {'round_id':round_id, 'selected_idea_id':idea_id, 'selection_record_id':latest['id'],
            'selection_event_id':latest['event_id'], 'workbook_submission_id':sub['id'],
            'workbook_version':sub['version'], 'workbook_snapshot':sub['snapshot_path'],
            'workbook_sha256':sub['sha256'], 'parent_inputs':inputs}


def inspect(idea_dir, round_id=None, idea_id=None):
    verified_design()
    root, con, run, graph = open_parent(idea_dir)
    try:
        warnings = []
        if run['paused']:
            warnings.append('Parent idea is paused.')
        try:
            inputs = approved_inputs(con, graph)
        except ValueError as exc:
            inputs = None
            warnings.append(str(exc))
        result = {
            'mode':'read-only preview only; adoption and video workflow are not implemented',
            'idea_directory':str(root), 'parent_version':str(graph['workflow']['version']),
            'parent_graph_sha256':run['graph_sha256'], 'parent_paused':bool(run['paused']),
            'reviewed_extension_graph_sha256':GRAPH_SHA256, 'reviewed_guidance_sha256':GUIDE_SHA256,
            'reviewed_implementation_design_sha256':DESIGN_SHA256,
            'approved_ideation_prerequisites':inputs, 'warnings':warnings,
            'adoption_supported':False, 'video_start_supported':False,
            'compatibility_not_yet_established':True,
        }
        if (round_id is None) != (idea_id is None):
            raise ValueError('Provide both round ID and exact selected idea ID.')
        if round_id is not None:
            result['selection_provenance'] = selection(con, run, graph, round_id, idea_id)
        return result
    finally:
        con.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--idea-dir', required=True)
    parser.add_argument('--round-id')
    parser.add_argument('--selected-id')
    args = parser.parse_args()
    try:
        result = inspect(args.idea_dir, args.round_id, args.selected_id)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, yaml.YAMLError) as exc:
        print('Preview blocked: ' + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
