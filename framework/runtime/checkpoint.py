#!/usr/bin/env python3
"""Offline checkpoints. No Drive API, credentials, approval, or synchronization."""
import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from urllib.parse import quote

import checkpoint_config
import workflow_helper as parent
import video_workflow_candidate as video
from video_media_refs import verify_media
from video_fresh_candidate import _promote_noreplace

SCHEMA = 'arena-idea-checkpoint-v1'
MAX_FILE = 16 * 1024**3
MAX_TOTAL = 64 * 1024**3
MAX_COUNT = 100000
BLOCK = 1024 * 1024
HASH = re.compile(r'^[0-9a-f]{64}$')


def fail(message):
    raise ValueError(message)


def relpath(value):
    if (not isinstance(value, str) or not value or len(value) > 1024 or '\\' in value
            or any(ord(c) < 32 for c in value) or ':' in value):
        fail('Unsafe path')
    p = PurePosixPath(value)
    if p.is_absolute() or p.as_posix() != value or any(x in ('', '.', '..') for x in value.split('/')):
        fail('Unsafe or non-normalized path: ' + value)
    return p


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda: f.read(BLOCK), b''):
            h.update(b)
    return h.hexdigest()


def record(path, name):
    return {'name': name, 'size': path.stat().st_size, 'sha256': digest(path)}


def json_write(path, data):
    path.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + '\n', encoding='utf-8')


def json_read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 32 * 1024**2:
        fail('Missing, unsafe or oversized JSON: ' + str(path))
    with path.open(encoding='utf-8') as f:
        return json.load(f)


def version():
    root = Path(__file__).resolve().parents[2]
    try:
        result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True, text=True, timeout=5, check=True)
        commit = result.stdout.strip()
        return commit if re.fullmatch(r'[0-9a-f]{40,64}', commit) else 'unknown'
    except (OSError, subprocess.SubprocessError):
        return 'unknown'


def scan(root):
    """Inventory every regular file and directory, without following links."""
    result = []
    total = 0
    collisions = set()
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in sorted(dirs + files):
            path = Path(directory) / name
            rel = path.relative_to(root).as_posix()
            relpath(rel)
            key = rel.casefold()
            if key in collisions: fail('Case-insensitive path collision: ' + rel)
            collisions.add(key)
            mode = path.lstat().st_mode
            if name.lower() in ('.env', 'credentials.json', 'token.json', 'client_secret.json') or name.lower().endswith(('.pem', '.key', '.p12', '.pfx')):
                fail('Potential credential file requires removal from checkpoint scope: ' + rel)
            if stat.S_ISDIR(mode):
                result.append({'path': rel, 'type': 'directory'})
            elif stat.S_ISREG(mode):
                size = path.stat().st_size
                if size > MAX_FILE: fail('File exceeds limit: ' + rel)
                total += size
                result.append({'path': rel, 'type': 'file', 'size': size, 'sha256': digest(path)})
            else:
                fail('Links and special files are not supported: ' + rel)
            if len(result) > MAX_COUNT or total > MAX_TOTAL: fail('Checkpoint size or member limit exceeded')
    return sorted(result, key=lambda x: x['path'])


def validate_idea(root):
    """Read-only validation of pins, all recorded snapshots and media references."""
    db = root / 'workflow.db'
    if db.is_symlink() or not db.is_file(): fail('Missing workflow.db')
    con = sqlite3.connect('file:' + quote(str(db.resolve()), safe='/') + '?mode=ro', uri=True)
    con.row_factory = sqlite3.Row
    try:
        con.execute('PRAGMA query_only=ON')
        if [r[0] for r in con.execute('PRAGMA integrity_check')] != ['ok']: fail('SQLite integrity check failed')
        if con.execute('PRAGMA foreign_key_check').fetchone(): fail('SQLite foreign key check failed')
        runs = con.execute('SELECT run_id FROM helper_runs').fetchall()
        if len(runs) != 1: fail('Expected exactly one parent workflow run')
        parent.IDEA_ROOT = parent.SNAP_ROOT = parent.OUTPUT_ROOT = root
        row, graph = parent.get_run(con, runs[0][0])
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        for table in ('helper_submissions', 'video_submissions'):
            if table not in tables: continue
            for sub in con.execute('SELECT snapshot_path, sha256 FROM ' + table):
                rel = relpath(sub['snapshot_path'])
                p = root.joinpath(*rel.parts)
                if p.is_symlink() or not p.is_file() or digest(p) != sub['sha256']:
                    fail('Missing or changed snapshot: ' + str(rel))
        if 'video_meta' in tables:
            video.check_pin(root, con)
            for item in con.execute('SELECT relative_path, reference_json FROM video_media'):
                ref = json.loads(item['reference_json'])
                if ref.get('relative_path') != item['relative_path']: fail('Media path mismatch')
                verify_media(root, ref)
        return {'run_id': runs[0][0], 'graph_version': row['graph_version'],
                'graph_sha256': row['graph_sha256'], 'video': 'video_meta' in tables}
    finally:
        con.close()


