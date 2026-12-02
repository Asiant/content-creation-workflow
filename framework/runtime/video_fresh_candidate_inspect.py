"""Read-only inspection after an interrupted fresh-video initialization.

No repair, cleanup, adoption, or proof of crash consistency is provided.
"""
import sqlite3
from pathlib import Path
from urllib.parse import quote

import video_fresh_candidate as fresh
import video_workflow_candidate as video


def inspect_fresh(team_dir, slug):
    team=Path(team_dir)
    if team.is_symlink() or not team.is_dir():raise ValueError('An existing non-symlink team is required.')
    team=team.resolve(strict=True)
    if not isinstance(slug,str) or not fresh.SLUG.fullmatch(slug):raise ValueError('Invalid idea slug.')
    ideas=fresh.resolve_ideas_root(team);root=ideas/slug
    if ideas.is_symlink() or root.is_symlink():raise ValueError('Symlinked idea location is not supported.')
    result={'idea_path':str(root),'candidate':True,'exists':root.exists(),
            'parent_db_present':False,'video_marker_present':False,'checks_passed':False,
            'issues':[],'note':'Read-only structural inspection, not a repair or proof of consistency.'}
    if not root.exists():return result
    if not root.is_dir():raise ValueError('Idea path is not a directory.')
    db=root/'workflow.db';marker=root/video.MARKER
    result['video_marker_present']=not marker.is_symlink() and marker.is_file() and marker.read_text()==video.MARKER_TEXT
    result['parent_db_present']=not db.is_symlink() and db.is_file()
    if not result['video_marker_present']:result['issues'].append('Video marker missing or invalid.')
    if not result['parent_db_present']:result['issues'].append('Parent database missing or unsafe.')
    if result['issues']:return result
    con=None
    try:
        con=sqlite3.connect('file:'+quote(str(db.resolve()),safe='/')+'?mode=ro',uri=True)
        con.row_factory=sqlite3.Row
        con.execute('PRAGMA query_only=ON')
        if con.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('SQLite quick_check failed.')
        video.check_pin(root.resolve(),con)
        tables={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        required={'video_meta','video_records','video_steps','video_submissions',
                  'video_events','video_media','video_components','video_preflights',
                  'video_actions','video_schedule_cancellations','video_cycles','video_distribution_actions','video_lifecycle_actions','video_derived_sources'}
        if not required.issubset(tables):raise ValueError('Video tables missing: '+', '.join(sorted(required-tables)))
        result['checks_passed']=True
    except (sqlite3.Error,ValueError,OSError,KeyError) as exc:
        result['issues'].append(str(exc))
    finally:
        if con is not None:con.close()
    return result


def inspect_snapshots(root):
    """Read-only comparison of candidate written snapshots and DB references.

    Run with all writers stopped. It does not repair, delete, prove durability,
    verify media or establish whether any unreferenced file is safe to remove.
    """
    import os
    import hashlib
    root=video.safe_root(root)
    db=video.safe_path(root,'workflow.db')
    con=sqlite3.connect('file:'+quote(str(db),safe='/')+'?mode=ro',uri=True)
    con.row_factory=sqlite3.Row
    try:
        con.execute('PRAGMA query_only=ON');con.execute('BEGIN')
        video.check_pin(root,con)
        rows=con.execute('SELECT id,snapshot_path,sha256 FROM video_submissions ORDER BY id').fetchall()
        refs=set();issues=[]
        for row in rows:
            rel=row['snapshot_path']
            try:
                path=video.safe_path(root,rel)
                if not rel.startswith('snapshots/video/'):raise ValueError('Snapshot is outside video snapshot directory.')
                if rel in refs:raise ValueError('Duplicate snapshot reference.')
                refs.add(rel)
                if not path.is_file():raise ValueError('Referenced snapshot missing or not a regular file.')
                if path.stat().st_size>video.MAX_ARTIFACT:raise ValueError('Referenced snapshot exceeds limit.')
                if hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:raise ValueError('Referenced snapshot hash mismatch.')
            except (ValueError,OSError) as exc:
                issues.append({'submission_id':row['id'],'path':rel,'issue':str(exc)})
        snapshot_root=video.safe_path(root,'snapshots/video');found=set()
        if snapshot_root.exists():
            if not snapshot_root.is_dir():raise ValueError('Video snapshot root is not a directory.')
            for directory,dirs,files in os.walk(snapshot_root,followlinks=False):
                for name in dirs+files:
                    path=Path(directory)/name
                    if path.is_symlink():raise ValueError('Symlink in video snapshot tree; inspection stopped.')
                for name in files:
                    found.add((Path(directory)/name).relative_to(root).as_posix())
                    if len(found)>20000:raise ValueError('Video snapshot inspection limit exceeded.')
        con.commit()
        return {'candidate':True,'referenced_count':len(rows),'unreferenced_files':sorted(found-refs),
                'reference_issues':issues,'clean':not issues and not (found-refs),
                'note':'Read-only, best-effort inspection with writers stopped; no repair, cleanup, media check or durability guarantee.'}
    finally:con.close()
