#!/usr/bin/env python3
"""Experimental selective open over an injected, trusted transport.

No live Drive adapter is provided. This validates actual selected bytes, but
cannot authenticate the supplied completion record, prove the baseline is
complete, discover every task dependency, or grant workflow approval.
"""
import json
import os
import subprocess
import tempfile
from pathlib import Path

import selective_save_executor as transport
import selective_seal as seal
import selective_workspace as ws


def _framework_commit(checkout):
    checkout = ws._safe_dir(checkout)
    def git(*args):
        try:
            result = subprocess.run(['git', '-C', str(checkout), *args], check=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=15)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError('Unable to inspect local framework checkout') from exc
        return result.stdout.strip()
    root = Path(git('rev-parse', '--show-toplevel'))
    if root != checkout:
        ws.fail('Use the framework repository root, not a subdirectory')
    commit = git('rev-parse', '--verify', 'HEAD^{commit}')
    if not ws.COMMIT.fullmatch(commit):
        ws.fail('Invalid local Git commit')
    if git('status', '--porcelain', '--untracked-files=normal'):
        ws.fail('Framework checkout has uncommitted or untracked files; inspect before opening')
    return commit


def _load_remote_json(backend, fid, parent=None, expected_size=None, expected_sha=None):
    meta = transport._meta(backend, fid, parent, size=expected_size, digest=expected_sha)
    if meta['size'] > 32*1024**2:
        ws.fail('Remote JSON exceeds the local limit')
    data = transport._read_verified(backend, fid, meta['parent_id'], meta['size'], meta['sha256'])
    try:
        value = json.loads(data.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise ValueError('Invalid remote JSON') from exc
    return meta, data, value


def open_workspace(backend, completion_id, folder, checkout, staging_dir, destination, paths):
    """Fetch selected content by exact IDs into a fresh local directory.

    Returns the last-task hint for the user to accept or redirect; it does not
    start a task. Backend results and selected completion ID are trusted, not a
    cryptographic authorization or an independent proof of scope.
    """
    ws._id(folder); ws._id(completion_id)
    if not isinstance(paths, list):
        ws.fail('Selected paths must be a list')
    for path in paths:
        ws.relative_path(path)
    if len(set(paths)) != len(paths):
        ws.fail('Duplicate selected path')
    checkout = ws._safe_dir(checkout)
    staging = ws._safe_dir(staging_dir)
    destination = Path(os.path.abspath(destination))
    parent = ws._safe_dir(destination.parent)
    if destination.exists() or destination.is_symlink():
        ws.fail('Destination already exists')
    if (staging == checkout or staging.is_relative_to(checkout) or checkout.is_relative_to(staging)
            or destination == checkout or destination.is_relative_to(checkout)
            or destination == staging or destination.is_relative_to(staging) or staging.is_relative_to(destination)):
        ws.fail('Checkout, staging and destination must not overlap')
    current_commit = _framework_commit(checkout)
    marker_meta, marker_bytes, record = _load_remote_json(backend, completion_id, folder)
    if not isinstance(record, dict) or not isinstance(record.get('manifest'), dict):
        ws.fail('Invalid completion record')
    manifest = record['manifest']
    if set(manifest) != {'file_id', 'parent_id', 'size', 'sha256', 'verification', 'revision'}:
        ws.fail('Invalid completion manifest evidence')
    _, inventory_bytes, inventory = _load_remote_json(backend, manifest['file_id'], folder, manifest['size'], manifest['sha256'])
    if not isinstance(inventory, dict):
        ws.fail('Invalid inventory')
    ws.validate_manifest(inventory)
    if inventory['framework_commit'] != current_commit:
        ws.fail('Framework checkout does not match the recorded commit')
    workspace_stage = Path(tempfile.mkdtemp(prefix='selective-open-', dir=staging))
    try:
        (workspace_stage/'completion.json').write_bytes(marker_bytes)
        (workspace_stage/'inventory.json').write_bytes(inventory_bytes)
        seal.validate_marker(record, workspace_stage/'inventory.json', folder)
        object_evidence = {e['file_id']: e for e in record['objects']}
        if completion_id == manifest['file_id'] or completion_id in object_evidence:
            ws.fail('Completion ID collides with a content object')
        all_paths = {f['path'] for f in inventory['files']}
        mandatory = {p for p in all_paths if p.startswith(('graph/', 'video-graph/'))}
        mandatory.add('workflow.db')
        mandatory.update(p for p in ('AGENTS.md', 'idea.md', '03-branding/production-defaults.md') if p in all_paths)
        entries = ws.select(inventory, paths=sorted(mandatory | set(paths)))
        payload = workspace_stage/'payload'; payload.mkdir(mode=0o700)
        downloaded = set()
        for entry in entries:
            for obj in entry['objects']:
                if obj['file_id'] in downloaded:
                    continue
                if obj['size'] > transport.transfer.MAX_PART:
                    ws.fail('Selected object exceeds supported readback limit; obtain a verified local copy or another supported transfer')
                # Object metadata carries its original parent, which need not be
                # the completion folder for a retained baseline object.
                recorded = object_evidence.get(obj['file_id'])
                if recorded is None:
                    ws.fail('Selected object has no completion evidence')
                data = transport._read_verified(backend, obj['file_id'], recorded['parent_id'], obj['size'], obj['sha256'])
                with (payload/obj['file_id']).open('xb') as output:
                    output.write(data)
                downloaded.add(obj['file_id'])
        result = ws.materialize(inventory, payload, destination, paths=sorted(mandatory | set(paths)))
    except Exception as exc:
        raise ValueError('Open incomplete; retained local stage ' + str(workspace_stage) + ': ' + str(exc)) from exc
    return {'workspace': result['destination'], 'retained_stage': str(workspace_stage),
            'project_id': inventory['project_id'], 'generation': inventory['generation'],
            'framework_commit': current_commit, 'suggested_task': record['last_task'],
            'selected_paths': [e['path'] for e in entries], 'downloaded_object_ids': sorted(downloaded),
            'status': 'partial_workspace_not_workflow_ready',
            'limitations': ['Fixture transport and completion identity are trusted; no live Drive adapter is provided.',
                            'Suggest the last task to the user and accept redirection before starting work.',
                            'Selected bytes verified; unselected dependencies, project completeness, approvals and remote authenticity are not established.']}
