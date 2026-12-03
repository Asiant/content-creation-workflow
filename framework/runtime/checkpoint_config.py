"""Optional local checkpoint settings; never a source of connector credentials."""
import json
import os
from pathlib import Path

DEFAULTS = {'storage_mode': 'local-only', 'destination_folder_id': None,
            'local_working_directory': 'ideas', 'temporary_staging_directory': '.checkpoint-staging'}


def load(team):
    team = Path(team).resolve(strict=True)
    path = team/'framework'/'checkpoint-settings.json'
    if path.is_symlink(): raise ValueError('Checkpoint settings must not be a symlink')
    settings = DEFAULTS.copy()
    if path.exists():
        if not path.is_file() or path.stat().st_size > 16384: raise ValueError('Invalid checkpoint settings file')
        with path.open(encoding='utf-8') as f: data = json.load(f)
        if not isinstance(data, dict) or set(data) - set(DEFAULTS): raise ValueError('Unknown checkpoint settings')
        settings.update(data)
    if settings['storage_mode'] not in ('local-only', 'arena-drive-checkpoints'): raise ValueError('Invalid checkpoint storage mode')
    folder = settings['destination_folder_id']
    if folder is not None and (not isinstance(folder, str) or not folder.strip() or '://' in folder or '/' in folder): raise ValueError('Destination must be a folder ID, not a URL or path')
    for key in ('local_working_directory', 'temporary_staging_directory'):
        value = settings[key]
        if not isinstance(value, str) or not value.strip() or '\x00' in value or '://' in value: raise ValueError(key + ' must be a local filesystem path')
        p = Path(value)
        if not p.is_absolute(): p = team/p
        settings[key] = os.path.abspath(p)
    return settings
