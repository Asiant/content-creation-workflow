"""EXPERIMENTAL: human-led video workflow checkpoints in disposable fixtures only.

Not an adoption mechanism, production CLI, or implementation of the entire
video graph. Never create the fixture marker in a real idea. This module avoids
account actions and does not execute AI work. SQLite decisions are not
cryptographically authenticated. See video-extension-implementation-status.md.
"""
# Experimental tools may use shared framework runtime checks.
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / 'runtime'))

import hashlib
import json
import os
import re
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

import workflow_helper as parent
import video_extension_preview as preview
from video_graph_checks import missing_prerequisites, transitive_dependents
from video_media_refs import describe_media, verify_media, backup_reminder

MARKER = '.experimental-video-fixture'
MARKER_TEXT = 'DISPOSABLE FICTIONAL FIXTURE ONLY\n'
RUN = 'idea'
ID = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
# Explicitly limited until the rest of the reviewed design is implemented.
STEPS = ('video_brief', 'video_research', 'outline', 'script_candidate', 'script_fact_review',
         'production_plan', 'visual_assets', 'voice_narration', 'thumbnail', 'edit_breakdown',
         'rough_cut', 'final_candidate', 'final_fact_review', 'rights_review', 'accessibility_review',
         'publishing_copy', 'package_fact_review', 'package_rights_review',
         'package_accessibility_review', 'publishing_package')
NON_ARTIFACT_STEPS = ('authorize_script_drafting', 'script_approval', 'authorize_production',
                      'final_render_approval', 'human_publication_action')
CONDITIONAL = ('visual_assets', 'voice_narration', 'thumbnail')
MEDIA_STEPS = frozenset(('visual_assets','voice_narration','thumbnail','rough_cut','final_candidate'))
CREATION_TASK = {'visual_assets':'visual_assets','voice_narration':'voice_narration',
                 'thumbnail':'thumbnail','edit_breakdown':'edit','rough_cut':'edit',
                 'final_candidate':'edit'}
MAX_ARTIFACT = 2 * 1024 * 1024


def now(): return datetime.now(timezone.utc).isoformat()
def sha(data): return hashlib.sha256(data).hexdigest()
def dump(data): return json.dumps(data, sort_keys=True, ensure_ascii=False)


def safe_root(root):
    path = Path(root)
    if path.is_symlink() or not path.is_dir():
        raise ValueError('Expected a non-symlink fixture directory.')
    root = path.resolve(strict=True)
    marker = root / MARKER
    if marker.is_symlink() or not marker.is_file() or marker.read_text() != MARKER_TEXT:
        raise ValueError('This experimental module only accepts disposable fixtures.')
    db = root / 'workflow.db'
    if db.is_symlink() or not db.is_file() or not db.resolve().is_relative_to(root):
        raise ValueError('Missing safe parent database.')
    return root


def safe_path(root, rel):
    p = Path(rel)
    if p.is_absolute() or not p.parts or any(x in ('..','.') for x in str(rel).split('/')):
        raise ValueError('Unsafe relative path.')
    current = root
    for part in p.parts:
        current = current / part
        if current.is_symlink(): raise ValueError('Symlinks are not allowed.')
    if not current.resolve().is_relative_to(root): raise ValueError('Path escapes fixture.')
    return current


