"""Read-only inspection after an interrupted disposable fixture initialization.

No repair, cleanup, adoption, or proof of crash consistency is provided.
"""
import sqlite3
from pathlib import Path
from urllib.parse import quote

import video_fresh_fixture as fresh
import video_workflow_fixture as video


def inspect_fixture(team_dir, slug):
    team=Path(team_dir)
    if team.is_symlink() or not team.is_dir():raise ValueError('An existing disposable team is required.')
    team=team.resolve(strict=True);marker=team/fresh.TEAM_MARKER
    if marker.is_symlink() or not marker.is_file() or marker.read_text()!=fresh.TEAM_MARKER_TEXT:
        raise ValueError('Inspection is restricted to disposable test teams.')
    if not isinstance(slug,str) or not fresh.SLUG.fullmatch(slug):raise ValueError('Invalid idea slug.')
    ideas=team/'ideas';root=ideas/slug
    if ideas.is_symlink() or root.is_symlink():raise ValueError('Symlinked fixture location is not supported.')
    result={'idea_path':str(root),'fixture_only':True,'exists':root.exists(),
            'parent_db_present':False,'fixture_marker_present':False,'checks_passed':False,
            'issues':[],'note':'Read-only structural inspection, not a repair or proof of consistency.'}
    if not root.exists():return result
    if not root.is_dir():raise ValueError('Fixture idea path is not a directory.')
    db=root/'workflow.db';marker=root/video.MARKER
    result['fixture_marker_present']=not marker.is_symlink() and marker.is_file() and marker.read_text()==video.MARKER_TEXT
    result['parent_db_present']=not db.is_symlink() and db.is_file()
    if not result['fixture_marker_present']:result['issues'].append('Fixture marker missing or invalid.')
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
        required={'fixture_video_meta','fixture_videos','fixture_video_steps','fixture_video_submissions',
                  'fixture_video_events','fixture_video_media','fixture_video_components','fixture_video_preflights',
                  'fixture_video_actions','fixture_video_cycles','fixture_video_distribution_actions','fixture_video_derived_sources'}
        if not required.issubset(tables):raise ValueError('Fixture tables missing: '+', '.join(sorted(required-tables)))
        result['checks_passed']=True
    except (sqlite3.Error,ValueError,OSError,KeyError) as exc:
        result['issues'].append(str(exc))
    finally:
        if con is not None:con.close()
    return result
