"""Resolve the configured parent directory for complete idea folders.

A path setting is not a cloud API, a synchronization mechanism, or a backup.
"""
import json
import os
from pathlib import Path


def resolve_ideas_root(team_dir):
    """Read framework/settings.json; default to TEAM/ideas without creating it."""
    team=Path(team_dir).resolve(strict=True)
    config=team/'framework'/'settings.json'
    if (team/'framework').is_symlink() or config.is_symlink():
        raise ValueError('Framework settings path must not be a symlink.')
    value='ideas'
    if config.exists():
        if not config.is_file():raise ValueError('Framework settings must be a regular JSON file.')
        if config.stat().st_size>16384:raise ValueError('Framework settings file is too large.')
        try:
            data=json.loads(config.read_text(encoding='utf-8'))
        except (OSError,UnicodeError,json.JSONDecodeError) as exc:
            raise ValueError('Invalid framework settings JSON.') from exc
        if not isinstance(data,dict) or set(data)!={'ideas_root'}:
            raise ValueError('Framework settings must contain only ideas_root.')
        value=data['ideas_root']
    if not isinstance(value,str) or not value.strip() or '\x00' in value:
        raise ValueError('ideas_root must be a nonempty filesystem path.')
    path=Path(value)
    if not path.is_absolute():path=team/path
    path=Path(os.path.abspath(path))
    # Do not follow a symlinked component into an unexpected location. A
    # configured mount point can be a directory but is not itself validated for
    # SQLite locking, sync semantics, durability or atomic rename support.
    for part in (path, *path.parents):
        if part.is_symlink():raise ValueError('Ideas root and its ancestors must not be symlinks.')
        if part.exists() and not part.is_dir():raise ValueError('Ideas root and its ancestors must be directories.')
    return path
