#!/usr/bin/env python3
"""Experimental offline inventory, selection and materialization primitives.

This module never calls Drive, makes workflow decisions, or declares a project
complete. Manifests and observations are supplied by the operator. The caller
must discover and include every task dependency and coordinate paused writers.
"""
import argparse
import ctypes
import hashlib
import json
import os
import re
import stat
import sys
import uuid
from pathlib import Path, PurePosixPath

SCHEMA = 'arena-selective-workspace-v1/inventory'
HASH = re.compile(r'^[0-9a-f]{64}$')
ID = re.compile(r'^[A-Za-z0-9_-]{1,256}$')
COMMIT = re.compile(r'^[0-9a-f]{40}(?:[0-9a-f]{24})?$')
BLOCK = 1024 * 1024
MAX_ENTRIES = 100000
MAX_PARTS = 10000
MAX_FILE = 16 * 1024**3
MAX_TOTAL = 64 * 1024**3


def fail(message):
    raise ValueError(message)


def relative_path(value):
    if (not isinstance(value, str) or not value or len(value) > 1024 or
            '\\' in value or ':' in value or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        fail('Invalid project-relative path')
    p = PurePosixPath(value)
    if p.is_absolute() or p.as_posix() != value or any(x in ('', '.', '..') for x in value.split('/')):
        fail('Unsafe or non-normalized project-relative path')
    if value in ('workflow.db-wal', 'workflow.db-shm', 'workflow.db-journal'):
        fail('SQLite sidecars cannot be workspace objects; use a consistent SQLite backup')
    return value


def _id(value):
    if not isinstance(value, str) or not ID.fullmatch(value): fail('Invalid object or project ID')


def _hash(value):
    if not isinstance(value, str) or not HASH.fullmatch(value): fail('Invalid SHA-256')


def _size(value, limit):
    if type(value) is not int or value < 0 or value > limit: fail('Invalid size')


def validate_manifest(data):
    """Validate supplied metadata only; this is not proof of remote content."""
    if not isinstance(data, dict) or set(data) != {'schema', 'project_id', 'generation', 'framework_commit', 'files'} or data['schema'] != SCHEMA:
        fail('Invalid workspace inventory schema')
    _id(data['project_id']); _id(data['generation'])
    if not isinstance(data['framework_commit'], str) or not COMMIT.fullmatch(data['framework_commit']):
        fail('Framework commit must be an exact Git object ID')
    files = data['files']
    if not isinstance(files, list) or len(files) > MAX_ENTRIES: fail('Invalid inventory file count')
    seen_paths = {}; seen_components = {}; objects = {}; total = 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {'path', 'size', 'sha256', 'objects'}: fail('Invalid file entry')
        path = relative_path(item['path']); key = path.casefold()
        if key in seen_paths: fail('Duplicate or case-insensitive path collision: ' + path)
        seen_paths[key] = path
        components = path.split('/')
        for i in range(1, len(components) + 1):
            spelling = '/'.join(components[:i]); folded = spelling.casefold()
            previous = seen_components.setdefault(folded, spelling)
            if previous != spelling: fail('Case-insensitive component collision: ' + path)
        _size(item['size'], MAX_FILE); _hash(item['sha256']); total += item['size']
        if total > MAX_TOTAL: fail('Inventory size exceeds limit')
        parts = item['objects']
        if not isinstance(parts, list) or not parts or len(parts) > MAX_PARTS: fail('Invalid object list')
        part_total = 0
        for part in parts:
            if not isinstance(part, dict) or set(part) != {'file_id', 'size', 'sha256'}: fail('Invalid object record')
            _id(part['file_id']); _size(part['size'], MAX_FILE); _hash(part['sha256'])
            existing = objects.setdefault(part['file_id'], (part['size'], part['sha256']))
            if existing != (part['size'], part['sha256']): fail('Object ID maps to different bytes')
            part_total += part['size']
        if part_total != item['size']: fail('Object sizes do not match file size: ' + path)
        if len(parts) > 1 and any(p['size'] == 0 for p in parts): fail('Empty multipart object')
        if len(parts) == 1 and item['sha256'] != parts[0]['sha256']: fail('Single-object hash mismatch')
    for key, path in seen_paths.items():
        components = key.split('/')
        for i in range(1, len(components)):
            if '/'.join(components[:i]) in seen_paths: fail('File conflicts with parent directory: ' + path)
    return data


def select(manifest, paths=(), prefixes=()):
    validate_manifest(manifest)
    if not paths and not prefixes: fail('Select at least one exact path or directory prefix')
    paths = list(paths); prefixes = list(prefixes)
    for value in paths + prefixes: relative_path(value)
    by_path = {entry['path']: entry for entry in manifest['files']}
    for path in paths:
        if path not in by_path: fail('Selected path not in inventory: ' + path)
    for prefix in prefixes:
        if not any(p.startswith(prefix + '/') for p in by_path): fail('No files under selected prefix: ' + prefix)
    selected = [v for p, v in by_path.items() if p in paths or any(p.startswith(x + '/') for x in prefixes)]
    return sorted(selected, key=lambda item: item['path'])


def compare(baseline, observed):
    """Compare supplied inventories; caller must ensure observation is complete."""
    validate_manifest(baseline); validate_manifest(observed)
    if baseline['project_id'] != observed['project_id']: fail('Project IDs differ')
    before = {x['path']: x for x in baseline['files']}
    after = {x['path']: x for x in observed['files']}
    result = {'added': sorted(after.keys() - before.keys()), 'missing': sorted(before.keys() - after.keys()),
              'changed_bytes': [], 'object_mapping_changed': []}
    for path in sorted(before.keys() & after.keys()):
        a, b = before[path], after[path]
        if (a['size'], a['sha256']) != (b['size'], b['sha256']): result['changed_bytes'].append(path)
        elif a['objects'] != b['objects']: result['object_mapping_changed'].append(path)
    return result


def _safe_dir(path):
    path = Path(os.path.abspath(path))
    for component in (path, *path.parents):
        if component.is_symlink(): fail('Symlinked directory or ancestor: ' + str(component))
    if not path.is_dir(): fail('Existing directory required: ' + str(path))
    return path


def _promote_noreplace(source, destination):
    try:
        libc = ctypes.CDLL(None, use_errno=True); rename = libc.renameat2
    except (AttributeError, OSError) as exc:
        raise OSError('Atomic no-replace rename is unavailable on this platform') from exc
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(destination), 1):
        code = ctypes.get_errno(); raise OSError(code, os.strerror(code), str(destination))


