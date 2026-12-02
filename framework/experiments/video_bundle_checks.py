"""Validate candidate video artifact bundles without mutating the filesystem.

This module does not create snapshots, grant approvals, or implement video stages.
Manifest paths are relative to the supplied bundle root, not workspace URLs.
"""
import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

MAX_FILES = 2000
MAX_MANIFEST_BYTES = 1024 * 1024
DEFAULT_MAX_BUNDLE_BYTES = 512 * 1024 * 1024
HASH = re.compile(r'^[0-9a-f]{64}$')


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key: ' + key)
        result[key] = value
    return result


def _strict_path(value):
    if not isinstance(value, str) or not value or len(value) > 1024 or '\\' in value or '\x00' in value:
        raise ValueError('Invalid bundle path.')
    p = PurePosixPath(value)
    if p.is_absolute() or not p.parts or any(part in ('.', '..') for part in value.split('/')):
        raise ValueError('Bundle path must be a normalized relative path.')
    if p.as_posix() != value or any(ord(ch) < 32 for ch in value):
        raise ValueError('Bundle path must be normalized and contain no control characters.')
    return p


def _open_contained(root, rel):
    # Reject symlink components, not just resolved escapes. A checked file is
    # opened without following its final symlink where the OS supports it.
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError('Symlinks are not allowed in bundles.')
    resolved = current.resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file():
        raise ValueError('Bundle file is missing or outside its root.')
    fd = os.open(resolved, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
    f = os.fdopen(fd, 'rb')
    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
        f.close()
        raise ValueError('Bundle item must be a regular file.')
    return f


def validate_bundle(root, manifest_bytes, max_total_bytes=DEFAULT_MAX_BUNDLE_BYTES):
    """Validate a manifest and every referenced local file; return parsed manifest.

    Required format: {"version": 1, "files": [{"path": "...", "size": 123,
    "sha256": "...", "media_type": "..."}]}. Exact JSON and payload bytes are
    not copied; a future snapshot implementation must perform its own atomic copy,
    re-validation and provenance recording. Validation alone grants no approval.
    """
    if not isinstance(manifest_bytes, bytes) or not 0 < len(manifest_bytes) <= MAX_MANIFEST_BYTES:
        raise ValueError('Manifest must be nonempty UTF-8 JSON within the size limit.')
    if not isinstance(max_total_bytes, int) or isinstance(max_total_bytes, bool) or max_total_bytes <= 0:
        raise ValueError('Invalid total byte limit.')
    try:
        manifest = json.loads(manifest_bytes.decode('utf-8'), object_pairs_hook=_unique_pairs)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError('Invalid UTF-8 JSON manifest.') from exc
    if not isinstance(manifest, dict) or set(manifest) != {'version','files'} or type(manifest['version']) is not int or manifest['version'] != 1:
        raise ValueError('Unsupported bundle manifest.')
    files = manifest['files']
    if not isinstance(files, list) or not 1 <= len(files) <= MAX_FILES:
        raise ValueError('Bundle must contain 1 to 2000 files.')
    root_path = Path(root)
    if root_path.is_symlink():
        raise ValueError('Bundle root must not be a symlink.')
    root_path = root_path.resolve(strict=True)
    if not root_path.is_dir():
        raise ValueError('Bundle root must be an existing directory.')
    seen, total = set(), 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {'path','size','sha256','media_type'}:
            raise ValueError('Each bundle item requires exact path, size, sha256 and media_type fields.')
        rel = _strict_path(item['path'])
        if rel.as_posix() in seen:
            raise ValueError('Duplicate bundle path.')
        seen.add(rel.as_posix())
        if type(item['size']) is not int or item['size'] < 0:
            raise ValueError('File size must be a nonnegative integer.')
        if not isinstance(item['sha256'], str) or not HASH.fullmatch(item['sha256']):
            raise ValueError('File SHA-256 must be lowercase hexadecimal.')
        if not isinstance(item['media_type'], str) or not 1 <= len(item['media_type']) <= 128 or any(ord(c) < 32 for c in item['media_type']):
            raise ValueError('Invalid media type.')
        total += item['size']
        if total > max_total_bytes:
            raise ValueError('Bundle exceeds the configured size limit.')
        try:
            with _open_contained(root_path, rel) as f:
                before = os.fstat(f.fileno()); h = hashlib.sha256(); size = 0
                for block in iter(lambda: f.read(1024 * 1024), b''):
                    size += len(block)
                    if size > item['size']:
                        raise ValueError('Bundle file is larger than its manifest.')
                    h.update(block)
                after = os.fstat(f.fileno())
        except OSError as exc:
            raise ValueError('Cannot safely read bundle file: ' + rel.as_posix()) from exc
        if (size != item['size'] or h.hexdigest() != item['sha256']
            or before.st_size != after.st_size or before.st_mtime_ns != after.st_mtime_ns):
            raise ValueError('Bundle file size or hash mismatch: ' + rel.as_posix())
    return manifest