def discard_validation_sidecars(root):
    # Only call for a private copied/extracted tree, never the source project.
    # A read-only SQLite connection may create transient WAL/shared memory.
    wal = root / 'workflow.db-wal'
    journal = root / 'workflow.db-journal'
    for p in (wal, journal):
        if p.exists() and (p.is_symlink() or p.stat().st_size != 0):
            fail('Unexpected nonempty SQLite sidecar during validation')
    for p in (wal, root / 'workflow.db-shm', journal):
        if p.exists(): p.unlink()


def prepare(idea, staging, part_size):
    idea = Path(idea)
    if idea.is_symlink() or not idea.is_dir(): fail('Idea must be an existing non-symlink directory')
    idea = idea.resolve()
    staging = Path(staging).resolve()
    if staging == idea or staging.is_relative_to(idea): fail('Staging must be outside the idea')
    if part_size < 1 or part_size > MAX_TOTAL: fail('Invalid part size')
    staging.mkdir(parents=True, exist_ok=True)
    cid = str(uuid.uuid4())
    output = staging / cid
    output.mkdir()
    try:
        with tempfile.TemporaryDirectory(prefix='capture-', dir=staging) as tmp:
            copy = Path(tmp) / 'idea'; copy.mkdir()
            # Paused writers are essential: backup alone cannot coordinate the file tree.
            initial = scan(idea)
            for entry in initial:
                rel = entry['path']; source = idea / rel; target = copy / rel
                if rel in ('workflow.db-wal', 'workflow.db-shm', 'workflow.db-journal'):
                    continue
                if entry['type'] == 'directory': target.mkdir(parents=True, exist_ok=True)
                elif rel != 'workflow.db':
                    target.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(source, target)
            src = sqlite3.connect('file:' + quote(str(idea / 'workflow.db'), safe='/') + '?mode=ro', uri=True)
            dst = sqlite3.connect(copy / 'workflow.db')
            try: src.backup(dst)
            finally: dst.close(); src.close()
            # SQLite readers themselves mutate shared-memory lock bytes. WAL and all
            # persistent project files must still match across the capture.
            stable = lambda entries: [x for x in entries if x['path'] != 'workflow.db-shm']
            if stable(scan(idea)) != stable(initial): fail('Idea changed during capture; stop all writers and retry')
            identity = validate_idea(copy)
            discard_validation_sidecars(copy)
            inventory = {'schema': SCHEMA + '/inventory', 'checkpoint_id': cid,
                         'created_at': datetime.now(timezone.utc).isoformat(),
                         'idea_name': idea.name, 'identity': identity,
                         'framework_commit': version(), 'entries': scan(copy),
                         'exclusions': ['SQLite transient workflow.db-wal, workflow.db-shm, workflow.db-journal (database captured via backup API)',
                                        'All files outside idea folder, including external research cache and cleanup/audit receipts'],
                         'historical_media_gaps': [],
                         'validation_results': ['SQLite integrity and foreign keys checked', 'Pinned workflow and recorded snapshots checked', 'All recorded video media references checked'],
                         'limitations': ['All referenced media must exist; historical deletion gaps are not supported in v1.',
                                         'Writers must be paused; validation is not proof of approval or external backup.',
                                         'Framework commit records HEAD only and does not identify uncommitted changes.',
                                         'User-authored absolute paths may not be portable.']}
            json_write(output / 'inventory.json', inventory)
            archive = Path(tmp) / 'archive.tar'
            with tarfile.open(archive, 'w', format=tarfile.PAX_FORMAT) as tar:
                for entry in inventory['entries']:
                    tar.add(copy / entry['path'], arcname=entry['path'], recursive=False)
            parts = []
            if (archive.stat().st_size + part_size - 1) // part_size > MAX_COUNT: fail('Part count exceeds limit')
            with archive.open('rb') as src:
                index = 0
                while True:
                    chunk = src.read(min(part_size, BLOCK))
                    if not chunk: break
                    part = output / ('archive.part%05d' % index)
                    remaining = part_size
                    with part.open('xb') as dest:
                        while chunk:
                            dest.write(chunk); remaining -= len(chunk)
                            if not remaining: break
                            chunk = src.read(min(remaining, BLOCK))
                    parts.append(record(part, part.name)); index += 1
            manifest = {'schema': SCHEMA + '/transport', 'checkpoint_id': cid,
                        'inventory': record(output / 'inventory.json', 'inventory.json'), 'parts': parts}
            json_write(output / 'manifest.json', manifest)
        verify(output)
        return output
    except BaseException:
        shutil.rmtree(output, ignore_errors=True)
        raise


