#!/usr/bin/env python3
"""Read-only, offline preflight of an operator-supplied Drive listing.

This is an adoption *discussion* aid, not an inventory, backup, permission to
write, complete dependency analysis, or an authenticated Drive observation.
"""
import argparse
import json
import sys
from collections import defaultdict, deque
from pathlib import Path

import selective_workspace as ws

SCHEMA = 'arena-selective-workspace-v1/adoption-observation'
REPORT = 'arena-selective-workspace-v1/adoption-report'
MAX_OBSERVATIONS = ws.MAX_ENTRIES


def analyze(observation, transfer_limit):
    """Analyze a flattened listing; no downloads or mutation are performed."""
    keys = {'schema', 'root_folder_id', 'listing_complete', 'objects'}
    if not isinstance(observation, dict) or set(observation) != keys or observation['schema'] != SCHEMA:
        ws.fail('Invalid adoption observation')
    root = observation['root_folder_id']
    ws._id(root)
    if type(observation['listing_complete']) is not bool:
        ws.fail('listing_complete must be a boolean assertion')
    ws._size(transfer_limit, ws.MAX_FILE)
    if transfer_limit < 1:
        ws.fail('Transfer limit must be positive')
    objects = observation['objects']
    if not isinstance(objects, list) or len(objects) > MAX_OBSERVATIONS:
        ws.fail('Invalid object count')
    by_id = {}
    children = defaultdict(list)
    for obj in objects:
        if not isinstance(obj, dict) or set(obj) != {'id', 'parent_id', 'name', 'kind', 'size', 'sha256', 'downloadable'}:
            ws.fail('Invalid observed object')
        fid, parent = obj['id'], obj['parent_id']
        ws._id(fid); ws._id(parent)
        if fid == root or fid in by_id:
            ws.fail('Duplicate object ID or root listed as child')
        name = obj['name']
        if not isinstance(name, str) or not name or len(name) > 1024 or any(ord(c) < 32 or ord(c) == 127 for c in name):
            ws.fail('Invalid observed name')
        kind = obj['kind']
        if kind not in ('folder', 'file', 'native', 'shortcut', 'other'):
            ws.fail('Unknown observed object kind')
        if type(obj['downloadable']) is not bool:
            ws.fail('Invalid downloadable assertion')
        if obj['size'] is not None:
            ws._size(obj['size'], 2**63 - 1)
        if obj['sha256'] is not None:
            ws._hash(obj['sha256'])
        if kind == 'folder' and (obj['size'] is not None or obj['sha256'] is not None):
            ws.fail('Folders cannot have file size or hash')
        by_id[fid] = obj
        children[parent].append(obj)

    blockers, warnings, files = [], [], []
    def issue(target, code, **detail):
        target.append({'code': code, **detail})
    if not observation['listing_complete']:
        issue(blockers, 'incomplete_listing', detail='Paginate all folders and inspect truncation before drawing conclusions.')

    paths = {root: ''}
    reachable = set()
    queue = deque([root])
    while queue:
        parent = queue.popleft()
        siblings = children.get(parent, [])
        names = defaultdict(list)
        for obj in siblings:
            names[obj['name'].casefold()].append(obj['id'])
        for ids in names.values():
            if len(ids) > 1:
                issue(blockers, 'ambiguous_sibling_names', parent_id=parent, object_ids=sorted(ids))
        for obj in siblings:
            fid = obj['id']
            # A single-parent observation means reachable cycles are impossible;
            # the set check is still defensive against malformed input.
            if fid in reachable:
                issue(blockers, 'repeated_object', object_id=fid)
                continue
            reachable.add(fid)
            name = obj['name']
            path = paths[parent] + ('/' if paths[parent] else '') + name
            safe_path = True
            try:
                # Each Drive name must be one path component. Sidecars are
                # diagnosed separately, not accepted as workspace objects.
                if '/' in name or '\\' in name:
                    raise ValueError('name contains a path separator')
                if path not in ('workflow.db-wal', 'workflow.db-shm', 'workflow.db-journal'):
                    ws.relative_path(path)
            except ValueError:
                safe_path = False
                issue(blockers, 'unsafe_path', object_id=fid, path=path)
            if obj['kind'] == 'folder':
                if path in ('workflow.db-wal', 'workflow.db-shm', 'workflow.db-journal'):
                    issue(blockers, 'sqlite_sidecar_name_is_folder', object_id=fid, path=path)
                elif safe_path:
                    paths[fid] = path
                    queue.append(fid)
                # Unsafe/too-long paths are not expanded: their descendants are
                # reported as unreachable, avoiding unbounded path growth.
                continue
            if children.get(fid):
                issue(blockers, 'nonfolder_parent', object_id=fid)
            if path in ('workflow.db-wal', 'workflow.db-shm', 'workflow.db-journal'):
                issue(blockers, 'sqlite_sidecar', object_id=fid, path=path,
                      detail='Pause writers and inspect/backup SQLite; do not ignore sidecars.')
            if obj['kind'] != 'file':
                issue(blockers, 'unsupported_object_kind', object_id=fid, path=path, kind=obj['kind'])
            if not obj['downloadable']:
                issue(blockers, 'not_downloadable', object_id=fid, path=path)
            if obj['size'] is None or obj['sha256'] is None:
                issue(blockers, 'missing_content_metadata', object_id=fid, path=path)
            if obj['size'] is not None and obj['size'] > ws.MAX_FILE:
                issue(blockers, 'exceeds_workspace_file_limit', object_id=fid, path=path, size=obj['size'])
            if obj['size'] is not None and obj['size'] > transfer_limit:
                issue(warnings, 'exceeds_transfer_limit', object_id=fid, path=path, size=obj['size'],
                      detail='A user-provided local copy or another verified transfer method is needed; existing inaccessible files cannot be chunked by assumption.')
            files.append({'object_id': fid, 'path': path, 'kind': obj['kind'], 'size': obj['size'], 'sha256': obj['sha256']})

    for fid in sorted(set(by_id) - reachable):
        issue(blockers, 'unreachable_or_cyclic_object', object_id=fid, parent_id=by_id[fid]['parent_id'])
    known_total = sum(f['size'] for f in files if f['kind'] == 'file' and f['size'] is not None)
    if known_total > ws.MAX_TOTAL:
        issue(blockers, 'exceeds_workspace_total_limit', size=known_total)
    exact = {f['path'] for f in files if f['kind'] == 'file'}
    for path in ('workflow.db', 'graph/workflow.yaml', 'graph/approval-provenance.json'):
        if path not in exact:
            issue(blockers, 'missing_core_file', path=path)
    issue(warnings, 'content_and_listing_unverified', detail='Metadata and listing completeness are supplied, not independently authenticated; verify bytes and paginate Drive.')
    issue(warnings, 'workflow_dependencies_unreviewed', detail='Inspect a consistent SQLite backup, workflow pins, approvals, active and historical media, and unrecorded dependencies separately.')
    return {
        'schema': REPORT,
        'root_folder_id': root,
        'listing_completeness_asserted': observation['listing_complete'],
        'observed_objects': len(objects),
        'reachable_objects': len(reachable),
        'files': sorted(files, key=lambda f: (f['path'], f['object_id'])),
        'blockers': blockers,
        'warnings': warnings,
        'options': [
            {'choice': 'in_place', 'tradeoff': 'Keeps existing locations but introduces managed objects into the existing project; requires careful collision review and explicit approval before any writes.'},
            {'choice': 'separate_copy', 'tradeoff': 'Keeps the original untouched during adoption but needs separate storage, verified copies and a decision about which copy becomes authoritative.'},
        ],
        'status': 'discussion_only_not_ready_or_authorized',
        'limitations': [
            'This report cannot establish inventory completeness, content integrity, project readiness, approval state or authorization.',
            'No Drive API call, download, copy, upload, rename, deletion or workflow mutation was performed.',
            'The user must choose an adoption approach and separately approve specific writes.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--observation', required=True)
    parser.add_argument('--transfer-limit', type=int, required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    try:
        report = analyze(ws.read_json(args.observation), args.transfer_limit)
        with Path(args.output).open('x', encoding='utf-8') as out:
            json.dump(report, out, indent=2, ensure_ascii=False)
            out.write('\n')
        print(json.dumps({'report': args.output, 'status': report['status']}, indent=2))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('Error: ' + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