def materialize(manifest, payload_dir, destination, paths=(), prefixes=()):
    """Materialize requested bytes to a new path, or retain a failed private stage.

    Payload files are named by exact object ID. This is intentionally not a
    connector implementation and verifies the bytes itself, not supplied claims.
    """
    entries = select(manifest, paths, prefixes)
    payload = _safe_dir(payload_dir)
    destination = Path(os.path.abspath(destination))
    parent = _safe_dir(destination.parent)
    if destination.exists() or destination.is_symlink(): fail('Destination already exists')
    if destination == payload or destination.is_relative_to(payload): fail('Destination must be outside the payload directory')
    stage = parent / ('.selective-stage-' + uuid.uuid4().hex)
    stage.mkdir(mode=0o700)
    try:
        for item in entries:
            target = stage.joinpath(*PurePosixPath(item['path']).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            overall = hashlib.sha256(); size = 0
            with target.open('xb') as out:
                for part in item['objects']:
                    source = payload / part['file_id']
                    if not hasattr(os, 'O_NOFOLLOW'): fail('Safe no-follow open unavailable')
                    try: fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
                    except OSError as exc: raise ValueError('Missing or unsafe payload for ' + item['path']) from exc
                    with os.fdopen(fd, 'rb') as inp:
                        before = os.fstat(inp.fileno())
                        if not stat.S_ISREG(before.st_mode) or before.st_size != part['size']: fail('Unexpected payload type or size: ' + item['path'])
                        ph = hashlib.sha256(); count = 0
                        for block in iter(lambda: inp.read(BLOCK), b''):
                            count += len(block)
                            if count > part['size']: fail('Payload exceeds expected size')
                            ph.update(block); overall.update(block); out.write(block)
                        after = os.fstat(inp.fileno())
                        if (count != part['size'] or ph.hexdigest() != part['sha256'] or
                                before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns):
                            fail('Payload checksum or stability mismatch: ' + item['path'])
                        size += count
            if size != item['size'] or overall.hexdigest() != item['sha256']: fail('Reconstructed file checksum mismatch: ' + item['path'])
        _promote_noreplace(stage, destination)
    except (ValueError, OSError) as exc:
        raise ValueError('Materialization failed; retained stage ' + str(stage) + ': ' + str(exc)) from exc
    return {'destination': str(destination), 'files': [x['path'] for x in entries],
            'scope': 'selected files only; task dependencies, workflow readiness and complete backup not established'}


def hydrate(manifest, payload_dir, workspace_dir, staging_dir, paths=(), prefixes=()):
    """Add verified selected files without replacing existing local work.

    The caller must pause all writers. A failed installation retains its stage;
    already-installed verified files are reported and never rolled back.
    """
    entries = select(manifest, paths, prefixes)
    root = _safe_dir(workspace_dir); staging = _safe_dir(staging_dir); payload = _safe_dir(payload_dir)
    for other in (staging, payload):
        if other == root or other.is_relative_to(root) or root.is_relative_to(other):
            fail('Workspace must not overlap staging or payload directories')
    if 'workflow.db' in {e['path'] for e in entries}:
        for suffix in ('-wal', '-shm', '-journal'):
            sidecar = root/('workflow.db' + suffix)
            if sidecar.exists() or sidecar.is_symlink(): fail('SQLite sidecars present; inspect and pause database writers')
    temp_destination = staging / ('selective-hydrate-' + uuid.uuid4().hex)
    materialize(manifest, payload, temp_destination, paths, prefixes)
    existing = []; pending = []; installed = []
    try:
        # Preflight every destination before installing any files.
        for item in entries:
            rel = PurePosixPath(item['path']); cursor = root
            for component in rel.parts[:-1]:
                cursor = cursor/component
                if cursor.is_symlink() or (cursor.exists() and not cursor.is_dir()): fail('Unsafe workspace directory: ' + item['path'])
            target = root.joinpath(*rel.parts)
            if target.is_symlink(): fail('Symlinked workspace file: ' + item['path'])
            if target.exists():
                # Stream through the same no-follow, stability-checked routine used by capture.
                import selective_capture
                if not target.is_file() or selective_capture._hash(target) != (item['size'], item['sha256']):
                    fail('Existing local file differs; review rather than overwrite: ' + item['path'])
                existing.append(item['path'])
            else: pending.append(item['path'])
        for path in pending:
            rel = PurePosixPath(path); cursor = root
            for component in rel.parts[:-1]:
                cursor = cursor/component
                if cursor.is_symlink() or (cursor.exists() and not cursor.is_dir()): fail('Unsafe workspace directory: ' + path)
                if not cursor.exists(): cursor.mkdir()
            _promote_noreplace(temp_destination.joinpath(*rel.parts), root.joinpath(*rel.parts))
            installed.append(path)
    except (ValueError, OSError) as exc:
        raise ValueError('Hydration incomplete; retained stage ' + str(temp_destination) + '; installed=' + json.dumps(installed) + ': ' + str(exc)) from exc
    return {'workspace': str(root), 'installed': installed, 'already_present': existing,
            'retained_stage': str(temp_destination),
            'scope': 'selected files only; task dependencies, workflow readiness and complete backup not established'}


def read_json(path):
    p = Path(path)
    if p.is_symlink() or not p.is_file() or p.stat().st_size > 32 * 1024**2: fail('Invalid or oversized JSON file')
    with p.open(encoding='utf-8') as f: return json.load(f)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    v = sub.add_parser('validate'); v.add_argument('--inventory', required=True)
    p = sub.add_parser('plan'); p.add_argument('--inventory', required=True); p.add_argument('--path', action='append', default=[]); p.add_argument('--prefix', action='append', default=[])
    m = sub.add_parser('materialize'); m.add_argument('--inventory', required=True); m.add_argument('--payload-dir', required=True); m.add_argument('--destination', required=True); m.add_argument('--path', action='append', default=[]); m.add_argument('--prefix', action='append', default=[])
    h = sub.add_parser('hydrate'); h.add_argument('--inventory', required=True); h.add_argument('--payload-dir', required=True); h.add_argument('--workspace-dir', required=True); h.add_argument('--staging-dir', required=True); h.add_argument('--path', action='append', default=[]); h.add_argument('--prefix', action='append', default=[]); h.add_argument('--writers-paused', action='store_true')
    c = sub.add_parser('compare'); c.add_argument('--baseline', required=True); c.add_argument('--observed', required=True)
    a = parser.parse_args()
    try:
        if a.command == 'compare':
            result = {'differences': compare(read_json(a.baseline), read_json(a.observed)), 'note': 'Supplied inventories only; completeness and remote bytes not independently verified; no merge performed.'}
        else:
            inventory = read_json(a.inventory)
            if a.command == 'validate':
                validate_manifest(inventory); result = {'file_count': len(inventory['files']), 'note': 'Schema only; remote bytes and project completeness not verified.'}
            elif a.command == 'plan':
                items = select(inventory, a.path, a.prefix)
                result = {'files': items, 'total_bytes': sum(x['size'] for x in items), 'note': 'Explicit selection only; dependency completeness not established.'}
            elif a.command == 'materialize': result = materialize(inventory, a.payload_dir, a.destination, a.path, a.prefix)
            else:
                if not a.writers_paused: fail('Confirm all workspace writers are paused')
                result = hydrate(inventory, a.payload_dir, a.workspace_dir, a.staging_dir, a.path, a.prefix)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        print('Error: ' + str(exc), file=sys.stderr); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