def checked_file(root, info, expected_name=None):
    if not isinstance(info, dict) or set(info) != {'name', 'size', 'sha256'}: fail('Invalid file record')
    name = info['name']; relpath(name)
    if '/' in name or (expected_name is not None and name != expected_name): fail('Invalid object name')
    if type(info['size']) is not int or not 0 <= info['size'] <= MAX_TOTAL or not isinstance(info['sha256'], str) or not HASH.fullmatch(info['sha256']): fail('Invalid size or hash')
    p = root / name
    if p.is_symlink() or not p.is_file() or p.stat().st_size != info['size'] or digest(p) != info['sha256']: fail('Object missing or corrupted: ' + name)
    return p


def inspect_tar_headers(stream):
    """Bound tar extension allocation before the standard parser reads it."""
    stream.seek(0, os.SEEK_END); length = stream.tell(); stream.seek(0)
    count = 0
    while stream.tell() < length:
        header = stream.read(512)
        if len(header) != 512: fail('Truncated tar header')
        if not any(header):
            while True:
                chunk = stream.read(BLOCK)
                if not chunk: break
                if any(chunk): fail('Unexpected data after tar end')
            stream.seek(0); return
        info = tarfile.TarInfo.frombuf(header, 'utf-8', 'surrogateescape')
        count += 1
        if count > MAX_COUNT * 3: fail('Too many tar headers')
        if info.size < 0 or info.size > MAX_FILE: fail('Tar header size exceeds limit')
        if info.type in (tarfile.XHDTYPE, tarfile.XGLTYPE, tarfile.GNUTYPE_LONGNAME, tarfile.GNUTYPE_LONGLINK) and info.size > 16384:
            fail('Tar extension exceeds limit')
        offset = (info.size + 511) // 512 * 512
        if stream.tell() + offset > length: fail('Truncated tar member')
        stream.seek(offset, os.SEEK_CUR)
    fail('Tar end marker missing')


