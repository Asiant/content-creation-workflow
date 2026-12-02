"""Lean reference and integrity checks for reviewed media; no snapshots or backups.

A reference is not an archive. If a file changes or disappears, verification
fails and only a separately retained backup can restore the reviewed bytes.
This module is a building block, not a complete video workflow or approval log.
"""
import hashlib
import os
import re
import stat
from pathlib import Path, PurePosixPath

HASH = re.compile(r'^[0-9a-f]{64}$')
MEDIA_TYPE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9.+-]*/[A-Za-z0-9][A-Za-z0-9.+-]*$')
FIELDS = frozenset(('relative_path','size','sha256','media_type'))


def _relative_path(value):
    if not isinstance(value,str) or not value or len(value)>1024 or '\\' in value or '\x00' in value:
        raise ValueError('Media path must be a safe idea-relative path.')
    if any(ord(c)<32 for c in value) or any(p in ('.','..') for p in value.split('/')):
        raise ValueError('Media path must not contain traversal or control characters.')
    rel=PurePosixPath(value)
    if rel.is_absolute() or rel.as_posix()!=value:
        raise ValueError('Media path must be normalized and relative.')
    return rel


def _root(idea_root):
    p=Path(idea_root)
    if p.is_symlink() or not p.is_dir():raise ValueError('An existing non-symlink idea directory is required.')
    return p.resolve(strict=True)


def _open(root,rel):
    path=root
    for part in rel.parts:
        path=path/part
        if path.is_symlink():raise ValueError('Symlinks are not allowed in reviewed media paths.')
    try:
        resolved=path.resolve(strict=True)
        if not resolved.is_relative_to(root) or not resolved.is_file():
            raise ValueError('Media file is missing or outside the idea directory.')
        fd=os.open(resolved,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0))
    except OSError as exc:
        raise ValueError('Reviewed media file is unavailable.') from exc
    f=os.fdopen(fd,'rb')
    if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
        f.close();raise ValueError('Reviewed media must be a regular file.')
    return f


def describe_media(idea_root,relative_path,media_type):
    """Describe current bytes, streaming them; does not copy or approve them."""
    root=_root(idea_root);rel=_relative_path(relative_path)
    if not isinstance(media_type,str) or len(media_type)>128 or not MEDIA_TYPE.fullmatch(media_type):
        raise ValueError('Provide a valid media type such as video/mp4.')
    digest=hashlib.sha256();size=0
    with _open(root,rel) as f:
        before=os.fstat(f.fileno())
        for block in iter(lambda:f.read(1024*1024),b''):
            size+=len(block);digest.update(block)
        after=os.fstat(f.fileno())
    if size==0:raise ValueError('Reviewed media file is empty.')
    if before.st_size!=size or after.st_size!=size or before.st_mtime_ns!=after.st_mtime_ns:
        raise ValueError('Media changed during inspection; retry once stable.')
    return {'relative_path':rel.as_posix(),'size':size,'sha256':digest.hexdigest(),'media_type':media_type}


def verify_media(idea_root,reference):
    """Confirm current bytes match a recorded reference or fail closed."""
    if not isinstance(reference,dict) or set(reference)!=FIELDS:
        raise ValueError('Invalid media reference fields.')
    if type(reference['size']) is not int or reference['size']<=0:
        raise ValueError('Invalid recorded media size.')
    if not isinstance(reference['sha256'],str) or not HASH.fullmatch(reference['sha256']):
        raise ValueError('Invalid recorded media hash.')
    current=describe_media(idea_root,reference['relative_path'],reference['media_type'])
    if current!=reference:
        raise ValueError('Reviewed media changed; restore the exact file from your backup or submit a new version.')
    return True


def backup_reminder(moment):
    """Return a reminder; this neither makes nor verifies any backup."""
    messages={
        'after_approval':'Back up the approved media and complete idea package to storage you control; verify the backup.',
        'before_replace_or_delete':'Back up reviewed media and the idea package before replacing or deleting files.',
        'before_major_revisit':'Back up the complete idea package before a major revisit or reorganization.',
        'before_publication':'Back up the approved media and idea package before the human publication action.',
        'after_publication':'Back up the updated idea package and retain evidence of the human publication action.',
        'before_distribution':'Back up the approved media and idea package before the human distribution action.',
        'after_distribution':'Back up the updated idea package and retain evidence of the human distribution action.',
        'before_lifecycle_action':'Back up reviewed media and the idea package before any human update, archive, retirement or deletion.',
        'after_lifecycle_action':'Back up the updated idea package and retain the human-reported lifecycle action evidence.',
    }
    if moment not in messages:raise ValueError('Unknown backup reminder moment.')
    return messages[moment]
