"""Experimental local video bundle snapshot storage, not an adoption or workflow tool.

This component is used only on disposable fixtures until integrated with the
approved extension. It records byte-exact bundles but never records approvals,
authorizations, leader decisions, external actions, or video step transitions.
SQLite and the filesystem do not form a native atomic transaction: interrupted
copies remain as explicit pending records, and recovery never deletes files.
"""
import hashlib
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from video_bundle_checks import validate_bundle, _open_contained, _strict_path

ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
SCHEMA_VERSION = 'snapshot-prototype-v1'


class SnapshotInterrupted(RuntimeError):
    def __init__(self, operation_id, cause):
        super().__init__('Snapshot interrupted; inspect pending operation ' + operation_id + ': ' + str(cause))
        self.operation_id = operation_id


def _now():
    return datetime.now(timezone.utc).isoformat()


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _check_id(value):
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise ValueError('Invalid video or step ID.')
    return value


def _ensure_safe_root(root):
    p = Path(root)
    if p.is_symlink() or not p.is_dir():
        raise ValueError('Existing non-symlink idea directory required.')
    return p.resolve(strict=True)


def _below(root, path):
    p = Path(path)
    if p.is_absolute():
        raise ValueError('Snapshot paths must be relative.')
    if not p.parts or '..' in p.parts or '.' in p.parts:
        raise ValueError('Unsafe snapshot path.')
    current = root
    for part in p.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Symlink in snapshot path.')
    if not current.resolve().is_relative_to(root):
        raise ValueError('Snapshot path escapes idea root.')
    return current


def connect_fixture(db_path):
    """Open a caller-supplied SQLite file; never used for implicit adoption."""
    con = sqlite3.connect(db_path, isolation_level=None, timeout=5)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    if con.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
        con.close()
        raise ValueError('SQLite foreign keys must be enabled.')
    return con


def init_fixture_schema(con):
    """Create a prototype schema in an isolated database, not an idea database."""
    if con.in_transaction:
        raise ValueError('Cannot initialize inside another transaction.')
    # Explicit marker makes existing/unrecognized schemas fail closed.
    existing = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()
    if existing:
        raise ValueError('Prototype initialization requires an empty fixture database; refusing to modify existing tables.')
    con.executescript('''
    BEGIN IMMEDIATE;
    CREATE TABLE video_snapshot_meta (schema_version TEXT NOT NULL);
    INSERT INTO video_snapshot_meta(schema_version) VALUES ('snapshot-prototype-v1');
    CREATE TABLE video_snapshot_pending (
      operation_id TEXT PRIMARY KEY, video_id TEXT NOT NULL, step_id TEXT NOT NULL,
      version INTEGER NOT NULL, manifest BLOB NOT NULL, manifest_sha256 TEXT NOT NULL,
      staging_path TEXT NOT NULL UNIQUE, final_path TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL,
      UNIQUE(video_id, step_id, version));
    CREATE TABLE video_snapshot_submissions (
      id INTEGER PRIMARY KEY, operation_id TEXT NOT NULL UNIQUE, video_id TEXT NOT NULL,
      step_id TEXT NOT NULL, version INTEGER NOT NULL, snapshot_path TEXT NOT NULL UNIQUE,
      manifest_sha256 TEXT NOT NULL, created_at TEXT NOT NULL,
      UNIQUE(video_id, step_id, version));
    CREATE TABLE video_snapshot_items (
      submission_id INTEGER NOT NULL REFERENCES video_snapshot_submissions(id),
      path TEXT NOT NULL, sha256 TEXT NOT NULL, size INTEGER NOT NULL, media_type TEXT NOT NULL,
      PRIMARY KEY(submission_id,path));
    COMMIT;
    ''')


def _check_schema(con):
    if con.in_transaction:
        raise ValueError('Snapshot API requires no active caller transaction.')
    if con.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
        raise ValueError('SQLite foreign keys must be enabled.')
    try:
        rows = con.execute('SELECT schema_version FROM video_snapshot_meta').fetchall()
    except sqlite3.Error as exc:
        raise ValueError('Missing prototype snapshot schema.') from exc
    if len(rows) != 1 or rows[0][0] != SCHEMA_VERSION:
        raise ValueError('Unsupported snapshot schema.')


def _write_new(path, data):
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, 'wb') as dest:
        dest.write(data)
        dest.flush()
        os.fsync(dest.fileno())


