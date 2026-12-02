"""Initialize a fresh channel+video idea only in a disposable test team.

This is NOT a supported production initializer. It never adopts an existing
idea, and cannot run unless an explicit fixture-team marker is present.
"""
import ctypes
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import video_workflow_fixture as video

TEAM_MARKER='.experimental-fresh-video-test-team'
TEAM_MARKER_TEXT='DISPOSABLE FRESH VIDEO TEST TEAM ONLY\n'
SLUG=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
STAGING_PREFIX='fresh-stage-'


def _promote_noreplace(source,destination):
    """Linux atomic directory rename with no overwrite; fail closed elsewhere."""
    try:
        libc=ctypes.CDLL(None,use_errno=True)
        renameat2=libc.renameat2
    except (AttributeError,OSError) as exc:
        raise OSError('Atomic no-replace rename is unavailable on this platform.') from exc
    renameat2.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    renameat2.restype=ctypes.c_int
    if renameat2(-100,os.fsencode(source),-100,os.fsencode(destination),1)!=0:
        code=ctypes.get_errno()
        raise OSError(code,os.strerror(code),str(destination))


def create_fresh_fixture(team_dir,slug,display_name):
    team=Path(team_dir)
    if team.is_symlink() or not team.is_dir():raise ValueError('An existing test team directory is required.')
    team=team.resolve(strict=True);marker=team/TEAM_MARKER
    if marker.is_symlink() or not marker.is_file() or marker.read_text()!=TEAM_MARKER_TEXT:
        raise ValueError('Fresh initialization is restricted to disposable test teams.')
    if not isinstance(slug,str) or not SLUG.fullmatch(slug):raise ValueError('Invalid fresh idea slug.')
    if slug.startswith(STAGING_PREFIX):raise ValueError('This slug prefix is reserved for incomplete fixture setup.')
    if not isinstance(display_name,str) or not display_name.strip() or '\n' in display_name or '\r' in display_name:
        raise ValueError('Invalid display name.')
    ideas=team/'ideas'
    if ideas.is_symlink() or (ideas.exists() and not ideas.is_dir()):
        raise ValueError('Fixture ideas directory must not be a symlink or non-directory.')
    root=ideas/slug
    if root.exists() or root.is_symlink():raise ValueError('Idea already exists; no adoption or overwrite is supported.')
    helper=team/'workflow/workflow_helper.py'
    if helper.is_symlink() or not helper.is_file():raise ValueError('Fixture parent helper is missing.')
    # Parent initialization uses a unique sibling, then promotion refuses an
    # existing destination atomically. A failed/interrupted stage is retained.
    stage_slug=STAGING_PREFIX+uuid.uuid4().hex
    stage=ideas/stage_slug
    result=subprocess.run([sys.executable,str(helper),'start','--idea',stage_slug,'--display-name',display_name],
                          cwd=team,text=True,capture_output=True)
    if result.returncode:
        raise ValueError('Fresh parent initialization failed. Inspect possible staging directory '+str(stage)+
                         ' before deliberate cleanup. '+result.stderr.strip())
    try:
        (stage/video.MARKER).write_text(video.MARKER_TEXT)
        video.init_fixture(stage)
        _promote_noreplace(stage,root)
    except Exception as exc:
        raise RuntimeError('Fixture initialization/promotion failed; the destination was not overwritten. '
                           'Inspect retained staging directory '+str(stage)+' before deliberate cleanup.') from exc
    return root
