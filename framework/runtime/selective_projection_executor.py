#!/usr/bin/env python3
"""Experimental browsable-view refresh on an injected fixture transport.

No Drive adapter or UI confirmation is provided. The callback and transport
are trusted; all writers must be coordinated externally. This updates only a
projection and never grants or transfers approvals.
"""
import copy
import json
from pathlib import Path

import selective_projection as projection
import selective_save_executor as io
import selective_workspace as ws


def _view(backend, fid, folder, name, size, digest):
    io._read_verified(backend, fid, folder, size, digest, name)
    return {'file_id': fid, 'parent_id': folder, 'name': name, 'size': size,
            'sha256': digest, 'verification': 'download_sha256'}


def _move(backend, fid, old_folder, old_name, new_folder, new_name, size, digest):
    _view(backend, fid, old_folder, old_name, size, digest)
    if io._find(backend, new_folder, new_name):
        ws.fail('Move destination is occupied; inspect manually')
    try:
        backend.move(fid, old_folder, new_folder, new_name)
    except Exception as exc:
        raise io.IncompleteSave('Move outcome uncertain for ' + fid + '; inspect before retrying') from exc
    result = _view(backend, fid, new_folder, new_name, size, digest)
    if io._find(backend, old_folder, old_name) or io._find(backend, new_folder, new_name) != [fid]:
        ws.fail('Move did not produce a unique target; inspect manually')
    return result


def execute(backend, plan, source, journal_dir, confirm):
    """Refresh one view file using staged content and a retained journal.

    Backend supports the save executor methods plus move(id, old_parent,
    new_parent, new_name), which must never overwrite. No remote cleanup occurs.
    """
    projection._plan(plan)
    if not callable(confirm):
        ws.fail('A refresh-confirmation callback is required')
    journal_dir = ws._safe_dir(journal_dir)
    data = io._local_file(source, plan['size'], plan['sha256'])
    folder, history = plan['current_folder_id'], plan['history_folder_id']
    stage_name, final_name, archive_name = plan['stage_name'], plan['name'], plan['archive_name']
    old = plan['old']
    journal_path = journal_dir/('projection-' + plan['plan_id'] + '-staged.json')
    receipt_path = journal_dir/('projection-' + plan['plan_id'] + '-receipt.json')
    staged = None
    if journal_path.exists() or journal_path.is_symlink():
        staged = ws.read_json(journal_path)
        projection._current(staged)
        if (staged['parent_id'], staged['name'], staged['size'], staged['sha256']) != (folder, stage_name, plan['size'], plan['sha256']):
            ws.fail('Staging journal does not match the plan')
    proposal = {'project_id': plan['project_id'], 'generation': plan['generation'], 'path': plan['path'],
                'current_folder_id': folder, 'history_folder_id': history, 'old': old,
                'size': plan['size'], 'sha256': plan['sha256'],
                'note': 'Refresh a browsable projection; preserve the previous object and do not change approval snapshots.'}
    if confirm(copy.deepcopy(proposal)) is not True:
        raise io.IncompleteSave('Projection refresh not confirmed; no objects changed')
    # The submitted bytes are rechecked after confirmation.
    if io._local_file(source, plan['size'], plan['sha256']) != data:
        ws.fail('Projection source changed after confirmation')
    stages = io._find(backend, folder, stage_name)
    currents = io._find(backend, folder, final_name)
    archives = io._find(backend, history, archive_name)
    if len(archives) and (old is None or archives[0] != old['file_id']):
        ws.fail('Unrecognized archived object; inspect manually')
    if old is None and archives:
        ws.fail('Unexpected archived object')
    if currents and (old is None or currents[0] != old['file_id']) and (staged is None or currents[0] != staged['file_id']):
        ws.fail('Unrecognized current file; review rather than overwrite')
    if stages and staged is not None and stages[0] != staged['file_id']:
        ws.fail('Staging ID differs from journal')
    if staged is not None and currents and currents[0] == staged['file_id'] and stages:
        ws.fail('Staged object appears at multiple names')
    if old is not None:
        if not archives and (not currents or currents[0] != old['file_id']):
            ws.fail('Recognized prior view is missing; inspect before refresh')
        if archives:
            _view(backend, old['file_id'], history, archive_name, old['size'], old['sha256'])
        else:
            _view(backend, old['file_id'], folder, final_name, old['size'], old['sha256'])
    if staged is None:
        if currents and (old is None or currents[0] != old['file_id']):
            ws.fail('Final object exists without a staging journal')
        ev = io._ensure(backend, folder, stage_name, data)
        staged = {'file_id': ev['file_id'], 'parent_id': folder, 'name': stage_name,
                  'size': ev['size'], 'sha256': ev['sha256'], 'verification': 'download_sha256'}
        io._write_matching(journal_path, io._encode(staged))
    elif stages:
        _view(backend, staged['file_id'], folder, stage_name, plan['size'], plan['sha256'])
    elif not currents or currents[0] != staged['file_id']:
        ws.fail('Journaled staged object is missing; inspect before retrying')

    if old is not None and not archives:
        _move(backend, old['file_id'], folder, final_name, history, archive_name, old['size'], old['sha256'])
    archived = (_view(backend, old['file_id'], history, archive_name, old['size'], old['sha256']) if old else None)
    currents = io._find(backend, folder, final_name)
    if not currents:
        _move(backend, staged['file_id'], folder, stage_name, folder, final_name, plan['size'], plan['sha256'])
    elif currents != [staged['file_id']]:
        ws.fail('Final name is occupied; inspect rather than overwrite')
    current = _view(backend, staged['file_id'], folder, final_name, plan['size'], plan['sha256'])
    final_listing = io._find(backend, folder, final_name)
    if final_listing != [staged['file_id']]:
        ws.fail('Final projection is not unique')
    receipt = projection.complete(plan, staged, archived, current, [current], True)
    io._write_matching(receipt_path, io._encode(receipt))
    return {'status': 'projection_refreshed_on_injected_transport', 'receipt': receipt,
            'receipt_file': str(receipt_path), 'staging_journal': str(journal_path),
            'limitations': ['No live Drive adapter or authenticated confirmation is implemented.',
                            'The authoritative completion record is separate; projection refresh does not transfer approval.']}
