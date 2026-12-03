#!/usr/bin/env python3
"""Experimental selective-save executor over an injected transport.

No Drive adapter is provided. This module is for disposable transport fixtures;
its confirmation callback and backend are trusted integration boundaries, not
authenticated user identity or independent proof of Drive state. Single active
session and externally paused writers remain mandatory.
"""
import copy
import hashlib
import json
from pathlib import Path

import selective_capture as capture
import selective_seal as seal
import selective_transfer as transfer
import selective_validate as validate
import selective_workspace as ws


class IncompleteSave(ValueError):
    """A remote operation may have succeeded. Inspect before retrying."""


def _bytes_hash(data):
    if not isinstance(data, bytes):
        ws.fail('Transport read must return bytes')
    return len(data), hashlib.sha256(data).hexdigest()


def _encode(value):
    return (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode('utf-8')


def _meta(backend, fid, parent=None, name=None, size=None, digest=None):
    ws._id(fid)
    meta = backend.stat(fid)
    fields = {'file_id', 'parent_id', 'name', 'size', 'sha256'}
    if not isinstance(meta, dict) or set(meta) != fields:
        ws.fail('Invalid transport metadata')
    ws._id(meta['file_id']); ws._id(meta['parent_id']); ws._size(meta['size'], ws.MAX_FILE); ws._hash(meta['sha256'])
    if not isinstance(meta['name'], str) or not meta['name'] or '/' in meta['name'] or any(ord(x) < 32 for x in meta['name']):
        ws.fail('Invalid transport name')
    if meta['file_id'] != fid or (parent is not None and meta['parent_id'] != parent) or (name is not None and meta['name'] != name):
        ws.fail('Remote object identity mismatch')
    if (size is not None and meta['size'] != size) or (digest is not None and meta['sha256'] != digest):
        ws.fail('Remote object metadata mismatch')
    return meta


def _read_verified(backend, fid, parent, size, digest, name=None):
    _meta(backend, fid, parent, name, size, digest)
    if size > transfer.MAX_PART:
        ws.fail('Object exceeds executor readback limit')
    data = backend.read(fid)
    if _bytes_hash(data) != (size, digest):
        ws.fail('Remote readback content mismatch')
    return data


def _find(backend, folder, name):
    """Backend must return every result for this exact name and folder."""
    result = backend.find(folder, name)
    if not isinstance(result, dict) or set(result) != {'complete', 'file_ids'} or result['complete'] is not True:
        ws.fail('Exact-name listing is incomplete or untrusted')
    ids = result['file_ids']
    if not isinstance(ids, list) or len(ids) > 1:
        ws.fail('Ambiguous exact-name result; inspect manually')
    for fid in ids:
        ws._id(fid)
        _meta(backend, fid, folder, name)
    return ids


def _ensure(backend, folder, name, data, allow_create=True):
    """Reuse exact prior object or create one and verify actual readback.

    Never retry a failed create inside this call. A later invocation asks for
    confirmation again and first inspects the exact unique name.
    """
    size, digest = _bytes_hash(data)
    if size > transfer.MAX_PART:
        ws.fail('Object exceeds executor upload/readback limit')
    existing = _find(backend, folder, name)
    if existing:
        fid = existing[0]
        _read_verified(backend, fid, folder, size, digest, name)
    else:
        if not allow_create:
            raise IncompleteSave('Completion already exists but a referenced object is missing; inspect without creating replacements')
        try:
            fid = backend.create(folder, name, data)
        except Exception as exc:
            raise IncompleteSave('Create outcome uncertain for ' + name + '; inspect exact-name listing before retrying') from exc
        ws._id(fid)
        _read_verified(backend, fid, folder, size, digest, name)
        found = _find(backend, folder, name)
        if found != [fid]:
            ws.fail('Created object is not uniquely visible; inspect manually')
    return {'file_id': fid, 'parent_id': folder, 'size': size, 'sha256': digest,
            'verification': 'download_sha256', 'revision': None}


def _local_file(path, expected_size, expected_sha):
    path = Path(path)
    root = ws._safe_dir(path.parent)
    src = capture._source(root, path.name)
    if capture._hash(src) != (expected_size, expected_sha):
        ws.fail('Local staged bytes changed')
    if expected_size > transfer.MAX_PART:
        ws.fail('Staged object exceeds executor limit')
    data = src.read_bytes()
    if _bytes_hash(data) != (expected_size, expected_sha):
        ws.fail('Local staged bytes changed during read')
    return data


def _write_matching(path, data):
    path = Path(path)
    if path.exists() or path.is_symlink():
        if path.is_symlink() or not path.is_file() or path.read_bytes() != data:
            ws.fail('Existing local result differs; retain it for inspection')
    else:
        with path.open('xb') as output:
            output.write(data)


def _preview_receipt(plan, baseline, folder):
    objects = []
    for file in plan['files']:
        for part in file['parts']:
            objects.append({'name': part['name'], 'file_id': 'preview-' + plan['plan_id'] + '-' + part['name'],
                            'parent_id': folder, 'size': part['size'], 'sha256': part['sha256'],
                            'verification': 'download_sha256', 'revision': None})
    return {'schema': transfer.RECEIPT, 'plan_id': plan['plan_id'], 'destination_folder_id': folder,
            'state': 'verified', 'objects': objects}


def execute(backend, baseline_file, previous_file, previous_id, capture_dir, stage_dir, core_dir,
            last_task, confirm, writers_paused=False):
    """Execute a previously prepared save against a fixture backend.

    Backend contract: stat(id) -> metadata dict; read(id) -> exact bytes;
    find(folder,name) -> {complete: bool, file_ids: list}; create(folder,name,
    bytes) -> new id. No method may silently overwrite. Backend results and the
    confirmation callback are trusted, and no locking or merge is provided.
    """
    if writers_paused is not True:
        ws.fail('Confirm writers are paused throughout the save')
    if not callable(confirm):
        ws.fail('A save-confirmation callback is required')
    baseline_file, previous_file = Path(baseline_file), Path(previous_file)
    baseline = ws.read_json(baseline_file)
    prior = ws.read_json(previous_file)
    seal.validate_marker(prior, baseline_file)
    folder = prior['destination_folder_id']
    plan = ws.read_json(Path(stage_dir)/'plan.json')
    transfer._validate_plan(plan, baseline)
    seal._task(last_task)

    # Establish that the previously selected record and inventory are still the
    # exact objects on this transport. Metadata evidence for unchanged objects
    # avoids downloading unrelated media on every save.
    prev_size, prev_hash = capture._hash(previous_file)
    _read_verified(backend, previous_id, folder, prev_size, prev_hash)
    manifest = prior['manifest']
    _read_verified(backend, manifest['file_id'], folder, manifest['size'], manifest['sha256'])
    for item in prior['objects']:
        _meta(backend, item['file_id'], item['parent_id'], size=item['size'], digest=item['sha256'])

    preview = transfer.candidate(baseline, capture_dir, stage_dir, _preview_receipt(plan, baseline, folder))
    validate.validate_core(preview, core_dir, [])
    proposal = {'project_id': baseline['project_id'], 'baseline_generation': baseline['generation'],
                'new_generation': plan['plan_id'], 'destination_folder_id': folder, 'last_task': last_task,
                'changes': [{'path': item['path'], 'size': item['size'], 'sha256': item['sha256']} for item in plan['files']],
                'note': 'New immutable objects and completion record; no approval or external publication.'}
    if confirm(copy.deepcopy(proposal)) is not True:
        raise IncompleteSave('Save not confirmed; no new objects created')
    # Recheck staged/captured bytes and core after the confirmation callback.
    checked = transfer.candidate(baseline, capture_dir, stage_dir, _preview_receipt(plan, baseline, folder))
    if checked != preview:
        ws.fail('Save proposal changed after confirmation')
    validate.validate_core(checked, core_dir, [])

    marker_name = 'arena-' + plan['plan_id'] + '.complete.json'
    marker_already_present = bool(_find(backend, folder, marker_name))
    parts = []
    for item in plan['files']:
        for part in item['parts']:
            data = _local_file(Path(stage_dir)/part['name'], part['size'], part['sha256'])
            name = 'arena-' + plan['plan_id'] + '-' + part['name']
            ev = _ensure(backend, folder, name, data, allow_create=not marker_already_present)
            parts.append({'name': part['name'], **ev})
    receipt = {'schema': transfer.RECEIPT, 'plan_id': plan['plan_id'], 'destination_folder_id': folder,
               'state': 'verified', 'objects': parts}
    candidate = transfer.candidate(baseline, capture_dir, stage_dir, receipt)
    candidate_bytes = _encode(candidate)
    candidate_path = Path(stage_dir)/'executor-candidate.json'
    _write_matching(candidate_path, candidate_bytes)
    candidate_ev = _ensure(backend, folder, 'arena-' + plan['plan_id'] + '-inventory.json', candidate_bytes,
                           allow_create=not marker_already_present)
    previous_ev = {'file_id': previous_id, 'parent_id': folder, 'size': prev_size, 'sha256': prev_hash,
                   'verification': 'download_sha256', 'revision': None}
    record = seal.advance(baseline_file, previous_file, previous_ev, capture_dir, stage_dir, receipt,
                          candidate_path, core_dir, [], candidate_ev, last_task, True)
    record_bytes = _encode(record)
    record_path = Path(stage_dir)/'executor-completion.json'
    _write_matching(record_path, record_bytes)
    # This must be the final create; readback and exact-name inspection follow.
    complete_ev = _ensure(backend, folder, marker_name, record_bytes, allow_create=not marker_already_present)
    return {'state': 'completed_on_injected_transport', 'proposal': proposal,
            'candidate_file': str(candidate_path), 'completion_file': str(record_path),
            'completion_evidence': complete_ev,
            'limitations': ['Fixture transport and confirmation callback are trusted; no live Drive adapter is implemented.',
                            'Paused writers, prior inventory scope and one active session are externally coordinated.',
                            'Browsable current view and external-edit reconciliation are separate.']}
