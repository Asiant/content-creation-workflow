#!/usr/bin/env python3
"""Experimental local capture of explicitly selected files; no Drive calls.

This is not an end-to-end save, a complete backup, or an approval. Writers must
be paused externally. Failed stages are retained for inspection.
"""
import argparse
import hashlib
import json
import os
import sqlite3
import stat
import sys
import uuid
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import selective_workspace as workspace

SCHEMA = 'arena-selective-workspace-v1/capture'


def _source(root, relative):
    workspace.relative_path(relative)
    path = root
    for component in PurePosixPath(relative).parts:
        path = path / component
        if path.is_symlink(): workspace.fail('Symlinked input: ' + relative)
    if not path.is_file(): workspace.fail('Missing selected input: ' + relative)
    return path


def _fingerprint(path):
    if path.is_symlink(): workspace.fail('Symlinked SQLite input or sidecar')
    try:
        st = path.stat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode): workspace.fail('SQLite input or sidecar is not a file')
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns)


def _hash(path):
    if not hasattr(os, 'O_NOFOLLOW'): workspace.fail('Safe no-follow open unavailable')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
    h = hashlib.sha256(); size = 0
    with os.fdopen(fd, 'rb') as f:
        before = os.fstat(f.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > workspace.MAX_FILE: workspace.fail('Invalid selected file')
        for block in iter(lambda: f.read(workspace.BLOCK), b''):
            size += len(block)
            if size > workspace.MAX_FILE: workspace.fail('Selected file exceeds size limit')
            h.update(block)
        after = os.fstat(f.fileno())
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or size != before.st_size:
            workspace.fail('Selected file changed while hashing')
    return size, h.hexdigest()


def _copy_stable(source, target, relative):
    if not hasattr(os, 'O_NOFOLLOW'): workspace.fail('Safe no-follow open unavailable')
    fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as src, target.open('xb') as dst:
        before = os.fstat(src.fileno())
        if not stat.S_ISREG(before.st_mode) or before.st_size > workspace.MAX_FILE: workspace.fail('Invalid source: ' + relative)
        h = hashlib.sha256(); size = 0
        for block in iter(lambda: src.read(workspace.BLOCK), b''):
            size += len(block)
            if size > workspace.MAX_FILE: workspace.fail('Selected file exceeds size limit')
            h.update(block); dst.write(block)
        after = os.fstat(src.fileno())
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns) or size != before.st_size:
            workspace.fail('Source changed during capture: ' + relative)
    return size, h.hexdigest()


def _backup_db(root, source, target):
    tracked = [source, root/'workflow.db-wal', root/'workflow.db-journal']
    before = [_fingerprint(p) for p in tracked]
    if before[0] is None: workspace.fail('Missing workflow.db')
    if before[2] and before[2][2]: workspace.fail('Nonempty rollback journal requires manual inspection')
    src = sqlite3.connect('file:' + quote(str(source), safe='/') + '?mode=ro', uri=True, timeout=5)
    dst = sqlite3.connect(target, timeout=5)
    try:
        src.backup(dst)
        if dst.execute('PRAGMA integrity_check').fetchall() != [('ok',)]: workspace.fail('SQLite backup integrity check failed')
        if dst.execute('PRAGMA foreign_key_check').fetchone(): workspace.fail('SQLite backup foreign key check failed')
    finally:
        dst.close(); src.close()
    if [_fingerprint(p) for p in tracked] != before: workspace.fail('Database or WAL changed during capture')
    return _hash(target)


def capture(manifest, idea_dir, staging_dir, paths, writers_paused=False):
    workspace.validate_manifest(manifest)
    if writers_paused is not True: workspace.fail('Confirm all writers are paused')
    if not isinstance(paths, list) or not paths: workspace.fail('Select explicit files to capture')
    for path in paths: workspace.relative_path(path)
    if len(paths) != len(set(paths)): workspace.fail('Duplicate selected path')
    root = workspace._safe_dir(idea_dir); staging = workspace._safe_dir(staging_dir)
    if staging == root or staging.is_relative_to(root) or root.is_relative_to(staging):
        workspace.fail('Staging and idea must be separate, non-overlapping directories')
    before = {x['path']: x for x in manifest['files']}
    selected = sorted(paths)
    for path in selected:
        workspace.relative_path(path)
        name = PurePosixPath(path).name.lower()
        if name in ('.env', 'credentials.json', 'token.json', 'client_secret.json') or name.endswith(('.pem', '.key', '.p12', '.pfx')):
            workspace.fail('Potential credential file must not be captured: ' + path)
    # Validate selected paths as one logical tree, including new entries.
    combined = list(before.values())
    known = set(before)
    empty_hash = hashlib.sha256(b'').hexdigest()
    for path in selected:
        if path not in known:
            combined.append({'path': path, 'size': 0, 'sha256': empty_hash,
                             'objects': [{'file_id': 'capture-' + uuid.uuid4().hex, 'size': 0, 'sha256': empty_hash}]})
    workspace.validate_manifest(dict(manifest, files=combined))
    stage = staging / ('selective-capture-' + uuid.uuid4().hex); stage.mkdir(mode=0o700)
    entries = []; total = 0
    try:
        for relative in selected:
            source = _source(root, relative)
            target = stage/'files'/relative; target.parent.mkdir(parents=True, exist_ok=True)
            if relative == 'workflow.db': size, digest = _backup_db(root, source, target)
            else: size, digest = _copy_stable(source, target, relative)
            total += size
            if total > workspace.MAX_TOTAL: workspace.fail('Capture exceeds size limit')
            original = before.get(relative)
            changed = original is None or (original['size'], original['sha256']) != (size, digest)
            if changed and original and (relative.startswith('snapshots/') or relative.startswith('graph/') or relative.startswith('video-graph/')):
                workspace.fail('Existing snapshot or pinned graph changed; manual review required: ' + relative)
            entries.append({'path': relative, 'size': size, 'sha256': digest,
                            'change': 'new' if original is None else ('changed' if changed else 'unchanged')})
        record = {'schema': SCHEMA, 'project_id': manifest['project_id'], 'baseline_generation': manifest['generation'],
                  'framework_commit': manifest['framework_commit'], 'files': entries,
                  'limitations': ['Explicit selected files only; no implicit deletions or complete-project check.',
                                  'Writers are externally paused; this is not a remote save or approval.',
                                  'Workflow validity, dependencies and Drive objects are not checked.']}
        with (stage/'capture.json').open('x', encoding='utf-8') as f: json.dump(record, f, indent=2); f.write('\n')
        return {'stage': str(stage), 'record': record}
    except (OSError, sqlite3.Error, ValueError) as exc:
        raise ValueError('Capture failed; retained stage ' + str(stage) + ': ' + str(exc)) from exc


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--inventory', required=True); p.add_argument('--idea-dir', required=True)
    p.add_argument('--staging-dir', required=True); p.add_argument('--path', action='append', required=True)
    p.add_argument('--writers-paused', action='store_true')
    a = p.parse_args()
    try:
        print(json.dumps(capture(workspace.read_json(a.inventory), a.idea_dir, a.staging_dir, a.path, a.writers_paused), indent=2))
    except (ValueError, OSError, sqlite3.Error, json.JSONDecodeError) as exc:
        print('Error: ' + str(exc), file=sys.stderr); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