def extract_checked(root, target):
    manifest = json_read(root / 'manifest.json')
    if not isinstance(manifest, dict) or set(manifest) != {'schema', 'checkpoint_id', 'inventory', 'parts'} or manifest['schema'] != SCHEMA + '/transport': fail('Unsupported transport manifest')
    cid = manifest['checkpoint_id']
    try:
        if str(uuid.UUID(cid)) != cid: fail('Invalid checkpoint ID')
    except (ValueError, TypeError, AttributeError): fail('Invalid checkpoint ID')
    inv = json_read(checked_file(root, manifest['inventory'], 'inventory.json'))
    if (not isinstance(inv, dict) or set(inv) != {'schema', 'checkpoint_id', 'created_at', 'idea_name', 'identity', 'framework_commit', 'entries', 'exclusions', 'historical_media_gaps', 'validation_results', 'limitations'}
            or inv.get('schema') != SCHEMA + '/inventory' or inv.get('checkpoint_id') != cid): fail('Invalid inventory schema or ID')
    if (not isinstance(inv['idea_name'], str) or not inv['idea_name'] or '/' in inv['idea_name']
            or not isinstance(inv['created_at'], str) or not isinstance(inv['identity'], dict)
            or not isinstance(inv['framework_commit'], str)
            or any(not isinstance(inv[x], list) or not all(isinstance(v, str) for v in inv[x]) for x in ('exclusions', 'validation_results', 'limitations'))
            or inv['historical_media_gaps'] != []): fail('Invalid inventory metadata or unsupported historical gaps')
    parts = manifest['parts']
    if not isinstance(parts, list) or not parts or len(parts) > MAX_COUNT: fail('Invalid parts')
    paths = [checked_file(root, x, 'archive.part%05d' % i) for i, x in enumerate(parts)]
    if {p.name for p in root.glob('archive.part*')} != {p.name for p in paths}: fail('Unexpected archive part')
    if sum(p.stat().st_size for p in paths) > MAX_TOTAL + MAX_COUNT * 4096: fail('Archive exceeds limit')
    entries = inv.get('entries')
    if not isinstance(entries, list) or len(entries) > MAX_COUNT: fail('Invalid inventory entries')
    expected = {}; folded = set(); total = 0
    for e in entries:
        if not isinstance(e, dict): fail('Invalid inventory entry')
        name = e.get('path'); relpath(name)
        if name in ('workflow.db-wal', 'workflow.db-shm', 'workflow.db-journal'): fail('SQLite sidecars are not supported in the inventory')
        if name.casefold() in folded: fail('Duplicate or colliding inventory path')
        folded.add(name.casefold()); expected[name] = e
        if e.get('type') == 'directory' and set(e) == {'path', 'type'}: continue
        if e.get('type') != 'file' or set(e) != {'path', 'type', 'size', 'sha256'} or type(e['size']) is not int or not 0 <= e['size'] <= MAX_FILE or not isinstance(e['sha256'], str) or not HASH.fullmatch(e['sha256']): fail('Invalid file inventory')
        total += e['size']
    if total > MAX_TOTAL: fail('Expansion exceeds limit')
    for name in expected:
        for p in PurePosixPath(name).parents:
            if str(p) != '.' and (str(p) not in expected or expected[str(p)]['type'] != 'directory'): fail('Missing or conflicting parent directory')
    with tempfile.TemporaryFile() as archive:
        for p in paths:
            with p.open('rb') as part: shutil.copyfileobj(part, archive, BLOCK)
        inspect_tar_headers(archive); seen = set()
        with tarfile.open(fileobj=archive, mode='r:') as tar:
            for member in tar:
                name = member.name.rstrip('/') if member.isdir() else member.name
                relpath(name)
                if name in seen or name not in expected: fail('Duplicate or unexpected archive member: ' + name)
                seen.add(name); e = expected[name]; dest = target / name
                if member.issparse() or any(k.startswith('GNU.sparse') for k in member.pax_headers): fail('Sparse archive members are unsupported')
                if member.isdir() and e['type'] == 'directory':
                    dest.mkdir(parents=True, exist_ok=True)
                elif member.isfile() and e['type'] == 'file' and member.size == e['size']:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    source = tar.extractfile(member)
                    if source is None: fail('Missing archive content')
                    h = hashlib.sha256(); size = 0
                    with source, dest.open('xb') as out:
                        while True:
                            b = source.read(BLOCK)
                            if not b: break
                            size += len(b)
                            if size > e['size']: fail('Member exceeds declared size')
                            h.update(b); out.write(b)
                    if size != e['size'] or h.hexdigest() != e['sha256']: fail('Member content mismatch: ' + name)
                else: fail('Unsafe or mismatched archive member: ' + name)
        if seen != set(expected): fail('Missing archive members')
    identity = validate_idea(target)
    discard_validation_sidecars(target)
    if identity != inv.get('identity'): fail('Workflow identity mismatch')
    return {'checkpoint_id': cid, 'identity': identity, 'files_and_directories_verified': len(seen),
            'parts_verified': len(parts), 'historical_media_gaps': inv.get('historical_media_gaps'),
            'limitations': inv.get('limitations')}


def verify(checkpoint):
    root = Path(checkpoint).resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix='checkpoint-verify-') as tmp:
        return extract_checked(root, Path(tmp))


def restore(checkpoint, destination):
    dest = Path(destination).absolute()
    if dest.exists() or dest.is_symlink(): fail('Destination already exists; refusing to overwrite')
    if not dest.parent.is_dir() or dest.parent.is_symlink(): fail('Destination parent must exist and not be a symlink')
    stage = Path(tempfile.mkdtemp(prefix='.checkpoint-restore-', dir=dest.parent))
    try:
        result = extract_checked(Path(checkpoint).resolve(strict=True), stage)
        _promote_noreplace(stage, dest)
        result['idea_dir'] = str(dest)
        return result
    finally:
        if stage.exists(): shutil.rmtree(stage)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare'); p.add_argument('--idea-dir', required=True); p.add_argument('--staging-dir'); p.add_argument('--part-size', type=int, default=90 * 1024**2); p.add_argument('--writers-paused', action='store_true', required=True)
    p = sub.add_parser('verify'); p.add_argument('--checkpoint-dir', required=True)
    p = sub.add_parser('restore'); p.add_argument('--checkpoint-dir', required=True); p.add_argument('--destination', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'prepare':
            settings = checkpoint_config.load(Path(__file__).resolve().parents[2])
            result = {'checkpoint_dir': str(prepare(args.idea_dir, args.staging_dir or settings['temporary_staging_directory'], args.part_size))}
        elif args.command == 'verify': result = verify(args.checkpoint_dir)
        else: result = restore(args.checkpoint_dir, args.destination)
        print(json.dumps(result, indent=2))
    except (ValueError, OSError, sqlite3.Error, tarfile.TarError, json.JSONDecodeError) as exc:
        print('Checkpoint failed: ' + str(exc), file=sys.stderr); return 1
    return 0


if __name__ == '__main__': sys.exit(main())