def open_db(root):
    path = safe_path(root, 'workflow.db')
    con = sqlite3.connect(path, timeout=5, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    if con.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
        con.close(); raise ValueError('Foreign keys required.')
    return con


def check_pin(root, con):
    preview.verified_design()
    try:
        m = con.execute('SELECT * FROM fixture_video_meta').fetchall()
    except sqlite3.Error as exc:
        raise ValueError('Experimental fixture schema not initialized.') from exc
    if len(m) != 1 or m[0]['version'] != 'fixture-v3': raise ValueError('Unsupported fixture schema; no migration or adoption is supported.')
    pairs = [('video-graph/workflow.yaml',preview.GRAPH_SHA256),
             ('video-graph/video-workflow-guidance-proposal.md',preview.GUIDE_SHA256),
             ('video-graph/design.md',preview.DESIGN_SHA256),
             ('video-graph/graph-approval.json',m[0]['graph_receipt_sha256']),
             ('video-graph/design-approval.json',m[0]['design_receipt_sha256'])]
    for rel,expected in pairs:
        path=safe_path(root,rel)
        if not path.is_file() or sha(path.read_bytes()) != expected: raise ValueError('Missing or altered pinned fixture artifact: '+rel)
    # Parent graph/guidance/provenance verification is performed by get_run.
    parent.IDEA_ROOT=parent.SNAP_ROOT=parent.OUTPUT_ROOT=root
    run,graph=parent.get_run(con,RUN)
    if graph['workflow']['version']!='0.5.0': raise ValueError('Unsupported parent graph.')
    return run,graph


def init_fixture(root):
    """Install only into an explicitly marked disposable parent idea fixture."""
    root=safe_root(root); preview.verified_design()
    # Use the existing read-only checks first. This does not establish real-world compatibility.
    info=preview.inspect(root)
    con=open_db(root)
    try:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name LIKE 'fixture_video_%' LIMIT 1").fetchone():
            raise ValueError('Fixture schema already exists.')
        pin=safe_path(root,'video-graph')
        if pin.exists(): raise ValueError('Fixture graph pin already exists.')
        pin.mkdir()
        for dest,src in [('workflow.yaml',preview.GRAPH),('video-workflow-guidance-proposal.md',preview.GUIDE),
                         ('design.md',preview.DESIGN),('graph-approval.json',preview.RECEIPT),
                         ('design-approval.json',preview.DESIGN_RECEIPT)]:
            with (pin/dest).open('xb') as f: f.write(src.read_bytes())
        graph_receipt_hash=sha(preview.RECEIPT.read_bytes());design_receipt_hash=sha(preview.DESIGN_RECEIPT.read_bytes())
        con.executescript('''
        BEGIN IMMEDIATE;
        CREATE TABLE fixture_video_meta(version TEXT NOT NULL,graph_receipt_sha256 TEXT NOT NULL,design_receipt_sha256 TEXT NOT NULL);
        INSERT INTO fixture_video_meta VALUES('fixture-v3',''' + "'" + graph_receipt_hash + "','" + design_receipt_hash + "'" + ''');
        CREATE TABLE fixture_videos(video_id TEXT PRIMARY KEY, display_name TEXT NOT NULL,
          round_id TEXT NOT NULL, selected_id TEXT NOT NULL, selection_record INTEGER NOT NULL,
          selection_event INTEGER NOT NULL, workbook_submission INTEGER NOT NULL, workbook_version INTEGER NOT NULL,
          workbook_snapshot TEXT NOT NULL, workbook_sha256 TEXT NOT NULL,
          parent_inputs TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE fixture_video_steps(video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL, state TEXT NOT NULL, latest_submission INTEGER,
          approved_submission INTEGER, decision_event INTEGER, PRIMARY KEY(video_id,step));
        CREATE TABLE fixture_video_submissions(id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL, version INTEGER NOT NULL, snapshot_path TEXT NOT NULL UNIQUE,
          sha256 TEXT NOT NULL, input_submissions TEXT NOT NULL, created_at TEXT NOT NULL,
          UNIQUE(video_id,step,version));
        CREATE TABLE fixture_video_events(id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL, event_type TEXT NOT NULL, actor TEXT NOT NULL, submission_id INTEGER,
          details TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE fixture_video_media(id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL, submission_id INTEGER NOT NULL REFERENCES fixture_video_submissions(id),
          relative_path TEXT NOT NULL, reference_json TEXT NOT NULL, event_id INTEGER NOT NULL REFERENCES fixture_video_events(id),
          UNIQUE(submission_id,relative_path));
        CREATE TABLE fixture_video_components(video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL, required INTEGER NOT NULL CHECK(required IN (0,1)),
          plan_submission INTEGER NOT NULL REFERENCES fixture_video_submissions(id),
          decision_event INTEGER NOT NULL REFERENCES fixture_video_events(id), PRIMARY KEY(video_id,step));
        CREATE TABLE fixture_video_preflights(video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL, event_id INTEGER NOT NULL REFERENCES fixture_video_events(id),
          inputs TEXT NOT NULL, PRIMARY KEY(video_id,step));
        CREATE TABLE fixture_video_actions(id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          action TEXT NOT NULL, performer TEXT NOT NULL, platform_account TEXT NOT NULL,
          package_submission INTEGER NOT NULL REFERENCES fixture_video_submissions(id),
          authorization_event INTEGER NOT NULL REFERENCES fixture_video_events(id), scope TEXT NOT NULL,
          outcome TEXT NOT NULL, evidence TEXT, outcome_event INTEGER REFERENCES fixture_video_events(id));
        CREATE TABLE fixture_video_cycles(video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL, cycle_id TEXT NOT NULL, state TEXT NOT NULL, latest_submission INTEGER,
          approved_submission INTEGER, decision_event INTEGER, source_event INTEGER NOT NULL,
          selected_option TEXT, PRIMARY KEY(video_id,step,cycle_id));
        CREATE TABLE fixture_video_distribution_actions(
          id INTEGER PRIMARY KEY, video_id TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL DEFAULT 'distribution_cycle' CHECK(step='distribution_cycle'),
          cycle_id TEXT NOT NULL, action TEXT NOT NULL, performer TEXT NOT NULL, platform_account TEXT NOT NULL,
          scope TEXT NOT NULL, plan_submission INTEGER NOT NULL REFERENCES fixture_video_submissions(id),
          plan_decision_event INTEGER NOT NULL REFERENCES fixture_video_events(id),
          publication_event INTEGER NOT NULL REFERENCES fixture_video_events(id),
          package_submission INTEGER NOT NULL REFERENCES fixture_video_submissions(id),
          package_decision_event INTEGER NOT NULL REFERENCES fixture_video_events(id),
          authorization_event INTEGER NOT NULL REFERENCES fixture_video_events(id), outcome TEXT NOT NULL,
          evidence TEXT, verification_issue TEXT, outcome_event INTEGER REFERENCES fixture_video_events(id),
          FOREIGN KEY(video_id,step,cycle_id) REFERENCES fixture_video_cycles(video_id,step,cycle_id));
        CREATE TABLE fixture_video_derived_sources(
          child_video TEXT PRIMARY KEY REFERENCES fixture_videos(video_id),
          source_video TEXT NOT NULL REFERENCES fixture_videos(video_id),
          step TEXT NOT NULL DEFAULT 'lifecycle_cycle' CHECK(step='lifecycle_cycle'),
          cycle_id TEXT NOT NULL, context_json TEXT NOT NULL,
          decision_event INTEGER NOT NULL REFERENCES fixture_video_events(id),
          CHECK(child_video!=source_video),
          FOREIGN KEY(source_video,step,cycle_id) REFERENCES fixture_video_cycles(video_id,step,cycle_id));
        COMMIT;''')
        check_pin(root,con)
        return {'initialized_fixture_only':True,'parent_version':info['parent_version']}
    finally: con.close()


def event(con, video, step, kind, submission=None, **details):
    actor = ('agent' if kind in ('submitted','cycle_submission','media_reference') else
             'system' if kind in ('parent_needs_review','derived_source_needs_review') else
             'human-performer' if kind in ('human_action_outcome','distribution_action_outcome') else 'channel-leader')
    return con.execute('INSERT INTO fixture_video_events(video_id,step,event_type,actor,submission_id,details,created_at) VALUES(?,?,?,?,?,?,?)',
                       (video,step,kind,actor,submission,dump(details),now())).lastrowid


def create_video(root, video_id, display_name, round_id, selected_id):
    root=safe_root(root)
    if not ID.fullmatch(video_id or ''): raise ValueError('Invalid video ID.')
    if not isinstance(display_name,str) or not display_name.strip() or '\n' in display_name: raise ValueError('Invalid display name.')
    con=open_db(root)
    try:
        con.execute('BEGIN IMMEDIATE')
        run, graph=check_pin(root,con)
        source=preview.selection(con,run,graph,round_id,selected_id)
        inputs={k:v['submission_id'] for k,v in source['parent_inputs'].items()}
        con.execute('''INSERT INTO fixture_videos VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
            (video_id,display_name,round_id,selected_id,source['selection_record_id'],source['selection_event_id'],
             source['workbook_submission_id'],source['workbook_version'],source['workbook_snapshot'],
             source['workbook_sha256'],dump(inputs),'active',now()))
        eid=event(con,video_id,'video_start','explicit_start',selection_event=source['selection_event_id'])
        con.execute('INSERT INTO fixture_video_steps VALUES(?,?,?,?,?,?)',(video_id,'video_start','approved',None,None,eid))
        for step in STEPS + NON_ARTIFACT_STEPS:con.execute('INSERT INTO fixture_video_steps VALUES(?,?,?,?,?,?)',(video_id,step,'not_started',None,None,None))
        con.commit()
        return source
    except Exception:
        con.rollback();raise
    finally: con.close()


def _get_video(con, video):
    row=con.execute('SELECT * FROM fixture_videos WHERE video_id=?',(video,)).fetchone()
    if not row: raise ValueError('Unknown video.')
    return row


def _derived_context(con,root,source_video,cycle_id,seen=None):
    """Verify the complete current source chain for a repurposed fixture video."""
    seen=set() if seen is None else set(seen)
    if source_video in seen or len(seen)>=64:raise ValueError('Cyclic or overly deep derived-video lineage.')
    seen.add(source_video)
    ancestor=con.execute('SELECT * FROM fixture_video_derived_sources WHERE child_video=?',(source_video,)).fetchone()
    if ancestor:
        actual=_derived_context(con,root,ancestor['source_video'],ancestor['cycle_id'],seen)
        if actual!=json.loads(ancestor['context_json']):raise ValueError('An ancestor derived-video source is stale.')
    graph=_ready(con,root,source_video);v=_get_video(con,source_video)
    row=con.execute("SELECT * FROM fixture_video_cycles WHERE video_id=? AND step='lifecycle_cycle' AND cycle_id=?",(source_video,cycle_id)).fetchone()
    if not row or row['state']!='approved' or row['selected_option']!='repurpose' or not row['approved_submission'] or not row['decision_event']:
        raise ValueError('A current approved repurpose lifecycle decision is required.')
    current=_prereqs(con,root,source_video,graph,'lifecycle_cycle')
    if row['source_event']!=current.get('human_publication_action_event'):raise ValueError('Lifecycle decision refers to stale publication evidence.')
    lifecycle=_snapshot(con,root,row['approved_submission'])
    if lifecycle['video_id']!=source_video or lifecycle['step']!='lifecycle_cycle__'+cycle_id:raise ValueError('Lifecycle submission mismatch.')
    decision=con.execute('SELECT * FROM fixture_video_events WHERE id=? AND video_id=?',(row['decision_event'],source_video)).fetchone()
    if not decision:raise ValueError('Lifecycle decision event is missing.')
    details=json.loads(decision['details'])
    if (decision['step']!='lifecycle_cycle' or decision['event_type'] not in ('approve','reaffirm') or
        decision['actor']!='channel-leader' or decision['submission_id']!=lifecycle['id'] or
        details.get('cycle_id')!=cycle_id or details.get('selected_option')!='repurpose' or details.get('inputs')!=current):
        raise ValueError('Lifecycle decision does not cover the current repurposing source.')
    package_inputs=_package_inputs(con,root,source_video,graph)
    pkgrow=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='publishing_package'",(source_video,)).fetchone()
    if not pkgrow or pkgrow['state']!='approved' or not pkgrow['approved_submission'] or not pkgrow['decision_event']:
        raise ValueError('The approved source package is not current.')
    package=_snapshot(con,root,pkgrow['approved_submission'])
    _validate_package_manifest(con,root,package,package_inputs)
    render=_snapshot(con,root,package_inputs['final_render_approval'])
    return {'source_video':source_video,'cycle_id':cycle_id,'selected_option':'repurpose',
            'parent_selection_event':v['selection_event'],'parent_workbook_sha256':v['workbook_sha256'],
            'lifecycle_submission':lifecycle['id'],'lifecycle_version':lifecycle['version'],
            'lifecycle_snapshot':lifecycle['snapshot_path'],'lifecycle_sha256':lifecycle['sha256'],
            'lifecycle_decision_event':decision['id'],'publication_event':row['source_event'],
            'package_submission':package['id'],'package_version':package['version'],
            'package_snapshot':package['snapshot_path'],'package_sha256':package['sha256'],
            'package_decision_event':pkgrow['decision_event'],
            'render_submission':render['id'],'render_version':render['version'],
            'render_snapshot':render['snapshot_path'],'render_sha256':render['sha256'],
            'render_media':[json.loads(r['reference_json']) for r in _media_refs(con,root,render['id'],required=True)]}


def _ensure_derived_current(con,root,video):
    link=con.execute('SELECT * FROM fixture_video_derived_sources WHERE child_video=?',(video,)).fetchone()
    if link:
        actual=_derived_context(con,root,link['source_video'],link['cycle_id'],{video})
        if actual!=json.loads(link['context_json']):raise ValueError('The approved derived-video source changed.')
    return link


def _flag_derived_dependents(con,source_video,reason,cycle_id=None):
    """Flag existing direct and transitive derived videos without changing history."""
    todo=[(source_video,cycle_id)];seen={source_video};affected=[]
    while todo:
        source,limit=todo.pop(0)
        rows=con.execute('SELECT child_video FROM fixture_video_derived_sources WHERE source_video=?'+(' AND cycle_id=?' if limit is not None else ''),
                         (source,limit) if limit is not None else (source,)).fetchall()
        for r in rows:
            child=r['child_video']
            if child in seen:continue
            seen.add(child);todo.append((child,None));v=_get_video(con,child)
            if v['status']!='paused':con.execute("UPDATE fixture_videos SET status='needs_review' WHERE video_id=?",(child,))
            con.execute("UPDATE fixture_video_steps SET state='needs_review' WHERE video_id=? AND step!='video_start' AND state NOT IN ('not_started','rejected')",(child,))
            con.execute("UPDATE fixture_video_cycles SET state='needs_review' WHERE video_id=? AND state NOT IN ('rejected','needs_review')",(child,))
            event(con,child,'video_start','derived_source_needs_review',source_video=source,reason=reason,was_paused=v['status']=='paused')
            affected.append(child)
    return affected


def current_derived_source(root,source_video,cycle_id):
    """Inspect a repurposing source; reconciliation may persist review flags."""
    root=safe_root(root)
    if not isinstance(cycle_id,str) or not ID.fullmatch(cycle_id):raise ValueError('Invalid lifecycle cycle ID.')
    con=open_db(root)
    try:
        if reconcile(root,con,source_video):raise ValueError('Source video needs review.')
        con.execute('BEGIN');context=_derived_context(con,root,source_video,cycle_id)
        con.commit();return context
    except Exception:
        con.rollback();raise
    finally:con.close()


def create_derived_video(root,video_id,display_name,source_video,cycle_id,source_context,note):
    """Explicitly start exploration of a new fixture video from reviewed repurposing."""
    root=safe_root(root)
    if not isinstance(video_id,str) or not ID.fullmatch(video_id) or video_id==source_video:
        raise ValueError('A new distinct video ID is required.')
    if not isinstance(display_name,str) or not display_name.strip() or '\n' in display_name or '\r' in display_name:
        raise ValueError('Invalid display name.')
    if not isinstance(cycle_id,str) or not ID.fullmatch(cycle_id) or not isinstance(source_context,dict) or not isinstance(note,str) or not note.strip():
        raise ValueError('Specify the reviewed source context and explicit start note.')
    con=open_db(root)
    try:
        if reconcile(root,con,source_video):raise ValueError('Source video needs review.')
        con.execute('BEGIN IMMEDIATE');context=_derived_context(con,root,source_video,cycle_id)
        if dump(context)!=dump(source_context):raise ValueError('Derived start must name the exact current reviewed source context.')
        original=_get_video(con,source_video)
        con.execute('INSERT INTO fixture_videos VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (video_id,display_name,original['round_id'],original['selected_id'],original['selection_record'],
                     original['selection_event'],original['workbook_submission'],original['workbook_version'],
                     original['workbook_snapshot'],original['workbook_sha256'],original['parent_inputs'],'active',now()))
        eid=event(con,video_id,'video_start','explicit_derived_start',note=note,source_context=context)
        con.execute('INSERT INTO fixture_video_steps VALUES(?,?,?,?,?,?)',(video_id,'video_start','approved',None,None,eid))
        for step in STEPS+NON_ARTIFACT_STEPS:
            con.execute('INSERT INTO fixture_video_steps VALUES(?,?,?,?,?,?)',(video_id,step,'not_started',None,None,None))
        con.execute('INSERT INTO fixture_video_derived_sources(child_video,source_video,cycle_id,context_json,decision_event) VALUES(?,?,?,?,?)',
                    (video_id,source_video,cycle_id,dump(context),eid))
        con.commit();return {'video_id':video_id,'source_context':context,'event_id':eid,'exploration_only':True}
    except Exception:
        con.rollback();raise
    finally:con.close()


def reaffirm_derived_source(root,video,source_context,note):
    """Reaffirm an exact changed source; downstream work stays flagged."""
    root=safe_root(root)
    if not isinstance(source_context,dict) or not isinstance(note,str) or not note.strip():
        raise ValueError('Specify the reviewed source context and note.')
    con=open_db(root)
    try:
        reconcile(root,con,video)
        con.execute('BEGIN IMMEDIATE');run,graph=check_pin(root,con);row=_get_video(con,video)
        if row['status'] not in ('needs_review','paused'):raise ValueError('Video is not eligible for source reaffirmation.')
        link=con.execute('SELECT * FROM fixture_video_derived_sources WHERE child_video=?',(video,)).fetchone()
        if not link:raise ValueError('Video has no derived source.')
        selection=preview.selection(con,run,graph,row['round_id'],row['selected_id'])
        inputs={k:v['submission_id'] for k,v in selection['parent_inputs'].items()}
        if (selection['selection_record_id']!=row['selection_record'] or selection['selection_event_id']!=row['selection_event'] or
            selection['workbook_submission_id']!=row['workbook_submission'] or selection['workbook_version']!=row['workbook_version'] or
            selection['workbook_snapshot']!=row['workbook_snapshot'] or selection['workbook_sha256']!=row['workbook_sha256'] or dump(inputs)!=row['parent_inputs']):
            raise ValueError('Reaffirm the current parent selection separately first.')
        actual=_derived_context(con,root,link['source_video'],link['cycle_id'],{video})
        if dump(actual)!=dump(source_context):raise ValueError('The reviewed derived source context is stale.')
        old=json.loads(link['context_json'])
        eid=event(con,video,'video_start','derived_source_reaffirmed',note=note,previous_source=old,current_source=actual)
        con.execute('UPDATE fixture_video_derived_sources SET context_json=?,decision_event=? WHERE child_video=?',(dump(actual),eid,video))
        con.execute("UPDATE fixture_video_steps SET decision_event=? WHERE video_id=? AND step='video_start'",(eid,video))
        con.execute('UPDATE fixture_videos SET status=? WHERE video_id=?',('paused' if row['status']=='paused' else 'active',video))
        con.commit();return {'event_id':eid,'still_paused':row['status']=='paused','downstream_review_required':True}
    except Exception:
        con.rollback();raise
    finally:con.close()

def reconcile(root, con, video):
    """Persist a conservative flag if the selected source is stale or unusable."""
    con.execute('BEGIN IMMEDIATE')
    try:
        run,graph=check_pin(root,con);row=_get_video(con,video); reason=None
        try:
            source=preview.selection(con,run,graph,row['round_id'],row['selected_id'])
            inputs={k:v['submission_id'] for k,v in source['parent_inputs'].items()}
            if (source['selection_record_id'] != row['selection_record'] or
                source['selection_event_id'] != row['selection_event'] or
                source['workbook_submission_id'] != row['workbook_submission'] or
                source['workbook_version'] != row['workbook_version'] or
                source['workbook_snapshot'] != row['workbook_snapshot'] or
                source['workbook_sha256'] != row['workbook_sha256'] or dump(inputs) != row['parent_inputs']):
                reason='Parent selection or approved inputs changed.'
        except ValueError as exc:
            reason='Parent selection is not currently usable: '+str(exc)
        if not reason:
            try:_ensure_derived_current(con,root,video)
            except ValueError as exc:reason='Derived source is not currently usable: '+str(exc)
        if reason and row['status']!='needs_review':
            last=con.execute("SELECT event_type,details FROM fixture_video_events WHERE video_id=? AND step='video_start' AND event_type IN ('parent_needs_review','parent_source_reaffirmed') ORDER BY id DESC LIMIT 1",(video,)).fetchone()
            # An already-recorded parent issue has already flagged dependents.
            recorded=last and last['event_type']=='parent_needs_review' and json.loads(last['details']).get('reason')==reason
            if not recorded:
                if row['status']!='paused':con.execute("UPDATE fixture_videos SET status='needs_review' WHERE video_id=?",(video,))
                con.execute("UPDATE fixture_video_steps SET state='needs_review' WHERE video_id=? AND step!='video_start' AND state NOT IN ('not_started','rejected')",(video,))
                con.execute("UPDATE fixture_video_cycles SET state='needs_review' WHERE video_id=? AND state NOT IN ('rejected','needs_review')",(video,))
                event(con,video,'video_start','parent_needs_review',reason=reason,was_paused=row['status']=='paused')
                _flag_derived_dependents(con,video,reason)
        # Parent drift never automatically removes a separate pause/rejection.
        con.commit()
        return reason
    except Exception:
        con.rollback();raise


def current_parent_source(root,video):
    """Inspect the current selected source; reconciliation can persist a stale flag."""
    root=safe_root(root);con=open_db(root)
    try:
        reason=reconcile(root,con,video)
        con.execute('BEGIN');run,graph=check_pin(root,con);row=_get_video(con,video)
        source=preview.selection(con,run,graph,row['round_id'],row['selected_id'])
        con.commit()
        return {'status':row['status'],'parent_issue':reason,'current_source':source}
    except Exception:
        con.rollback();raise
    finally:con.close()


def reaffirm_parent_source(root,video,selection_event_id,workbook_sha256,parent_inputs,note):
    """Explicitly bind the exact current selection; never approve downstream work."""
    root=safe_root(root)
    if (type(selection_event_id) is not int or selection_event_id<=0 or
        not isinstance(workbook_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',workbook_sha256) or
        not isinstance(parent_inputs,dict) or not isinstance(note,str) or not note.strip()):
        raise ValueError('Specify the reviewed selection event, workbook hash, parent inputs and review note.')
    con=open_db(root)
    try:
        reason=reconcile(root,con,video)
        con.execute('BEGIN IMMEDIATE');run,graph=check_pin(root,con);row=_get_video(con,video)
        if row['status'] not in ('needs_review','paused') or (row['status']=='paused' and not reason):
            raise ValueError('Video is not eligible for parent-source reaffirmation.')
        source=preview.selection(con,run,graph,row['round_id'],row['selected_id'])
        current_inputs={k:v['submission_id'] for k,v in source['parent_inputs'].items()}
        if (selection_event_id!=source['selection_event_id'] or workbook_sha256!=source['workbook_sha256'] or
            parent_inputs!=current_inputs or any(type(x) is not int for x in parent_inputs.values())):
            raise ValueError('The reviewed parent source is stale or does not match the current exact selection.')
        previous={k:row[k] for k in ('round_id','selected_id','selection_record','selection_event','workbook_submission',
                                      'workbook_version','workbook_snapshot','workbook_sha256')}
        previous['parent_inputs']=json.loads(row['parent_inputs'])
        eid=event(con,video,'video_start','parent_source_reaffirmed',note=note,previous_source=previous,current_source=source)
        con.execute("""UPDATE fixture_videos SET selection_record=?,selection_event=?,workbook_submission=?,workbook_version=?,
          workbook_snapshot=?,workbook_sha256=?,parent_inputs=?,status=? WHERE video_id=?""",
          (source['selection_record_id'],source['selection_event_id'],source['workbook_submission_id'],source['workbook_version'],
           source['workbook_snapshot'],source['workbook_sha256'],dump(current_inputs),'paused' if row['status']=='paused' else 'active',video))
        con.execute("UPDATE fixture_video_steps SET decision_event=? WHERE video_id=? AND step='video_start'",(eid,video))
        derived_issue=None
        derived_link=con.execute('SELECT 1 FROM fixture_video_derived_sources WHERE child_video=?',(video,)).fetchone()
        try:_ensure_derived_current(con,root,video)
        except ValueError as exc:derived_issue=str(exc)
        # A parent reaffirmation never substitutes for an explicit derived-source review.
        if (derived_link or derived_issue) and row['status']!='paused':
            con.execute("UPDATE fixture_videos SET status='needs_review' WHERE video_id=?",(video,))
        # Dependents retain needs_review; this is source reaffirmation, not blanket approval.
        con.commit();return {'event_id':eid,'source':source,'downstream_review_required':True,
                             'still_paused':row['status']=='paused','derived_issue':derived_issue,
                             'derived_review_required':bool(derived_link)}
    except Exception:
        con.rollback();raise
    finally:con.close()


def _states(con, video):
    rows=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=?',(video,)).fetchall()
    result={}
    for r in rows:
        item={'state':r['state'],'decision_event_id':r['decision_event'],'submission_id':r['latest_submission']}
        if r['state']=='skipped' and r['decision_event']:
            ev=con.execute('SELECT details FROM fixture_video_events WHERE id=?',(r['decision_event'],)).fetchone()
            item['skip_reason']=json.loads(ev['details']).get('reason') if ev else None
        if r['state']=='confirmed_published' and r['decision_event']:
            ev=con.execute('SELECT details FROM fixture_video_events WHERE id=?',(r['decision_event'],)).fetchone()
            item['action_event_id']=r['decision_event']
            item['evidence_ref']=json.loads(ev['details']).get('evidence') if ev else None
        result[r['step']]=item
    return result


def _media_refs(con,root,sid,required=False):
    refs=con.execute('SELECT * FROM fixture_video_media WHERE submission_id=? ORDER BY id',(sid,)).fetchall()
    if required and not refs:raise ValueError('At least one reviewed media reference is required for this fixture submission.')
    for r in refs:
        ref=json.loads(r['reference_json'])
        if ref.get('relative_path')!=r['relative_path']:raise ValueError('Media reference path mismatch.')
        verify_media(root,ref)
    return refs


def _snapshot(con, root, sid, verify_references=True):
    row=con.execute('SELECT * FROM fixture_video_submissions WHERE id=?',(sid,)).fetchone()
    if not row:raise ValueError('Missing video submission.')
    p=safe_path(root,row['snapshot_path'])
    if not p.is_file() or p.stat().st_size>MAX_ARTIFACT or sha(p.read_bytes())!=row['sha256']:
        raise ValueError('Video snapshot is missing or changed.')
    if verify_references:_media_refs(con,root,sid,required=row['step'] in MEDIA_STEPS)
    return row


def _prereqs(con, root, video, graph, step, external=None):
    states=_states(con,video)
    missing=missing_prerequisites(graph,step,states,external or {})
    if missing:raise ValueError('Missing prerequisites: '+', '.join(missing))
    inputs={}
    for ref in graph['steps'][step].get('requires',[]):
        if '.' not in ref: continue
        source,qualifier=ref.rsplit('.',1)
        r=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,source)).fetchone()
        if source=='video_start':
            continue
        if qualifier in ('explicitly_authorized','confirmed_published') and r and r['decision_event']:
            inputs[source+'_event']=r['decision_event'];continue
        if qualifier=='resolved' and r and r['state']=='skipped' and r['decision_event']:
            inputs[source+'_skip_event']=r['decision_event'];continue
        sid=r['latest_submission'] if r and qualifier=='submitted' else (r['approved_submission'] if r else None)
        if sid:
            _snapshot(con,root,sid);inputs[source]=sid
            if qualifier in ('approved','resolved') and r['decision_event']:
                inputs[source+'_decision_event']=r['decision_event']
        else:
            raise ValueError('Prerequisite lacks required submission: '+source)
    return inputs


def _ready(con, root, video, allow_paused=False):
    run,_=check_pin(root,con);row=_get_video(con,video)
    if run['paused'] or (row['status']!='active' and not (allow_paused and row['status']=='paused')):
        raise ValueError('Parent or video is paused or needs review.')
    # Re-check under the same write lock used by the operation.
    _,graph=parent.get_run(con,RUN)
    s=preview.selection(con,run,graph,row['round_id'],row['selected_id'])
    if s['selection_event_id']!=row['selection_event']:raise ValueError('Parent selection changed; reconcile first.')
    return preview.verified_design()


def _production_access(con, video, step):
    task=CREATION_TASK.get(step)
    if not task:return
    auth=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='authorize_production'",(video,)).fetchone()
    if not auth or auth['state']!='authorized' or not auth['decision_event']:
        raise ValueError('Specific production authorization is missing.')
    ev=con.execute('SELECT details FROM fixture_video_events WHERE id=?',(auth['decision_event'],)).fetchone()
    if not ev or task not in json.loads(ev['details']).get('tasks',[]):
        raise ValueError('Production task is not within the explicit authorization.')
    if step in CONDITIONAL:
        component=con.execute('SELECT * FROM fixture_video_components WHERE video_id=? AND step=?',(video,step)).fetchone()
        if not component or not component['required']:
            raise ValueError('This component was not marked required in the approved plan.')


def submit(root, video, step, source_file, media_files=None):
    root=safe_root(root)
    if step not in STEPS:raise ValueError('Step not implemented in fixture prototype.')
    if step in MEDIA_STEPS:
        if not isinstance(media_files,list) or not media_files:raise ValueError('Media files required for this fixture submission.')
        if any(not isinstance(x,dict) or set(x)!={'relative_path','media_type'} for x in media_files):raise ValueError('Provide media paths and types.')
        if len({x['relative_path'] for x in media_files if isinstance(x['relative_path'],str)})!=len(media_files):raise ValueError('Duplicate or invalid media paths.')
    elif media_files is not None:raise ValueError('Media files only apply to fixture media steps.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        row=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,step)).fetchone()
        if row['state'] not in ('not_started','changes_requested'):raise ValueError('Step cannot accept a submission.')
        _production_access(con,video,step)
        inputs=_package_inputs(con,root,video,graph) if step=='publishing_package' else _prereqs(con,root,video,graph,step)
        expected=safe_path(root,graph['workflow']['artifact_root'].format(video_id=video)+'/'+graph['steps'][step]['output'])
        source=Path(source_file)
        if source.is_symlink() or not source.is_file() or source.resolve()!=expected.resolve():
            raise ValueError('Submit the exact expected working file.')
        if source.stat().st_size>MAX_ARTIFACT:raise ValueError('Fixture artifact exceeds size limit.')
        data=source.read_bytes()
        if not data:raise ValueError('Empty artifact.')
        refs=[describe_media(root,x['relative_path'],x['media_type']) for x in (media_files or [])]
        if step=='publishing_package':
            _validate_package_bytes(con,root,data,inputs)
        version=con.execute('SELECT COALESCE(MAX(version),0)+1 FROM fixture_video_submissions WHERE video_id=? AND step=?',(video,step)).fetchone()[0]
        rel=f'snapshots/video/{video}/{step}/v{version}-{uuid.uuid4().hex[:12]}-{source.name}'
        dest=safe_path(root,rel);dest.parent.mkdir(parents=True,exist_ok=True);dest=safe_path(root,rel)
        with dest.open('xb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
        cur=con.execute('INSERT INTO fixture_video_submissions(video_id,step,version,snapshot_path,sha256,input_submissions,created_at) VALUES(?,?,?,?,?,?,?)',
                        (video,step,version,rel,sha(data),dump(inputs),now()))
        con.execute("UPDATE fixture_video_steps SET state='awaiting_review',latest_submission=? WHERE video_id=? AND step=?",(cur.lastrowid,video,step))
        event(con,video,step,'submitted',cur.lastrowid,sha256=sha(data),inputs=inputs,media_references=refs)
        for ref in refs:
            eid=event(con,video,step,'media_reference',cur.lastrowid,reference=ref)
            con.execute('INSERT INTO fixture_video_media(video_id,step,submission_id,relative_path,reference_json,event_id) VALUES(?,?,?,?,?,?)',
                        (video,step,cur.lastrowid,ref['relative_path'],dump(ref),eid))
        con.commit();return {'submission_id':cur.lastrowid,'version':version,'snapshot_path':rel,'sha256':sha(data),'media_references':refs,
                             'backup_reminder':backup_reminder('after_approval') if refs else None}
    except Exception:
        con.rollback();raise
    finally:con.close()


def decide(root,video,step,submission_id,decision,note='',components=None):
    root=safe_root(root)
    if step not in STEPS or step in ('script_candidate','final_candidate') or decision not in ('approve','changes','reject','reaffirm'):
        raise ValueError('Unsupported fixture decision; script and final render have separate checkpoints.')
    if step=='production_plan' and decision in ('approve','reaffirm'):
        if not isinstance(components,dict) or set(components)!=set(CONDITIONAL) or any(type(x) is not bool for x in components.values()):
            raise ValueError('Explicit required/not-applicable choices are required for all conditional components.')
    elif components is not None:
        raise ValueError('Component choices apply only to approving a production plan.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        row=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,step)).fetchone()
        expected=row['approved_submission'] if decision=='reaffirm' else row['latest_submission']
        allowed=(row['state']=='needs_review' and decision in ('reaffirm','changes','reject')) or (row['state']=='awaiting_review' and decision in ('approve','changes','reject'))
        if not allowed or not expected or type(submission_id) is not int or submission_id!=expected:
            raise ValueError('Decision must reference the eligible exact submission.')
        sub=_snapshot(con,root,submission_id,verify_references=decision in ('approve','reaffirm'))
        if sub['video_id']!=video or sub['step']!=step:raise ValueError('Wrong submission.')
        media_issue=None
        if decision in ('changes','reject'):
            try:_media_refs(con,root,submission_id,required=step in MEDIA_STEPS)
            except ValueError as exc:media_issue=str(exc)
        current=_package_inputs(con,root,video,graph) if step=='publishing_package' else _prereqs(con,root,video,graph,step)
        if decision=='approve' and json.loads(sub['input_submissions'])!=current:
            raise ValueError('Submission inputs changed; revise or revisit.')
        if step=='publishing_package':
            _validate_package_manifest(con,root,sub,current)
        eid=event(con,video,step,decision,submission_id,note=note,current_inputs=current,components=components,media_issue=media_issue)
        if decision in ('approve','reaffirm'):
            con.execute("UPDATE fixture_video_steps SET state='approved',approved_submission=?,decision_event=? WHERE video_id=? AND step=?",(submission_id,eid,video,step))
            if step=='production_plan':
                for name,required in components.items():
                    con.execute('''INSERT INTO fixture_video_components VALUES(?,?,?,?,?)
                      ON CONFLICT(video_id,step) DO UPDATE SET required=excluded.required,
                      plan_submission=excluded.plan_submission,decision_event=excluded.decision_event''',
                      (video,name,int(required),submission_id,eid))
        elif decision=='changes':
            con.execute("UPDATE fixture_video_steps SET state='changes_requested',decision_event=? WHERE video_id=? AND step=?",(eid,video,step))
        else:
            con.execute("UPDATE fixture_video_steps SET state='rejected',decision_event=? WHERE video_id=? AND step=?",(eid,video,step))
            con.execute("UPDATE fixture_videos SET status='paused' WHERE video_id=?",(video,))
            _flag_derived_dependents(con,video,'Source video paused after step rejection: '+step)
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def request_candidate_revision(root,video,step,submission_id,note):
    """Request a new unapproved script or final candidate, retaining the old record."""
    root=safe_root(root)
    if step not in ('script_candidate','final_candidate') or not isinstance(note,str) or not note.strip():
        raise ValueError('A candidate step and nonempty revision note are required.')
    if type(submission_id) is not int or submission_id<=0:raise ValueError('Specify the exact candidate submission.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        row=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,step)).fetchone()
        if row['state']!='awaiting_review' or row['latest_submission']!=submission_id:
            raise ValueError('Candidate is not the current submission awaiting review.')
        sub=_snapshot(con,root,submission_id,verify_references=False)
        if sub['video_id']!=video or sub['step']!=step:raise ValueError('Wrong submission.')
        media_issue=None
        try:_media_refs(con,root,submission_id,required=step in MEDIA_STEPS)
        except ValueError as exc:media_issue=str(exc)
        affected=[]
        for target in transitive_dependents(graph,step):
            target_row=con.execute('SELECT state FROM fixture_video_steps WHERE video_id=? AND step=?',(video,target)).fetchone()
            if target_row and target_row['state'] not in ('not_started','rejected','needs_review'):
                con.execute("UPDATE fixture_video_steps SET state='needs_review' WHERE video_id=? AND step=?",(video,target));affected.append(target)
            if target in ('distribution_cycle','analysis_cycle','lifecycle_cycle'):
                if con.execute("UPDATE fixture_video_cycles SET state='needs_review' WHERE video_id=? AND step=? AND state NOT IN ('rejected','needs_review')",(video,target)).rowcount:
                    affected.append(target)
        eid=event(con,video,step,'candidate_changes',submission_id,note=note,media_issue=media_issue,affected=affected)
        con.execute("UPDATE fixture_video_steps SET state='changes_requested',decision_event=? WHERE video_id=? AND step=?",(eid,video,step))
        derived=_flag_derived_dependents(con,video,'Source candidate revision: '+step)
        con.commit();return {'event_id':eid,'affected':affected,'media_issue':media_issue,'derived_videos_needing_review':derived}
    except Exception:
        con.rollback();raise
    finally:con.close()


def resume_rejected_step(root,video,step,submission_id,note):
    """Explicitly resume one rejected fixture artifact for revision, not approval."""
    root=safe_root(root)
    if step not in STEPS or step in ('script_candidate','final_candidate'):
        raise ValueError('Only a supported rejected artifact step can be resumed here.')
    if type(submission_id) is not int or submission_id<=0 or not isinstance(note,str) or not note.strip():
        raise ValueError('The exact rejected submission and a resume note are required.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Parent source changed or is unavailable; this resume cannot resolve it.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video,allow_paused=True);v=_get_video(con,video)
        if v['status']!='paused':raise ValueError('Video is not paused.')
        row=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,step)).fetchone()
        if not row or row['state']!='rejected' or row['latest_submission']!=submission_id:
            raise ValueError('Specify the current rejected artifact submission.')
        other=con.execute("SELECT step FROM fixture_video_steps WHERE video_id=? AND state='rejected' AND step!=?",(video,step)).fetchall()
        cycles=con.execute("SELECT step FROM fixture_video_cycles WHERE video_id=? AND state='rejected'",(video,)).fetchall()
        if other or cycles:raise ValueError('Other rejected work needs separate recovery, which is not implemented.')
        sub=_snapshot(con,root,submission_id,verify_references=False)
        if sub['video_id']!=video or sub['step']!=step:raise ValueError('Wrong submission.')
        rejection=con.execute('SELECT * FROM fixture_video_events WHERE id=? AND video_id=?',(row['decision_event'],video)).fetchone()
        if not rejection or rejection['event_type']!='reject' or rejection['submission_id']!=submission_id or rejection['step']!=step:
            raise ValueError('The rejection event does not match this submission.')
        # Reopening is not a submission or approval; prerequisites can still be
        # flagged after parent changes and must be resolved before submitting.
        affected=[]
        for target in transitive_dependents(graph,step):
            r=con.execute('SELECT state FROM fixture_video_steps WHERE video_id=? AND step=?',(video,target)).fetchone()
            if r and r['state'] not in ('not_started','rejected','needs_review'):
                con.execute("UPDATE fixture_video_steps SET state='needs_review' WHERE video_id=? AND step=?",(video,target));affected.append(target)
            if target in ('distribution_cycle','analysis_cycle','lifecycle_cycle'):
                if con.execute("UPDATE fixture_video_cycles SET state='needs_review' WHERE video_id=? AND step=? AND state NOT IN ('rejected','needs_review')",(video,target)).rowcount:
                    affected.append(target)
        eid=event(con,video,step,'resume_for_revision',submission_id,note=note,affected=affected,prerequisites_required_before_submission=True)
        con.execute("UPDATE fixture_video_steps SET state='changes_requested',decision_event=? WHERE video_id=? AND step=?",(eid,video,step))
        con.execute("UPDATE fixture_videos SET status='active' WHERE video_id=?",(video,))
        con.commit();return {'event_id':eid,'affected':affected,'approval_or_authorization_granted':False}
    except Exception:
        con.rollback();raise
    finally:con.close()


def authorize_script(root,video,note=''):
    """Record a separate explicit drafting authorization in a test fixture only."""
    root=safe_root(root);con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        row=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,'authorize_script_drafting')).fetchone()
        if row['state'] not in ('not_started','needs_review'):
            raise ValueError('Script authorization already recorded or ineligible.')
        inputs=_prereqs(con,root,video,graph,'authorize_script_drafting')
        eid=event(con,video,'authorize_script_drafting','explicit_authorization',note=note,inputs=inputs)
        con.execute("UPDATE fixture_video_steps SET state='authorized',decision_event=? WHERE video_id=? AND step=?",(eid,video,'authorize_script_drafting'))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def authorize_production(root,video,tasks,note=''):
    """Record the exact production tasks authorized in the disposable fixture."""
    root=safe_root(root);con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        row=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='authorize_production'",(video,)).fetchone()
        if row['state'] not in ('not_started','needs_review'):raise ValueError('Production authorization is not eligible.')
        inputs=_prereqs(con,root,video,graph,'authorize_production')
        if not isinstance(tasks,list) or not tasks or len(set(tasks))!=len(tasks) or any(t not in ('edit',)+CONDITIONAL for t in tasks):
            raise ValueError('Choose unique supported production tasks.')
        required={r['step'] for r in con.execute('SELECT * FROM fixture_video_components WHERE video_id=? AND required=1',(video,))}
        allowed=required|{'edit'}
        if set(tasks)!=allowed:raise ValueError('Authorize edit and exactly the required components in the approved plan.')
        eid=event(con,video,'authorize_production','explicit_authorization',tasks=tasks,inputs=inputs,note=note)
        con.execute("UPDATE fixture_video_steps SET state='authorized',decision_event=? WHERE video_id=? AND step='authorize_production'",(eid,video))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def skip_component(root,video,step,reason):
    """Record a reasoned, explicitly not-applicable conditional component."""
    root=safe_root(root)
    if step not in CONDITIONAL or not isinstance(reason,str) or not reason.strip():raise ValueError('A conditional component and reason are required.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        inputs=_prereqs(con,root,video,graph,step)
        comp=con.execute('SELECT * FROM fixture_video_components WHERE video_id=? AND step=?',(video,step)).fetchone()
        row=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,step)).fetchone()
        if not comp or comp['required'] or row['state'] not in ('not_started','needs_review'):
            raise ValueError('Component is required, undecided, or already resolved.')
        eid=event(con,video,step,'skip',reason=reason,inputs=inputs)
        con.execute("UPDATE fixture_video_steps SET state='skipped',decision_event=? WHERE video_id=? AND step=?",(eid,video,step))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def approve_script(root,video,script_submission_id,verification_submission_id,note=''):
    """Approve one exact script with a fact report for that same script."""
    root=safe_root(root);con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        current=_prereqs(con,root,video,graph,'script_approval')
        if (type(script_submission_id) is not int or type(verification_submission_id) is not int or
            current.get('script_candidate') != script_submission_id or
            current.get('script_fact_review') != verification_submission_id):
            raise ValueError('Approval must name the exact current script and verification report.')
        candidate=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,'script_candidate')).fetchone()
        approval=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,'script_approval')).fetchone()
        if candidate['state']!='awaiting_review' or approval['state'] not in ('not_started','needs_review'):
            raise ValueError('Script is not awaiting a new approval.')
        report=_snapshot(con,root,verification_submission_id)
        if json.loads(report['input_submissions']).get('script_candidate') != script_submission_id:
            raise ValueError('Fact verification report did not review this exact script version.')
        eid=event(con,video,'script_approval','approve',script_submission_id,
                  verification_submission_id=verification_submission_id,note=note,inputs=current)
        con.execute("UPDATE fixture_video_steps SET state='approved',approved_submission=?,decision_event=? WHERE video_id=? AND step=?",(script_submission_id,eid,video,'script_candidate'))
        con.execute("UPDATE fixture_video_steps SET state='approved',latest_submission=?,approved_submission=?,decision_event=? WHERE video_id=? AND step=?",(script_submission_id,script_submission_id,eid,video,'script_approval'))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def approve_render(root,video,candidate_id,report_ids,rights_resolved,safety_resolved,note=''):
    """Approve a fictional manifest only; no real render or rights are verified."""
    root=safe_root(root);con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        if rights_resolved is not True or safety_resolved is not True or not isinstance(note,str) or not note.strip():
            raise ValueError('An explicit scoped rights/safety review note is required.')
        current=_prereqs(con,root,video,graph,'final_render_approval',{'required_rights_and_safety_resolved':True})
        names=('final_fact_review','rights_review','accessibility_review')
        if type(candidate_id) is not int or current.get('final_candidate')!=candidate_id or not isinstance(report_ids,dict) or set(report_ids)!=set(names):
            raise ValueError('Specify the exact candidate and all three report IDs.')
        for name in names:
            if type(report_ids[name]) is not int or current.get(name)!=report_ids[name]:raise ValueError('Report does not match the approved report.')
            report=_snapshot(con,root,report_ids[name])
            if json.loads(report['input_submissions']).get('final_candidate')!=candidate_id:
                raise ValueError('Report did not review this candidate version.')
        candidate=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='final_candidate'",(video,)).fetchone()
        approval=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='final_render_approval'",(video,)).fetchone()
        if candidate['state']!='awaiting_review' or approval['state'] not in ('not_started','needs_review'):
            raise ValueError('Candidate is not awaiting final approval.')
        eid=event(con,video,'final_render_approval','approve',candidate_id,reports=report_ids,
                  rights_resolved=True,safety_resolved=True,note=note,inputs=current)
        con.execute("UPDATE fixture_video_steps SET state='approved',approved_submission=?,decision_event=? WHERE video_id=? AND step='final_candidate'",(candidate_id,eid,video))
        con.execute("UPDATE fixture_video_steps SET state='approved',latest_submission=?,approved_submission=?,decision_event=? WHERE video_id=? AND step='final_render_approval'",(candidate_id,candidate_id,eid,video))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def _package_base_inputs(con,root,video,graph):
    inputs=_prereqs(con,root,video,graph,'publishing_package',{'required_package_rights_and_safety_resolved':True})
    for step in ('package_fact_review','package_rights_review','package_accessibility_review'):
        report=_snapshot(con,root,inputs[step])
        if json.loads(report['input_submissions']) != _prereqs(con,root,video,graph,step):
            raise ValueError('Package specialist report does not cover current exact copy and thumbnail decisions: '+step)
    return inputs


def record_package_preflight(root,video,rights_resolved,safety_resolved,note):
    """Record scoped fixture assertions; never grants actual rights or clearance."""
    root=safe_root(root);con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        if rights_resolved is not True or safety_resolved is not True or not isinstance(note,str) or not note.strip():
            raise ValueError('An explicit scoped rights/safety review note is required.')
        inputs=_package_base_inputs(con,root,video,graph)
        eid=event(con,video,'publishing_package','preflight',rights_resolved=True,safety_resolved=True,note=note,inputs=inputs)
        con.execute('''INSERT INTO fixture_video_preflights VALUES(?,?,?,?)
          ON CONFLICT(video_id,step) DO UPDATE SET event_id=excluded.event_id,inputs=excluded.inputs''',
          (video,'publishing_package',eid,dump(inputs)))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def _package_inputs(con,root,video,graph):
    inputs=_package_base_inputs(con,root,video,graph)
    pre=con.execute("SELECT * FROM fixture_video_preflights WHERE video_id=? AND step='publishing_package'",(video,)).fetchone()
    if not pre or json.loads(pre['inputs'])!=inputs:
        raise ValueError('An explicit preflight for current package inputs is required.')
    inputs['package_preflight_event']=pre['event_id']
    return inputs


def _expected_package(con,root,inputs):
    hashes={}
    for key,value in inputs.items():
        if key.endswith('_event'):continue
        sub=_snapshot(con,root,value)
        hashes[key]={'submission_id':value,'version':sub['version'],'sha256':sub['sha256'],'snapshot_path':sub['snapshot_path'],
                     'media_references':[json.loads(r['reference_json']) for r in _media_refs(con,root,value,required=sub['step'] in MEDIA_STEPS)]}
    return {'schema':'fixture-package-v1','input_references':inputs,'components':hashes}


def _validate_package_bytes(con,root,data,inputs):
    try: actual=json.loads(data)
    except (ValueError,TypeError) as exc:raise ValueError('Package must be a JSON manifest in this fixture.') from exc
    if actual!=_expected_package(con,root,inputs):raise ValueError('Package manifest does not exactly match current approved inputs.')


def _validate_package_manifest(con,root,sub,inputs):
    p=safe_path(root,sub['snapshot_path']);_validate_package_bytes(con,root,p.read_bytes(),inputs)


def expected_package(root,video):
    root=safe_root(root);con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        result=_expected_package(con,root,_package_inputs(con,root,video,graph))
        con.commit();return result
    except Exception:
        con.rollback();raise
    finally:con.close()


def authorize_human_action(root,video,action,performer,platform_account,scope):
    """Record a fictional, action-specific authorization; never perform the action."""
    root=safe_root(root)
    if action not in ('upload','schedule','publish'):raise ValueError('Only upload, schedule and publish are modeled here.')
    if not isinstance(performer,str) or not performer.strip() or not isinstance(platform_account,str) or not platform_account.strip():
        raise ValueError('Human performer and target account/platform are required.')
    if not isinstance(scope,dict) or set(scope)!={'settings','timing'} or not isinstance(scope['settings'],dict):
        raise ValueError('Specify action settings and timing; omit credentials.')
    if (not set(scope['settings']).issubset({'visibility','audience','format'}) or
        any(not isinstance(v,str) or len(v)>100 for v in scope['settings'].values()) or
        (scope['timing'] is not None and (not isinstance(scope['timing'],str) or len(scope['timing'])>100))):
        raise ValueError('Unsupported action settings; do not provide credentials.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        current=_prereqs(con,root,video,graph,'human_publication_action',{'action_specific_leader_authorization':True})
        package=_snapshot(con,root,current['publishing_package'])
        _validate_package_manifest(con,root,package,_package_inputs(con,root,video,graph))
        step=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='human_publication_action'",(video,)).fetchone()
        if step['state'] in ('needs_review','confirmed_published'):
            raise ValueError('Publication state is flagged or already confirmed.')
        eid=event(con,video,'human_publication_action','action_authorization',package['id'],action=action,
                  performer=performer,platform_account=platform_account,scope=scope,package_sha256=package['sha256'],
                  package_decision_event=current['publishing_package_decision_event'])
        cur=con.execute('''INSERT INTO fixture_video_actions(video_id,action,performer,platform_account,package_submission,authorization_event,scope,outcome)
          VALUES(?,?,?,?,?,?,?,?)''',(video,action,performer,platform_account,package['id'],eid,dump(scope),'not_started'))
        con.commit();return cur.lastrowid
    except Exception:
        con.rollback();raise
    finally:con.close()


def record_human_action(root,video,action_id,outcome,evidence=''):
    """Record a reported outcome even if the package became stale after authorization.

    A stale completed action is preserved as a report, but never promoted to a
    confirmed-published state; it is flagged for review. No platform is contacted.
    """
    root=safe_root(root)
    if type(action_id) is not int or action_id<=0 or outcome not in ('completed','failed','unverified'):
        raise ValueError('Invalid action or outcome.')
    if not isinstance(evidence,str) or (outcome=='completed' and not evidence.strip()):
        raise ValueError('A completed human action requires recorded evidence.')
    con=open_db(root)
    try:
        reconcile(root,con,video)
        con.execute('BEGIN IMMEDIATE');check_pin(root,con);_get_video(con,video)
        action=con.execute('SELECT * FROM fixture_video_actions WHERE id=? AND video_id=?',(action_id,video)).fetchone()
        if not action or action['outcome']!='not_started':
            raise ValueError('Action is unknown or already recorded.')
        authorization=con.execute('SELECT details FROM fixture_video_events WHERE id=?',(action['authorization_event'],)).fetchone()
        if not authorization:raise ValueError('Recorded action authorization is missing.')
        issue=None
        try:
            graph=_ready(con,root,video)
            current=_prereqs(con,root,video,graph,'human_publication_action',{'action_specific_leader_authorization':True})
            if action['package_submission']!=current['publishing_package'] or json.loads(authorization['details']).get('package_decision_event')!=current['publishing_package_decision_event']:
                raise ValueError('The authorized package or decision is stale.')
            package=_snapshot(con,root,action['package_submission'])
            _validate_package_manifest(con,root,package,_package_inputs(con,root,video,graph))
            publication=con.execute("SELECT state FROM fixture_video_steps WHERE video_id=? AND step='human_publication_action'",(video,)).fetchone()
            if publication['state'] in ('needs_review','confirmed_published'):
                raise ValueError('Publication state is flagged or already confirmed.')
        except ValueError as exc:
            issue=str(exc)
        eid=event(con,video,'human_publication_action','human_action_outcome',action['package_submission'],
                  action_id=action_id,action=action['action'],outcome=outcome,evidence=evidence,
                  evidence_source='human_reported_not_independently_verified',verification_issue=issue)
        con.execute('UPDATE fixture_video_actions SET outcome=?,evidence=?,outcome_event=? WHERE id=?',(outcome,evidence,eid,action_id))
        if outcome=='completed' and issue:
            con.execute("UPDATE fixture_video_steps SET state='needs_review',decision_event=? WHERE video_id=? AND step='human_publication_action'",(eid,video))
            con.execute("UPDATE fixture_video_cycles SET state='needs_review' WHERE video_id=? AND state NOT IN ('rejected','needs_review')",(video,))
            _flag_derived_dependents(con,video,'Source publication report requires review.')
        elif action['action']=='publish' and outcome=='completed':
            con.execute("UPDATE fixture_video_steps SET state='confirmed_published',decision_event=? WHERE video_id=? AND step='human_publication_action'",(eid,video))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def reaffirm_publication_report(root,video,action_id,outcome_event_id,package_submission_id,package_decision_event_id,note):
    """Reaffirm an exact human-reported publication; no external verification or action."""
    root=safe_root(root)
    if any(type(x) is not int or x<=0 for x in (action_id,outcome_event_id,package_submission_id,package_decision_event_id)):
        raise ValueError('Specify exact positive action, outcome, package and package-decision IDs.')
    if not isinstance(note,str) or not note.strip():raise ValueError('An explicit publication-review note is required.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        publication=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='human_publication_action'",(video,)).fetchone()
        if not publication or publication['state']!='needs_review':raise ValueError('Publication record is not flagged for review.')
        current=_prereqs(con,root,video,graph,'human_publication_action',{'action_specific_leader_authorization':True})
        if current.get('publishing_package')!=package_submission_id or current.get('publishing_package_decision_event')!=package_decision_event_id:
            raise ValueError('The reviewed package or decision is not current.')
        action=con.execute('SELECT * FROM fixture_video_actions WHERE id=? AND video_id=?',(action_id,video)).fetchone()
        if (not action or action['action']!='publish' or action['outcome']!='completed' or
            action['outcome_event']!=outcome_event_id or action['package_submission']!=package_submission_id or
            not isinstance(action['evidence'],str) or not action['evidence'].strip()):
            raise ValueError('The exact completed human-reported publish action and evidence are required.')
        outcome=con.execute('SELECT * FROM fixture_video_events WHERE id=? AND video_id=?',(outcome_event_id,video)).fetchone()
        auth=con.execute('SELECT * FROM fixture_video_events WHERE id=? AND video_id=?',(action['authorization_event'],video)).fetchone()
        if not outcome or not auth:raise ValueError('The action history is incomplete.')
        outcome_details=json.loads(outcome['details']);auth_details=json.loads(auth['details'])
        if (outcome['step']!='human_publication_action' or outcome['event_type']!='human_action_outcome' or
            outcome['submission_id']!=package_submission_id or outcome_details.get('action_id')!=action_id or
            outcome_details.get('action')!='publish' or outcome_details.get('outcome')!='completed' or
            outcome_details.get('evidence')!=action['evidence'] or
            auth['step']!='human_publication_action' or auth['event_type']!='action_authorization' or
            auth['submission_id']!=package_submission_id or auth_details.get('action')!='publish' or
            auth_details.get('package_decision_event')!=package_decision_event_id):
            raise ValueError('Publication action provenance does not match the reviewed package.')
        package=_snapshot(con,root,package_submission_id)
        _validate_package_manifest(con,root,package,_package_inputs(con,root,video,graph))
        eid=event(con,video,'human_publication_action','publication_reaffirmed',package_submission_id,
                  action_id=action_id,outcome_event_id=outcome_event_id,package_decision_event_id=package_decision_event_id,
                  evidence=action['evidence'],evidence_source='human_reported_not_independently_verified',note=note)
        con.execute("UPDATE fixture_video_steps SET state='confirmed_published',decision_event=? WHERE video_id=? AND step='human_publication_action'",(eid,video))
        # Existing analysis/distribution/lifecycle cycles remain flagged.
        con.commit();return {'event_id':eid,'evidence_source':'human_reported_not_independently_verified','cycles_require_review':True}
    except Exception:
        con.rollback();raise
    finally:con.close()


def revisit(root,video,step,note=''):
    root=safe_root(root)
    if step not in STEPS:raise ValueError('Unsupported fixture revisit.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video);_prereqs(con,root,video,graph,step)
        row=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,step)).fetchone()
        if not row['approved_submission'] or row['state'] not in ('approved','needs_review'):
            raise ValueError('Only approved or review-flagged fixture steps can be revisited.')
        # A lost or changed media file must block reuse, not prevent an explicit
        # replacement. Preserve the old manifest and record the verification issue.
        _snapshot(con,root,row['approved_submission'],verify_references=False)
        media_issue=None
        try:_media_refs(con,root,row['approved_submission'],required=step in MEDIA_STEPS)
        except ValueError as exc:media_issue=str(exc)
        affected=[]
        for target in transitive_dependents(graph,step):
            r=con.execute('SELECT * FROM fixture_video_steps WHERE video_id=? AND step=?',(video,target)).fetchone()
            if r and r['state']!='not_started':
                con.execute("UPDATE fixture_video_steps SET state='needs_review' WHERE video_id=? AND step=?",(video,target));affected.append(target)
            if target in ('distribution_cycle','analysis_cycle','lifecycle_cycle'):
                count=con.execute("UPDATE fixture_video_cycles SET state='needs_review' WHERE video_id=? AND step=? AND state NOT IN ('rejected','needs_review')",(video,target)).rowcount
                if count:affected.append(target)
        con.execute("UPDATE fixture_video_steps SET state='changes_requested' WHERE video_id=? AND step=?",(video,step))
        eid=event(con,video,step,'revisit',row['approved_submission'],affected=affected,note=note,media_issue=media_issue)
        derived=_flag_derived_dependents(con,video,'Source step revisited: '+step)
        con.commit();return {'event_id':eid,'affected':affected,'media_issue':media_issue,'derived_videos_needing_review':derived}
    except Exception:
        con.rollback();raise
    finally:con.close()


CYCLES = ('distribution_cycle','analysis_cycle','lifecycle_cycle')


def start_cycle(root,video,step,cycle_id,note=''):
    """Start one explicitly requested repeatable fixture cycle."""
    root=safe_root(root)
    if step not in CYCLES or not ID.fullmatch(cycle_id or ''):raise ValueError('Invalid cycle type or ID.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        inputs=_prereqs(con,root,video,graph,step);source=inputs['human_publication_action_event']
        eid=event(con,video,step,'explicit_cycle_start',cycle_id=cycle_id,note=note,inputs=inputs)
        con.execute('INSERT INTO fixture_video_cycles VALUES(?,?,?,?,?,?,?,?,?)',
                    (video,step,cycle_id,'in_progress',None,None,eid,source,None))
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def submit_cycle(root,video,step,cycle_id,source_file):
    root=safe_root(root)
    if step not in CYCLES or not ID.fullmatch(cycle_id or ''):raise ValueError('Invalid cycle type or ID.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        row=con.execute('SELECT * FROM fixture_video_cycles WHERE video_id=? AND step=? AND cycle_id=?',(video,step,cycle_id)).fetchone()
        if not row or row['state'] not in ('in_progress','changes_requested'):raise ValueError('Cycle cannot accept a submission.')
        inputs=_prereqs(con,root,video,graph,step)
        if row['source_event']!=inputs['human_publication_action_event']:raise ValueError('Cycle publication evidence changed; review is required.')
        rel=graph['workflow']['artifact_root'].format(video_id=video)+'/'+graph['steps'][step]['output'].format(cycle_id=cycle_id)
        expected=safe_path(root,rel);source=Path(source_file)
        if source.is_symlink() or not source.is_file() or source.resolve()!=expected.resolve() or source.stat().st_size>MAX_ARTIFACT:
            raise ValueError('Submit the expected bounded working file.')
        data=source.read_bytes()
        if not data:raise ValueError('Empty cycle artifact.')
        key=step+'__'+cycle_id
        version=con.execute('SELECT COALESCE(MAX(version),0)+1 FROM fixture_video_submissions WHERE video_id=? AND step=?',(video,key)).fetchone()[0]
        dest_rel=f'snapshots/video/{video}/{step}/{cycle_id}/v{version}-{uuid.uuid4().hex[:12]}-{source.name}'
        dest=safe_path(root,dest_rel);dest.parent.mkdir(parents=True,exist_ok=True);dest=safe_path(root,dest_rel)
        with dest.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
        cur=con.execute('INSERT INTO fixture_video_submissions(video_id,step,version,snapshot_path,sha256,input_submissions,created_at) VALUES(?,?,?,?,?,?,?)',
                        (video,key,version,dest_rel,sha(data),dump(inputs),now()))
        con.execute("UPDATE fixture_video_cycles SET state='awaiting_review',latest_submission=? WHERE video_id=? AND step=? AND cycle_id=?",(cur.lastrowid,video,step,cycle_id))
        event(con,video,step,'cycle_submission',cur.lastrowid,cycle_id=cycle_id,sha256=sha(data),inputs=inputs)
        con.commit();return {'submission_id':cur.lastrowid,'version':version,'snapshot_path':dest_rel,'sha256':sha(data)}
    except Exception:
        con.rollback();raise
    finally:con.close()


def decide_cycle(root,video,step,cycle_id,submission_id,decision,selected_option=None,note=''):
    root=safe_root(root)
    if step not in CYCLES or not ID.fullmatch(cycle_id or '') or decision not in ('approve','changes','reject','reaffirm'):
        raise ValueError('Unsupported cycle decision.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        row=con.execute('SELECT * FROM fixture_video_cycles WHERE video_id=? AND step=? AND cycle_id=?',(video,step,cycle_id)).fetchone()
        if not row:raise ValueError('Unknown cycle.')
        last=con.execute('SELECT event_type FROM fixture_video_events WHERE id=?',(row['decision_event'],)).fetchone()
        if last and last['event_type']=='resume_cycle_for_review' and decision=='reaffirm':
            raise ValueError('A reopened rejected cycle requires changes, not reaffirmation.')
        eligible=(row['state']=='awaiting_review' and decision in ('approve','changes','reject')) or (row['state']=='needs_review' and decision in ('reaffirm','changes','reject'))
        expected=row['approved_submission'] if decision=='reaffirm' else row['latest_submission']
        if not eligible or type(submission_id) is not int or submission_id!=expected:raise ValueError('Decision must name the eligible exact cycle submission.')
        sub=_snapshot(con,root,submission_id);current=_prereqs(con,root,video,graph,step)
        if decision=='approve' and json.loads(sub['input_submissions'])!=current:raise ValueError('Cycle inputs changed; revise or reaffirm.')
        if step=='lifecycle_cycle' and decision=='approve':
            if selected_option not in graph['steps'][step]['options']:raise ValueError('Select an exact lifecycle option.')
        elif selected_option is not None:raise ValueError('Option selection applies only to lifecycle approval.')
        if decision=='reaffirm' and step=='lifecycle_cycle' and not row['selected_option']:raise ValueError('A prior lifecycle selection is required.')
        selected=selected_option if decision=='approve' else row['selected_option']
        eid=event(con,video,step,decision,submission_id,cycle_id=cycle_id,selected_option=selected,note=note,inputs=current)
        if decision in ('approve','reaffirm'):
            con.execute("UPDATE fixture_video_cycles SET state='approved',approved_submission=?,decision_event=?,source_event=?,selected_option=? WHERE video_id=? AND step=? AND cycle_id=?",(submission_id,eid,current['human_publication_action_event'],selected,video,step,cycle_id))
        elif decision=='changes':
            con.execute("UPDATE fixture_video_cycles SET state='changes_requested',decision_event=?,source_event=? WHERE video_id=? AND step=? AND cycle_id=?",(eid,current['human_publication_action_event'],video,step,cycle_id))
        else:
            con.execute("UPDATE fixture_video_cycles SET state='rejected',decision_event=? WHERE video_id=? AND step=? AND cycle_id=?",(eid,video,step,cycle_id))
            con.execute("UPDATE fixture_videos SET status='paused' WHERE video_id=?",(video,))
        if step=='lifecycle_cycle':_flag_derived_dependents(con,video,'Source lifecycle decision changed.',cycle_id)
        elif decision=='reject':_flag_derived_dependents(con,video,'Source video paused after cycle rejection.')
        con.commit();return eid
    except Exception:
        con.rollback();raise
    finally:con.close()


def _distribution_context(con,root,video,graph,cycle_id):
    """Verify the exact current plan, publication and package for a fixture action."""
    row=con.execute("SELECT * FROM fixture_video_cycles WHERE video_id=? AND step='distribution_cycle' AND cycle_id=?",(video,cycle_id)).fetchone()
    if not row or row['state']!='approved' or not row['approved_submission'] or not row['decision_event']:
        raise ValueError('An approved distribution cycle is required.')
    current=_prereqs(con,root,video,graph,'distribution_cycle')
    if row['source_event']!=current.get('human_publication_action_event'):
        raise ValueError('Distribution plan refers to stale publication evidence.')
    plan=_snapshot(con,root,row['approved_submission'])
    if plan['video_id']!=video or plan['step']!='distribution_cycle__'+cycle_id:
        raise ValueError('Distribution plan submission mismatch.')
    decision=con.execute('SELECT * FROM fixture_video_events WHERE id=? AND video_id=?',(row['decision_event'],video)).fetchone()
    if not decision:raise ValueError('Distribution decision is missing.')
    details=json.loads(decision['details'])
    if (decision['step']!='distribution_cycle' or decision['event_type'] not in ('approve','reaffirm') or
        decision['actor']!='channel-leader' or decision['submission_id']!=plan['id'] or
        details.get('cycle_id')!=cycle_id or details.get('inputs')!=current):
        raise ValueError('Distribution plan decision does not cover the current source.')
    package_inputs=_package_inputs(con,root,video,graph)
    pkgrow=con.execute("SELECT * FROM fixture_video_steps WHERE video_id=? AND step='publishing_package'",(video,)).fetchone()
    if not pkgrow or pkgrow['state']!='approved' or not pkgrow['approved_submission'] or not pkgrow['decision_event']:
        raise ValueError('The approved publishing package is not current.')
    package=_snapshot(con,root,pkgrow['approved_submission'])
    _validate_package_manifest(con,root,package,package_inputs)
    return {'plan_submission':plan['id'],'plan_sha256':plan['sha256'],
            'plan_decision_event':decision['id'],'publication_event':row['source_event'],
            'package_submission':package['id'],'package_sha256':package['sha256'],
            'package_decision_event':pkgrow['decision_event']}


def authorize_distribution_action(root,video,cycle_id,plan_submission_id,plan_decision_event_id,
                                  action,performer,platform_account,scope):
    """Record a single explicit human distribution authorization; take no action."""
    root=safe_root(root)
    if not isinstance(cycle_id,str) or not ID.fullmatch(cycle_id):raise ValueError('Invalid distribution cycle ID.')
    if type(plan_submission_id) is not int or plan_submission_id<=0 or type(plan_decision_event_id) is not int or plan_decision_event_id<=0:
        raise ValueError('Specify the exact plan submission and decision event.')
    if action not in ('share','crosspost','promotion'):raise ValueError('Unsupported distribution action.')
    if any(not isinstance(x,str) or not x.strip() or len(x)>200 for x in (performer,platform_account)):
        raise ValueError('Specify a performer and platform account, without credentials.')
    if (not isinstance(scope,dict) or set(scope)!={'destination','content','timing'} or
        not isinstance(scope['destination'],str) or not scope['destination'].strip() or len(scope['destination'])>500 or
        not isinstance(scope['content'],str) or not scope['content'].strip() or len(scope['content'])>10000 or
        (scope['timing'] is not None and (not isinstance(scope['timing'],str) or len(scope['timing'])>200))):
        raise ValueError('Specify bounded destination, exact content and timing; do not include credentials.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        context=_distribution_context(con,root,video,graph,cycle_id)
        if context['plan_submission']!=plan_submission_id or context['plan_decision_event']!=plan_decision_event_id:
            raise ValueError('Authorization must name the current exact plan and decision.')
        eid=event(con,video,'distribution_cycle','distribution_authorization',plan_submission_id,
                  cycle_id=cycle_id,action=action,performer=performer,platform_account=platform_account,scope=scope,context=context)
        cur=con.execute('''INSERT INTO fixture_video_distribution_actions
          (video_id,cycle_id,action,performer,platform_account,scope,plan_submission,plan_decision_event,
           publication_event,package_submission,package_decision_event,authorization_event,outcome)
          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
          (video,cycle_id,action,performer,platform_account,dump(scope),plan_submission_id,plan_decision_event_id,
           context['publication_event'],context['package_submission'],context['package_decision_event'],eid,'not_started'))
        con.commit();return {'action_id':cur.lastrowid,'authorization_event':eid,'context':context}
    except Exception:
        con.rollback();raise
    finally:con.close()


def _distribution_action_current(con,root,video,graph,action):
    context=_distribution_context(con,root,video,graph,action['cycle_id'])
    fields=('plan_submission','plan_decision_event','publication_event','package_submission','package_decision_event')
    if any(action[f]!=context[f] for f in fields):raise ValueError('Distribution authorization is stale.')
    ev=con.execute('SELECT * FROM fixture_video_events WHERE id=? AND video_id=?',(action['authorization_event'],video)).fetchone()
    if not ev:raise ValueError('Distribution authorization event is missing.')
    details=json.loads(ev['details'])
    if (ev['step']!='distribution_cycle' or ev['event_type']!='distribution_authorization' or ev['actor']!='channel-leader' or
        ev['submission_id']!=action['plan_submission'] or details.get('context')!=context or
        details.get('cycle_id')!=action['cycle_id'] or details.get('action')!=action['action'] or
        details.get('performer')!=action['performer'] or details.get('platform_account')!=action['platform_account'] or
        details.get('scope')!=json.loads(action['scope'])):
        raise ValueError('Distribution authorization provenance mismatch.')
    return context


def check_distribution_action(root,video,action_id):
    """Check a pending fixture authorization; reconciliation may persist stale flags."""
    root=safe_root(root)
    if type(action_id) is not int or action_id<=0:raise ValueError('Invalid action ID.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Video needs review of parent changes.')
        con.execute('BEGIN IMMEDIATE');graph=_ready(con,root,video)
        action=con.execute('SELECT * FROM fixture_video_distribution_actions WHERE id=? AND video_id=?',(action_id,video)).fetchone()
        if not action or action['outcome']!='not_started':raise ValueError('Action is unknown or already reported.')
        context=_distribution_action_current(con,root,video,graph,action)
        con.commit();return {'action_id':action_id,'context':context,'scope':json.loads(action['scope']),
                             'performer':action['performer'],'platform_account':action['platform_account'],'action':action['action']}
    except Exception:
        con.rollback();raise
    finally:con.close()


def record_distribution_action(root,video,action_id,outcome,evidence=''):
    """Record a human report, including when its prior authorization became stale."""
    root=safe_root(root)
    if type(action_id) is not int or action_id<=0 or outcome not in ('completed','failed','unverified'):
        raise ValueError('Invalid action ID or outcome.')
    if not isinstance(evidence,str) or len(evidence)>5000 or (outcome=='completed' and not evidence.strip()):
        raise ValueError('A completed human action requires bounded recorded evidence.')
    con=open_db(root)
    try:
        reconcile(root,con,video)
        con.execute('BEGIN IMMEDIATE');check_pin(root,con);_get_video(con,video)
        action=con.execute('SELECT * FROM fixture_video_distribution_actions WHERE id=? AND video_id=?',(action_id,video)).fetchone()
        if not action or action['outcome']!='not_started':raise ValueError('Action is unknown or already reported.')
        issue=None
        try:
            graph=_ready(con,root,video)
            _distribution_action_current(con,root,video,graph,action)
        except ValueError as exc:issue=str(exc)
        eid=event(con,video,'distribution_cycle','distribution_action_outcome',action['plan_submission'],
                  action_id=action_id,cycle_id=action['cycle_id'],outcome=outcome,evidence=evidence,
                  evidence_source='human_reported_not_independently_verified',verification_issue=issue)
        con.execute('UPDATE fixture_video_distribution_actions SET outcome=?,evidence=?,verification_issue=?,outcome_event=? WHERE id=?',
                    (outcome,evidence,issue,eid,action_id))
        con.commit();return {'event_id':eid,'verification_issue':issue,'evidence_source':'human_reported_not_independently_verified'}
    except Exception:
        con.rollback();raise
    finally:con.close()

def resume_rejected_cycle(root,video,step,cycle_id,submission_id,note):
    """Reopen exactly one rejected cycle for review, without approving it."""
    root=safe_root(root)
    if step not in CYCLES or not isinstance(cycle_id,str) or not ID.fullmatch(cycle_id):
        raise ValueError('Specify a valid cycle type and ID.')
    if type(submission_id) is not int or submission_id<=0 or not isinstance(note,str) or not note.strip():
        raise ValueError('The exact rejected cycle submission and a resume note are required.')
    con=open_db(root)
    try:
        if reconcile(root,con,video):raise ValueError('Parent source changed or is unavailable; review it first.')
        con.execute('BEGIN IMMEDIATE');_ready(con,root,video,allow_paused=True)
        if _get_video(con,video)['status']!='paused':raise ValueError('Video is not paused.')
        row=con.execute('SELECT * FROM fixture_video_cycles WHERE video_id=? AND step=? AND cycle_id=?',(video,step,cycle_id)).fetchone()
        if not row or row['state']!='rejected' or row['latest_submission']!=submission_id:
            raise ValueError('Specify the current rejected cycle submission.')
        others=con.execute("SELECT 1 FROM fixture_video_steps WHERE video_id=? AND state='rejected' LIMIT 1",(video,)).fetchone()
        cycles=con.execute("SELECT 1 FROM fixture_video_cycles WHERE video_id=? AND state='rejected' AND NOT (step=? AND cycle_id=?) LIMIT 1",(video,step,cycle_id)).fetchone()
        if others or cycles:raise ValueError('Other rejected work requires separate recovery.')
        sub=_snapshot(con,root,submission_id)
        if sub['video_id']!=video or sub['step']!=step+'__'+cycle_id:raise ValueError('Wrong cycle submission.')
        rejection=con.execute('SELECT * FROM fixture_video_events WHERE id=? AND video_id=?',(row['decision_event'],video)).fetchone()
        if (not rejection or rejection['event_type']!='reject' or rejection['step']!=step or
            rejection['submission_id']!=submission_id or json.loads(rejection['details']).get('cycle_id')!=cycle_id):
            raise ValueError('The rejection event does not match this cycle submission.')
        eid=event(con,video,step,'resume_cycle_for_review',submission_id,cycle_id=cycle_id,note=note,
                  previous_source_event=row['source_event'],requires_changes_decision=True)
        # The report and its old source remain intact. A separate changes decision
        # under the current confirmed publication must precede resubmission.
        con.execute("UPDATE fixture_video_cycles SET state='needs_review',decision_event=? WHERE video_id=? AND step=? AND cycle_id=?",(eid,video,step,cycle_id))
        con.execute("UPDATE fixture_videos SET status='active' WHERE video_id=?",(video,))
        con.commit();return {'event_id':eid,'requires_changes_decision':True,'approval_or_authorization_granted':False}
    except Exception:
        con.rollback();raise
    finally:con.close()


def history(root,video):
    root=safe_root(root);con=open_db(root)
    try:
        reconcile(root,con,video)
        _get_video(con,video)
        return [dict(r) for r in con.execute('SELECT * FROM fixture_video_events WHERE video_id=? ORDER BY id',(video,))]
    finally:con.close()


def status(root,video):
    root=safe_root(root);con=open_db(root)
    try:
        reason=reconcile(root,con,video)
        row=_get_video(con,video)
        cycles=[dict(r) for r in con.execute('SELECT * FROM fixture_video_cycles WHERE video_id=? ORDER BY step,cycle_id',(video,))]
        actions=[dict(r) for r in con.execute('SELECT * FROM fixture_video_actions WHERE video_id=? ORDER BY id',(video,))]
        distribution_actions=[dict(r) for r in con.execute('SELECT * FROM fixture_video_distribution_actions WHERE video_id=? ORDER BY id',(video,))]
        source=con.execute('SELECT * FROM fixture_video_derived_sources WHERE child_video=?',(video,)).fetchone()
        derived_source=dict(source) if source else None
        if derived_source:derived_source['context']=json.loads(derived_source.pop('context_json'))
        children=[r['child_video'] for r in con.execute('SELECT child_video FROM fixture_video_derived_sources WHERE source_video=? ORDER BY child_video',(video,))]
        return {'video_id':video,'status':row['status'],'parent_issue':reason,'derived_source':derived_source,'derived_children':children,
                'steps':_states(con,video),'cycles':cycles,'human_actions':actions,'distribution_actions':distribution_actions,'fixture_only':True,
                'backup_reminders':{moment:backup_reminder(moment) for moment in
                    ('after_approval','before_replace_or_delete','before_major_revisit','before_publication','after_publication','before_distribution','after_distribution')}}
    finally:con.close()
