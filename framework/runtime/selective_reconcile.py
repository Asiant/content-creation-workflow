#!/usr/bin/env python3
"""Report supplied Drive/local differences without merging or granting approvals.

Observed metadata and completeness assertions are not independently verified.
This is a review aid, not an import operation or a save.
"""
import argparse
import json
import sys
from pathlib import Path

import selective_capture as capture
import selective_workspace as ws

SCHEMA = 'arena-selective-workspace-v1/reconciliation-report'
LOCAL_SCHEMA = 'arena-selective-workspace-v1/local-observation'


def observe_local(baseline, directory, paths, writers_paused=False):
    """Hash explicitly selected local regular files; never infer deletions."""
    ws.validate_manifest(baseline)
    if writers_paused is not True:
        ws.fail('Confirm all local writers are paused')
    if not isinstance(paths, list) or not paths or len(paths) > ws.MAX_ENTRIES:
        ws.fail('Select at least one explicit local path')
    root = ws._safe_dir(directory)
    seen = set()
    files = []
    total = 0
    for path in paths:
        ws.relative_path(path)
        if path == 'workflow.db':
            ws.fail('Use a consistent SQLite backup for database review; live workflow.db cannot be observed here')
        if path.casefold() in seen:
            ws.fail('Duplicate or case-colliding local path')
        seen.add(path.casefold())
        source = capture._source(root, path)
        size, digest = capture._hash(source)
        total += size
        if total > ws.MAX_TOTAL:
            ws.fail('Selected local files exceed total size limit')
        files.append({'path': path, 'size': size, 'sha256': digest})
    return {'schema': LOCAL_SCHEMA, 'project_id': baseline['project_id'],
            'framework_commit': baseline['framework_commit'], 'files': sorted(files, key=lambda item: item['path'])}


def report(baseline, observed, local=None, listing_complete=False):
    ws.validate_manifest(baseline)
    ws.validate_manifest(observed)
    if type(listing_complete) is not bool:
        ws.fail('Listing completeness must be a boolean assertion')
    if (baseline['project_id'], baseline['framework_commit']) != (observed['project_id'], observed['framework_commit']):
        ws.fail('Observed project or framework identity differs; manual investigation required')
    remote_diff = ws.compare(baseline, observed)
    remote_by_kind = {kind: set(paths) for kind, paths in remote_diff.items()}
    remote_changed = set().union(*remote_by_kind.values())
    before = {x['path']: x for x in baseline['files']}
    after = {x['path']: x for x in observed['files']}
    local_by_path = {}
    local_changed = set()
    if local is not None:
        fields = {'schema', 'project_id', 'framework_commit', 'files'}
        if not isinstance(local, dict) or set(local) != fields or local['schema'] != LOCAL_SCHEMA:
            ws.fail('Invalid local observation')
        if (baseline['project_id'], baseline['framework_commit']) != (local['project_id'], local['framework_commit']):
            ws.fail('Local project or framework identity differs; manual investigation required')
        if not isinstance(local['files'], list) or len(local['files']) > ws.MAX_ENTRIES:
            ws.fail('Invalid local observation files')
        folded = set()
        for entry in local['files']:
            if not isinstance(entry, dict) or set(entry) != {'path', 'size', 'sha256'}:
                ws.fail('Invalid local file observation')
            path = ws.relative_path(entry['path']); ws._size(entry['size'], ws.MAX_FILE); ws._hash(entry['sha256'])
            if path.casefold() in folded:
                ws.fail('Duplicate or case-colliding local observation path')
            folded.add(path.casefold()); local_by_path[path] = entry
            old = before.get(path)
            if old is None or (old['size'], old['sha256']) != (entry['size'], entry['sha256']):
                local_changed.add(path)
    conflicts = sorted(remote_changed & local_changed)
    changes = []
    for path in sorted(remote_changed):
        kinds = [kind for kind, paths in remote_by_kind.items() if path in paths]
        # No attempt is made to infer approval from a path. A snapshot/pin is
        # always sensitive, but every other file may also be approved.
        protected = (path == 'workflow.db' or path.startswith(('snapshots/', 'graph/', 'video-graph/')))
        changes.append({'path': path, 'remote_changes': kinds,
                        'baseline': before.get(path), 'observed': after.get(path),
                        'local': local_by_path.get(path) if local is not None else None,
                        'local_change': (path in local_changed) if path in local_by_path else None,
                        'potential_conflict': (path in local_changed) if path in local_by_path else None,
                        'sensitive_state_or_snapshot': protected,
                        'disposition': 'requires_individual_human_review'})
    return {
        'schema': SCHEMA, 'project_id': baseline['project_id'],
        'baseline_generation': baseline['generation'], 'observed_generation': observed['generation'],
        'listing_completeness_asserted': listing_complete,
        'changes': changes, 'local_only_changes': sorted(local_changed - remote_changed),
        'potential_conflicts': conflicts,
        'status': 'review_only_no_changes_applied',
        'warnings': [
            'Supplied listings and hashes are not independently authenticated; verify actual bytes before any import.',
            'A completeness flag is an operator assertion, not proof. Incomplete listings can appear as missing files.',
            'Local observations cover selected paths only; omitted or unmaterialized paths are unknown, not deletions. Supplied hashes are unverified.',
            'All changes require individual direction; approval applies to exact reviewed bytes and is never transferred by this report.',
            'Do not automatically merge, overwrite, delete, publish, or adopt based on this report.',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    observe = commands.add_parser('observe-local')
    observe.add_argument('--baseline', required=True)
    observe.add_argument('--directory', required=True)
    observe.add_argument('--path', action='append', required=True)
    observe.add_argument('--writers-paused', action='store_true')
    observe.add_argument('--output', required=True)
    review = commands.add_parser('report')
    review.add_argument('--baseline', required=True)
    review.add_argument('--observed', required=True)
    review.add_argument('--local')
    review.add_argument('--listing-complete', action='store_true')
    review.add_argument('--output', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'observe-local':
            result = observe_local(ws.read_json(args.baseline), args.directory, args.path, args.writers_paused)
            status = 'selected_local_hashes_only'
        else:
            result = report(ws.read_json(args.baseline), ws.read_json(args.observed),
                            ws.read_json(args.local) if args.local else None, args.listing_complete)
            status = result['status']
        with Path(args.output).open('x', encoding='utf-8') as out:
            json.dump(result, out, indent=2, ensure_ascii=False)
            out.write('\n')
        print(json.dumps({'output': args.output, 'status': status}, indent=2))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('Error: ' + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