def _copy_exact(src_root, rel, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(destination, flags, 0o600)
    try:
        with os.fdopen(fd, 'wb') as dst:
            with _open_contained(src_root, rel) as src:
                for block in iter(lambda: src.read(1024 * 1024), b''):
                    dst.write(block)
            dst.flush()
            os.fsync(dst.fileno())
    except Exception:
        # Do not delete partial artifacts: the pending operation explains them.
        raise


def _sync_directory(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_DIRECTORY', 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _reserve(con, video_id, step_id, manifest_bytes):
    _check_schema(con); _check_id(video_id); _check_id(step_id)
    op = uuid.uuid4().hex
    base = Path('snapshots/video') / video_id / step_id
    con.execute('BEGIN IMMEDIATE')
    try:
        version = con.execute('''SELECT COALESCE(MAX(version),0)+1 FROM (
          SELECT version FROM video_snapshot_submissions WHERE video_id=? AND step_id=?
          UNION ALL SELECT version FROM video_snapshot_pending WHERE video_id=? AND step_id=?)''',
          (video_id, step_id, video_id, step_id)).fetchone()[0]
        staging = (base / ('.pending-' + op)).as_posix()
        final = (base / ('v' + str(version) + '-' + op)).as_posix()
        con.execute('''INSERT INTO video_snapshot_pending(operation_id,video_id,step_id,version,
          manifest,manifest_sha256,staging_path,final_path,created_at) VALUES (?,?,?,?,?,?,?,?,?)''',
          (op, video_id, step_id, version, manifest_bytes, _sha(manifest_bytes), staging, final, _now()))
        con.commit()
    except Exception:
        con.rollback(); raise
    return op


def _finalize(con, root, op):
    """Verify an already-renamed complete snapshot and record it, never approve it."""
    _check_schema(con)
    con.execute('BEGIN IMMEDIATE')
    try:
        p = con.execute('SELECT * FROM video_snapshot_pending WHERE operation_id=?', (op,)).fetchone()
        if not p:
            raise ValueError('Unknown or already-finalized pending operation.')
        final = _below(root, p['final_path'])
        stage = _below(root, p['staging_path'])
        if stage.exists():
            raise ValueError('Both staging and final paths exist; manual inspection required.')
        manifest_path = _below(root, str(Path(p['final_path']) / 'manifest.json'))
        if not final.is_dir() or not manifest_path.is_file():
            raise ValueError('Final snapshot and manifest are not present.')
        stored = manifest_path.read_bytes()
        if _sha(stored) != p['manifest_sha256'] or stored != p['manifest']:
            raise ValueError('Snapshot manifest changed or mismatched.')
        payload = _below(root, str(Path(p['final_path']) / 'files'))
        parsed = validate_bundle(payload, stored)
        cur = con.execute('''INSERT INTO video_snapshot_submissions
          (operation_id,video_id,step_id,version,snapshot_path,manifest_sha256,created_at)
          VALUES (?,?,?,?,?,?,?)''',
          (op, p['video_id'], p['step_id'], p['version'], p['final_path'], p['manifest_sha256'], _now()))
        for item in parsed['files']:
            con.execute('INSERT INTO video_snapshot_items VALUES (?,?,?,?,?)',
                        (cur.lastrowid,item['path'],item['sha256'],item['size'],item['media_type']))
        con.execute('DELETE FROM video_snapshot_pending WHERE operation_id=?', (op,))
        con.commit()
        return {'submission_id':cur.lastrowid,'version':p['version'],'snapshot_path':p['final_path'],
                'manifest_sha256':p['manifest_sha256'],'approved':False}
    except Exception:
        con.rollback(); raise


def snapshot_bundle(con, idea_root, video_id, step_id, source_root, manifest_bytes):
    """Reserve, copy, verify, rename and record an exact bundle; never approve it.

    Failures after reservation leave a pending row and any partial files for
    inspection. This prototype only operates on caller-created fixture databases.
    """
    root = _ensure_safe_root(idea_root)
    src = Path(source_root)
    if src.is_symlink() or not src.is_dir():
        raise ValueError('Source bundle must be an existing non-symlink directory.')
    src = src.resolve(strict=True)
    if not src.is_relative_to(root):
        raise ValueError('Source bundle must be within the idea root.')
    parsed = validate_bundle(src, manifest_bytes)
    op = _reserve(con, video_id, step_id, manifest_bytes)
    try:
        pending = con.execute('SELECT * FROM video_snapshot_pending WHERE operation_id=?',(op,)).fetchone()
        stage = _below(root, pending['staging_path'])
        final = _below(root, pending['final_path'])
        stage.parent.mkdir(parents=True, exist_ok=True)
        # Re-check containment and symlinks after creating parents.
        stage = _below(root, pending['staging_path']); final = _below(root, pending['final_path'])
        if final.exists() or stage.exists():
            raise ValueError('Snapshot destination already exists.')
        stage.mkdir(mode=0o700)
        payload = stage/'files'; payload.mkdir(mode=0o700)
        _write_new(stage/'manifest.json', manifest_bytes)
        for item in parsed['files']:
            rel = _strict_path(item['path'])
            _copy_exact(src, rel, payload.joinpath(*rel.parts))
        validate_bundle(payload, manifest_bytes)
        for directory, _, _ in os.walk(payload, topdown=False, followlinks=False):
            _sync_directory(Path(directory))
        _sync_directory(stage)
        # Destination names contain fresh UUIDs. This remains a prototype and is
        # not a security boundary against malicious concurrent filesystem actors.
        if final.exists():
            raise ValueError('Snapshot destination collision.')
        os.rename(stage, final); _sync_directory(final.parent)
        return _finalize(con, root, op)
    except Exception as exc:
        raise SnapshotInterrupted(op, exc) from exc


def pending_operations(con, idea_root):
    """Report pending operations without changing database or filesystem."""
    _check_schema(con); root = _ensure_safe_root(idea_root)
    result = []
    for row in con.execute('SELECT * FROM video_snapshot_pending ORDER BY created_at,operation_id'):
        stage = _below(root,row['staging_path']); final = _below(root,row['final_path'])
        state = 'final_present' if final.exists() else ('partial_staging' if stage.exists() else 'not_copied')
        result.append({'operation_id':row['operation_id'],'video_id':row['video_id'],
                       'step_id':row['step_id'],'version':row['version'],'state':state})
    return result


def recover_finalized_copy(con, idea_root, operation_id):
    """Complete a pending DB record only if the renamed bundle fully verifies.

    This does not approve it, delete partial files, or infer any human decision.
    Partial staging copies require manual inspection and a future reviewed policy.
    """
    _check_schema(con)
    if not re.fullmatch(r'[0-9a-f]{32}', operation_id or ''):
        raise ValueError('Invalid operation ID.')
    return _finalize(con, _ensure_safe_root(idea_root), operation_id)
