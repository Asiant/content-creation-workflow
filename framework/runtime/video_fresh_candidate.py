"""Candidate initializer for NEW video-enabled ideas; no adoption or migration.

Only run after the leader explicitly authorizes a new idea. This module creates
no video, backup or external platform action. An interrupted stage is retained
for inspection, not deleted or promoted automatically.
"""
import ctypes
import os
import re
import subprocess
import sys
import uuid
from pathlib import Path

import video_workflow_candidate as video
from framework_paths import resolve_ideas_root

SLUG=re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
STAGING_PREFIX='fresh-stage-'


def _promote_noreplace(source,destination):
    """Linux atomic directory rename with no overwrite; fail closed elsewhere."""
    try:
        libc=ctypes.CDLL(None,use_errno=True);renameat2=libc.renameat2
    except (AttributeError,OSError) as exc:
        raise OSError('Atomic no-replace rename is unavailable on this platform.') from exc
    renameat2.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_int,ctypes.c_char_p,ctypes.c_uint]
    renameat2.restype=ctypes.c_int
    if renameat2(-100,os.fsencode(source),-100,os.fsencode(destination),1)!=0:
        code=ctypes.get_errno();raise OSError(code,os.strerror(code),str(destination))


def create_fresh_idea(team_dir,slug,display_name):
    team=Path(team_dir)
    if team.is_symlink() or not team.is_dir():raise ValueError('An existing non-symlink team directory is required.')
    team=team.resolve(strict=True)
    if not isinstance(slug,str) or not SLUG.fullmatch(slug):raise ValueError('Invalid fresh idea slug.')
    if slug.startswith(STAGING_PREFIX):raise ValueError('This slug prefix is reserved for incomplete setup.')
    if not isinstance(display_name,str) or not display_name.strip() or '\n' in display_name or '\r' in display_name:
        raise ValueError('Invalid display name.')
    ideas=resolve_ideas_root(team)
    if ideas.is_symlink() or (ideas.exists() and not ideas.is_dir()):raise ValueError('Ideas directory must not be a symlink or non-directory.')
    root=ideas/slug
    if root.exists() or root.is_symlink():raise ValueError('Idea already exists; no adoption or overwrite is supported.')
    framework=team/'framework';runtime=framework/'runtime'
    workflow=runtime if runtime.is_dir() else team/'workflow'
    helper=workflow/'workflow_helper.py'
    if (framework.is_symlink() or workflow.is_symlink() or helper.is_symlink() or not helper.is_file()
        or not helper.resolve().is_relative_to(team)):
        raise ValueError('Safe parent helper is missing.')
    stage_slug=STAGING_PREFIX+uuid.uuid4().hex;stage=ideas/stage_slug
    result=subprocess.run([sys.executable,str(helper),'start','--idea',stage_slug,'--display-name',display_name,
                           '--expected-ideas-root',str(ideas)],
                          cwd=team,text=True,capture_output=True)
    if result.returncode:
        raise ValueError('Fresh parent initialization failed. Inspect possible staging directory '+str(stage)+
                         ' before deliberate cleanup. '+result.stderr.strip())
    try:
        with (stage/video.MARKER).open('x',encoding='utf-8') as f:f.write(video.MARKER_TEXT)
        video._initialize_fresh_stage(stage)
        _promote_noreplace(stage,root)
    except Exception as exc:
        raise RuntimeError('Initialization/promotion failed; destination was not overwritten. Inspect retained staging directory '+str(stage)+
                           ' before deliberate cleanup. Cause: '+str(exc)) from exc
    return root
