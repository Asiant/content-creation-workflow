#!/usr/bin/env python3
"""Small human-led workflow helper. Requires PyYAML; does not run AI agents."""
import argparse
import hashlib
import json
import re
import sqlite3
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

try:
    import yaml
except ImportError:
    sys.exit('PyYAML is required: python3 -m pip install PyYAML')
from workflow_log import connect
from branding_review import copy_items, validate_selection, validate_manifest, ITEMS, COMPONENTS
from ideation_review import workbook_ideas
from framework_paths import resolve_ideas_root

ROOT = Path(__file__).resolve().parent  # Runtime code directory.
# Temporary legacy test teams keep a standalone workflow/ layout. Installed
# framework teams keep runtime code and immutable reviewed definitions separate.
FRAMEWORK_LAYOUT = ROOT.name == 'runtime' and ROOT.parent.name == 'framework'
PROJECT_ROOT = ROOT.parent.parent if FRAMEWORK_LAYOUT else ROOT.parent
VERSIONS_ROOT = (ROOT.parent/'workflows' if FRAMEWORK_LAYOUT else ROOT/'workflow-versions').resolve()
SNAP_ROOT = None
OUTPUT_ROOT = None
IDEA_ROOT = None
RUN_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS helper_runs (
 run_id TEXT PRIMARY KEY, graph_version TEXT NOT NULL, graph_sha256 TEXT NOT NULL,
 graph_yaml TEXT NOT NULL, paused INTEGER NOT NULL DEFAULT 0,
 pause_reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS helper_steps (
 run_id TEXT NOT NULL REFERENCES helper_runs(run_id), step TEXT NOT NULL,
 state TEXT NOT NULL, latest_submission INTEGER, approved_submission INTEGER,
 PRIMARY KEY(run_id, step));
CREATE TABLE IF NOT EXISTS helper_submissions (
 id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, step TEXT NOT NULL,
 version INTEGER NOT NULL, original_path TEXT NOT NULL, snapshot_path TEXT NOT NULL,
 sha256 TEXT NOT NULL, input_versions TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(run_id, step, version),
 FOREIGN KEY(run_id, step) REFERENCES helper_steps(run_id, step));
CREATE TABLE IF NOT EXISTS helper_copy_reviews (
 id INTEGER PRIMARY KEY AUTOINCREMENT, submission_id INTEGER NOT NULL REFERENCES helper_submissions(id),
 item TEXT NOT NULL, content_sha256 TEXT NOT NULL, source_review_id INTEGER REFERENCES helper_copy_reviews(id),
 event_id INTEGER NOT NULL REFERENCES events(id), UNIQUE(submission_id, item));
CREATE TABLE IF NOT EXISTS helper_name_selections (
 submission_id INTEGER PRIMARY KEY REFERENCES helper_submissions(id), selected_name TEXT NOT NULL,
 event_id INTEGER NOT NULL REFERENCES events(id));
CREATE TABLE IF NOT EXISTS helper_ideation_rounds (
 run_id TEXT NOT NULL REFERENCES helper_runs(run_id), round_id TEXT NOT NULL,
 state TEXT NOT NULL, review_origin TEXT, latest_submission INTEGER REFERENCES helper_submissions(id),
 selected_submission INTEGER REFERENCES helper_submissions(id), input_versions TEXT NOT NULL, created_at TEXT NOT NULL,
 PRIMARY KEY(run_id, round_id));
CREATE TABLE IF NOT EXISTS helper_ideation_submissions (
 submission_id INTEGER PRIMARY KEY REFERENCES helper_submissions(id), run_id TEXT NOT NULL, round_id TEXT NOT NULL,
 FOREIGN KEY(run_id,round_id) REFERENCES helper_ideation_rounds(run_id,round_id));
CREATE TABLE IF NOT EXISTS helper_ideation_selections (
 id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, round_id TEXT NOT NULL,
 submission_id INTEGER NOT NULL REFERENCES helper_submissions(id), selected_ids TEXT NOT NULL,
 event_id INTEGER NOT NULL REFERENCES events(id), input_versions TEXT NOT NULL,
 FOREIGN KEY(run_id,round_id) REFERENCES helper_ideation_rounds(run_id,round_id));
'''


def now():
    return datetime.now(timezone.utc).isoformat()


def event(con, run, typ, step, actor, decision=None, artifact=None, version=None, next_step=None, details=None):
    t = now()
    cur=con.execute('''INSERT INTO events(run_id,event_type,step,actor,decision,artifact,
      artifact_version,next_step,occurred_at,occurred_date,details,source)
      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
      (run,typ,step,actor,decision,artifact,str(version) if version is not None else None,
       next_step,t,t[:10],json.dumps(details or {},ensure_ascii=False,sort_keys=True), 'workflow_helper.py'))
    return cur.lastrowid


def validate(graph):
    if not isinstance(graph,dict) or not isinstance(graph.get('workflow'),dict) or not isinstance(graph.get('steps'),dict):
        raise ValueError('Invalid graph structure.')
    steps = graph['steps']; entries = graph['workflow'].get('entry_steps',[])
    if not entries: raise ValueError('Graph has no entry steps.')
    for name,s in steps.items():
        if not isinstance(s,dict) or s.get('type') not in ('runnable','placeholder'):
            raise ValueError(f'Invalid step: {name}')
        if s['type']=='runnable' and not s.get('output',{}).get('artifact'):
            raise ValueError(f'Missing output for {name}')
        for ref in s.get('prerequisites',[])+s.get('approved_next',[]):
            if ref not in steps: raise ValueError(f'Unknown step {ref} referenced by {name}')
        if name in s.get('prerequisites',[]): raise ValueError(f'Self-dependency: {name}')
    if any(e not in steps or steps[e]['type']!='runnable' or steps[e].get('prerequisites') for e in entries):
        raise ValueError('Entry steps must be runnable and have no prerequisites.')
    # Reject prerequisite cycles; revisit is a decision, not a prerequisite edge.
    seen, visiting = set(), set()
    def visit(name):
        if name in visiting: raise ValueError('Cyclic prerequisites.')
        if name in seen: return
        visiting.add(name)
        for p in steps[name].get('prerequisites',[]): visit(p)
        visiting.remove(name); seen.add(name)
    for name in steps: visit(name)
    return graph


def verify_guidance(graph, graph_path):
    ref=graph['workflow'].get('guidance')
    if not isinstance(ref,dict) or ref.get('required') is not True or ref.get('path_base')!='graph_directory':
        raise ValueError('Missing required guidance reference.')
    rel=Path(ref.get('path',''))
    if rel.is_absolute() or not rel.parts or '..' in rel.parts:
        raise ValueError('Unsafe guidance path.')
    parent=graph_path.parent.resolve()
    path=(parent/rel).resolve()
    if not path.is_relative_to(parent) or not path.is_file(): raise ValueError('Guidance is missing or outside graph directory.')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=ref.get('sha256'): raise ValueError('Guidance hash mismatch.')
    return path


def get_run(con, run):
    row=con.execute('SELECT * FROM helper_runs WHERE run_id=?',(run,)).fetchone()
    if not row: raise ValueError(f'Unknown workflow run: {run}')
    graph=validate(yaml.safe_load(row['graph_yaml']))
    if IDEA_ROOT is not None:
        path=IDEA_ROOT/'graph'/'workflow.yaml'
        if not path.resolve().is_relative_to(IDEA_ROOT) or not path.is_file(): raise ValueError('Pinned graph missing or unsafe.')
        raw=path.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=row['graph_sha256'] or raw.decode()!=row['graph_yaml']:
            raise ValueError('Pinned graph is missing or changed.')
        if str(graph['workflow']['version']) not in ('0.4.0','0.5.0'): raise ValueError('Unsupported idea graph version.')
        verify_guidance(graph,path)
        provenance=(IDEA_ROOT/'graph'/'approval-provenance.json').resolve()
        if not provenance.is_relative_to(IDEA_ROOT) or not provenance.is_file():
            raise ValueError('Graph approval provenance is missing or unsafe.')
        try:
            proof=json.loads(provenance.read_text(encoding='utf-8'))
            source=proof['event']
            local=con.execute("SELECT details FROM events WHERE run_id=? AND event_type='transition' AND step='workflow' ORDER BY id LIMIT 1",(run,)).fetchone()
            local_details=json.loads(local['details'])
            valid=(proof['graph_sha256']==row['graph_sha256'] and source['id']==local_details['graph_approval_event_id']
                and (source.get('run_id')=='team-design' or source.get('scope')=='framework-design') and source['event_type']=='decision' and source['actor']=='channel-leader'
                and source['decision']=='approved' and source['artifact_version']==row['graph_version']
                and row['graph_sha256'] in source['details'])
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            valid=False
        if not valid: raise ValueError('Graph approval provenance is invalid.')
    return row, graph


def states(con, run):
    return {r['step']:dict(r) for r in con.execute('SELECT * FROM helper_steps WHERE run_id=?',(run,))}


def missing(graph, st, step):
    return [p for p in graph['steps'][step].get('prerequisites',[]) if st[p]['state']!='approved']


def verify_prerequisites(con, graph, st, step):
    for name in graph['steps'][step].get('prerequisites', []):
        sid = st[name]['approved_submission']
        row = con.execute('SELECT snapshot_path, sha256 FROM helper_submissions WHERE id=?', (sid,)).fetchone()
        if not row:
            raise ValueError(f'Approved prerequisite has no snapshot: {name}')
        path = (SNAP_ROOT / row['snapshot_path']).resolve()
        if not path.is_relative_to(SNAP_ROOT): raise ValueError('Unsafe prerequisite snapshot path.')
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError(f'Approved prerequisite snapshot is missing or changed: {name}')


def setstate(con, run, step, state):
    con.execute('UPDATE helper_steps SET state=? WHERE run_id=? AND step=?',(state,run,step))


def require_unpaused(row):
    if row['paused']: raise ValueError('Workflow is paused. Explicitly resume or revisit a step first.')


def refresh(con, run, graph):
    """Activate eligible successors after their predecessor approvals, including joins."""
    st=states(con,run)
    incoming={n:[] for n in graph['steps']}
    for n,s in graph['steps'].items():
        for target in s.get('approved_next',[]): incoming[target].append(n)
    for name,s in graph['steps'].items():
        if not incoming[name] or not any(st[p]['state']=='approved' for p in incoming[name]) or missing(graph,st,name): continue
        if s.get('activation')=='leader_triggered':
            if st[name]['state']=='not_started':
                setstate(con,run,name,'available')
                event(con,run,'transition',name,'system',details={'reason':'prerequisites_satisfied_awaiting_leader_request'})
            continue
        if s['type']=='placeholder':
            if st[name]['state']=='not_started':
                # Placeholder represents a deliberately unimplemented phase.
                con.execute("UPDATE helper_runs SET paused=1,pause_reason=? WHERE run_id=?",(f'Awaiting design: {name}',run))
                event(con,run,'note',name,'system',details={'reason':'placeholder_reached'})
            continue
        if st[name]['state']=='not_started':
            setstate(con,run,name,'in_progress')
            event(con,run,'transition',name,'system',next_step=name,details={'reason':'prerequisites_satisfied'})


def descendants(graph, target):
    result=set(); changed=True
    while changed:
        changed=False
        for name,s in graph['steps'].items():
            if name!=target and name not in result and any(p==target or p in result for p in s.get('prerequisites',[])):
                result.add(name); changed=True
    return result



def verified_submission(con, sid):
    row=con.execute('SELECT * FROM helper_submissions WHERE id=?',(sid,)).fetchone()
    if not row: raise ValueError('Missing submission.')
    path=(SNAP_ROOT/row['snapshot_path']).resolve()
    if not path.is_relative_to(SNAP_ROOT) or not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest()!=row['sha256']:
        raise ValueError('Artifact snapshot is missing or changed.')
    return row, path.read_bytes()


def expected_brand_manifest(con, st):
    components={}
    for name in COMPONENTS:
        row,data=verified_submission(con,st[name]['approved_submission'])
        components[name]={'version':row['version'],'sha256':row['sha256']}
        if name=='channel_name':
            selected=con.execute('SELECT selected_name FROM helper_name_selections WHERE submission_id=?',(row['id'],)).fetchone()
            if not selected: raise ValueError('Approved name has no recorded selection.')
            components[name]['selected_name']=validate_selection(data,selected['selected_name'])
    copyrow,data=verified_submission(con,st['brand_copy']['approved_submission'])
    parsed=copy_items(data); copy={}
    for name in ITEMS:
        review=con.execute('SELECT * FROM helper_copy_reviews WHERE submission_id=? AND item=?',(copyrow['id'],name)).fetchone()
        if not review or review['content_sha256']!=parsed[name]['sha256']:
            raise ValueError('Missing or mismatched copy item approval: '+name)
        # Original approval provenance, not the later carry-forward's document.
        origin=review; seen=set()
        while origin['source_review_id']:
            if origin['id'] in seen: raise ValueError('Cyclic copy carry-forward provenance.')
            seen.add(origin['id'])
            origin=con.execute('SELECT * FROM helper_copy_reviews WHERE id=?',(origin['source_review_id'],)).fetchone()
            if not origin or origin['item']!=name or origin['content_sha256']!=review['content_sha256']:
                raise ValueError('Invalid copy carry-forward provenance.')
        source,_=verified_submission(con,origin['submission_id'])
        if source['run_id'] != copyrow['run_id'] or source['step'] != 'brand_copy':
            raise ValueError('Copy carry-forward references another run or step.')
        copy[name]={'source_version':source['version'],'source_document_sha256':source['sha256'],'content_sha256':review['content_sha256']}
    return {'components':components,'copy':copy}


ACTIVE_ROUND_STATES = ('in_progress','changes_requested','awaiting_review')
ROUND_RE = re.compile(r'^round-[0-9]{4,}$')


def find_round(con, run, round_id):
    if not round_id or not ROUND_RE.fullmatch(round_id): raise ValueError('A valid --round-id such as round-0001 is required.')
    row=con.execute('SELECT * FROM helper_ideation_rounds WHERE run_id=? AND round_id=?',(run,round_id)).fetchone()
    if not row: raise ValueError('Unknown ideation round: '+round_id)
    return row


def active_rounds(con, run, exclude=None):
    return [r for r in con.execute("SELECT * FROM helper_ideation_rounds WHERE run_id=? AND (state IN ('in_progress','changes_requested','awaiting_review') OR (state='needs_review' AND review_origin!='completed'))",(run,)) if r['round_id']!=exclude]


def check_ideation_ready(con,run,graph,st):
    if str(graph['workflow']['version'])!='0.5.0' or 'content_ideation' not in graph['steps']:
        raise ValueError('Ideation requires an idea created on the approved v0.5.0 graph; no migration is supported.')
    if st['content_ideation']['state']!='available' or missing(graph,st,'content_ideation'):
        raise ValueError('Ideation prerequisites are not approved or the phase is not available.')
    verify_prerequisites(con,graph,st,'content_ideation')


def flag_rounds(con, run):
    rows=con.execute("SELECT round_id FROM helper_ideation_rounds WHERE run_id=? AND state IN ('in_progress','changes_requested','awaiting_review','completed')",(run,)).fetchall()
    con.execute("UPDATE helper_ideation_rounds SET review_origin=state,state='needs_review' WHERE run_id=? AND state IN ('in_progress','changes_requested','awaiting_review','completed')",(run,))
    return [r['round_id'] for r in rows]


def submit_round(con, args, graph, st):
    check_ideation_ready(con,args.run,graph,st)
    row=find_round(con,args.run,args.round_id)
    if row['state'] not in ('in_progress','changes_requested'): raise ValueError('Round must be in progress or have changes requested.')
    src=Path(args.file).resolve()
    expected=(OUTPUT_ROOT/graph['steps']['content_ideation']['output']['artifact'].replace('{round_id}',row['round_id'])).resolve()
    if not expected.is_relative_to(OUTPUT_ROOT) or src!=expected or not src.is_file(): raise ValueError(f'Expected existing output file: {expected}')
    if src.stat().st_size>5*1024*1024: raise ValueError('Workbook exceeds 5 MiB.')
    data=src.read_bytes(); ids=workbook_ideas(data); sha=hashlib.sha256(data).hexdigest()
    version=con.execute("SELECT COALESCE(MAX(version),0)+1 FROM helper_submissions WHERE run_id=? AND step='content_ideation'",(args.run,)).fetchone()[0]
    dest=SNAP_ROOT/'snapshots'/'content_ideation'/row['round_id']/f'v{version}-{uuid.uuid4().hex[:12]}-{src.name}'
    if not dest.resolve().is_relative_to(SNAP_ROOT): raise ValueError('Unsafe snapshot destination.')
    dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
    inputs={n:st[n]['approved_submission'] for n in graph['steps']['content_ideation']['prerequisites']}
    cur=con.execute("INSERT INTO helper_submissions(run_id,step,version,original_path,snapshot_path,sha256,input_versions,created_at) VALUES(?,?,?,?,?,?,?,?)",(args.run,'content_ideation',version,src.relative_to(OUTPUT_ROOT).as_posix(),dest.relative_to(SNAP_ROOT).as_posix(),sha,json.dumps(inputs,sort_keys=True),now()))
    con.execute('INSERT INTO helper_ideation_submissions(submission_id,run_id,round_id) VALUES(?,?,?)',(cur.lastrowid,args.run,row['round_id']))
    con.execute("UPDATE helper_ideation_rounds SET state='awaiting_review',latest_submission=?,input_versions=?,review_origin=NULL WHERE run_id=? AND round_id=?",(cur.lastrowid,json.dumps(inputs,sort_keys=True),args.run,row['round_id']))
    event(con,args.run,'submission','content_ideation','agent',artifact=dest.relative_to(SNAP_ROOT).as_posix(),version=version,details={'round_id':row['round_id'],'sha256':sha,'idea_ids':ids,'input_submission_ids':inputs})
    print(f'Submitted {row["round_id"]} workbook v{version} (sha256 {sha}).')


def decide_round(con,args,graph,st):
    check_ideation_ready(con,args.run,graph,st)
    row=find_round(con,args.run,args.round_id); decision=args.decision
    if decision not in ('approve','changes','reject','reaffirm'): raise ValueError('Unsupported round decision.')
    if args.selected and decision!='approve': raise ValueError('--select is only valid for approving a round.')
    if row['state'] not in ('awaiting_review','needs_review'): raise ValueError('Round requires a submitted workbook or flagged output.')
    if row['state']=='needs_review' and decision=='approve': raise ValueError('Reaffirm a previously selected round or request changes.')
    if decision=='reaffirm' and (row['state']!='needs_review' or row['review_origin']!='completed'):
        raise ValueError('Only a previously completed, flagged round can be reaffirmed.')
    if decision=='changes' and active_rounds(con,args.run,exclude=row['round_id']): raise ValueError('Another ideation round is active.')
    sid=row['selected_submission'] if row['state']=='needs_review' and row['review_origin']=='completed' else row['latest_submission']
    inputs={n:st[n]['approved_submission'] for n in graph['steps']['content_ideation']['prerequisites']}
    if not sid:
        if row['state']!='needs_review' or decision not in ('changes','reject'):
            raise ValueError('No submitted workbook to review.')
        event(con,args.run,'decision','content_ideation','channel-leader',decision=('changes_requested' if decision=='changes' else 'rejected'),details={'round_id':row['round_id'],'note':args.note,'current_prerequisite_submission_ids':inputs,'reason':'interrupted_before_first_submission'})
        con.execute('UPDATE helper_ideation_rounds SET state=?,review_origin=NULL,input_versions=? WHERE run_id=? AND round_id=?',('changes_requested' if decision=='changes' else 'rejected',json.dumps(inputs,sort_keys=True),args.run,row['round_id']))
        if decision=='reject': con.execute('UPDATE helper_runs SET paused=1,pause_reason=? WHERE run_id=?',(f'Rejected ideation round: {row["round_id"]}; awaiting direction',args.run))
        print('Ideation round decision recorded.');return
    sub,data=verified_submission(con,sid); valid=workbook_ideas(data)
    if decision=='approve':
        selected=args.selected or []
        if not selected or len(set(selected))!=len(selected) or any(x not in valid for x in selected):
            raise ValueError('Select one or more unique exact idea IDs from the submitted workbook.')
    elif decision=='reaffirm':
        prior=con.execute('SELECT selected_ids FROM helper_ideation_selections WHERE run_id=? AND round_id=? AND submission_id=? ORDER BY id DESC LIMIT 1',(args.run,row['round_id'],sid)).fetchone()
        if not prior: raise ValueError('Prior selected ideas missing.')
        selected=json.loads(prior['selected_ids'])
        if not selected or len(set(selected))!=len(selected) or any(x not in valid for x in selected): raise ValueError('Prior selection is invalid.')
    else: selected=[]
    eid=event(con,args.run,'decision','content_ideation','channel-leader',decision={'approve':'approved','changes':'changes_requested','reject':'rejected','reaffirm':'reaffirmed'}[decision],artifact=sub['snapshot_path'],version=sub['version'],details={'round_id':row['round_id'],'selected_idea_ids':selected,'sha256':sub['sha256'],'note':args.note,'current_prerequisite_submission_ids':inputs})
    if decision in ('approve','reaffirm'):
        con.execute('INSERT INTO helper_ideation_selections(run_id,round_id,submission_id,selected_ids,event_id,input_versions) VALUES(?,?,?,?,?,?)',(args.run,row['round_id'],sid,json.dumps(selected),eid,json.dumps(inputs,sort_keys=True)))
        con.execute("UPDATE helper_ideation_rounds SET state='completed',review_origin=NULL,selected_submission=?,input_versions=? WHERE run_id=? AND round_id=?",(sid,json.dumps(inputs,sort_keys=True),args.run,row['round_id']))
    elif decision=='changes':
        con.execute("UPDATE helper_ideation_rounds SET state='changes_requested',review_origin=NULL WHERE run_id=? AND round_id=?",(args.run,row['round_id']))
    else:
        con.execute("UPDATE helper_ideation_rounds SET state='rejected',review_origin=NULL WHERE run_id=? AND round_id=?",(args.run,row['round_id']))
        con.execute('UPDATE helper_runs SET paused=1,pause_reason=? WHERE run_id=?',(f'Rejected ideation round: {row["round_id"]}; awaiting direction',args.run))
    print('Ideation round decision recorded.')

def main():
    global SNAP_ROOT, OUTPUT_ROOT, IDEA_ROOT
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='cmd',required=True)
    a=sub.add_parser('start'); a.add_argument('--graph'); a.add_argument('--display-name')
    a.add_argument('--expected-ideas-root',help=argparse.SUPPRESS)
    sub.add_parser('status'); sub.add_parser('history')
    a=sub.add_parser('submit'); a.add_argument('--step',required=True); a.add_argument('--file',required=True); a.add_argument('--round-id')
    a=sub.add_parser('decide'); a.add_argument('--step'); a.add_argument('--decision',required=True,choices=['approve','changes','reject','revisit','pause','resume','reaffirm']); a.add_argument('--target'); a.add_argument('--note',default=''); a.add_argument('--item'); a.add_argument('--name'); a.add_argument('--carry-forward',action='store_true'); a.add_argument('--round-id'); a.add_argument('--select',dest='selected',action='append')
    sub.add_parser('brand-manifest')
    a=sub.add_parser('ideation-start'); a.add_argument('--note',default='')
    for parser in sub.choices.values():
        group=parser.add_mutually_exclusive_group(required=True)
        group.add_argument('--idea',help='Idea folder slug under the configured ideas root')
        group.add_argument('--idea-dir',help='Existing idea directory (for example, after moving it)')
    args=p.parse_args()
    if args.idea:
        if not RUN_RE.fullmatch(args.idea): raise ValueError('Idea slug must be 1–64 letters, numbers, underscores, or hyphens.')
        base=resolve_ideas_root(PROJECT_ROOT)
        if args.cmd=='start' and args.expected_ideas_root and Path(args.expected_ideas_root)!=base:
            raise ValueError('Configured ideas root changed during initialization; no idea created.')
        path=base/args.idea
        if path.is_symlink() or not path.resolve().is_relative_to(base): raise ValueError('Unsafe idea path.')
        IDEA_ROOT=path.resolve()
    elif args.idea_dir:
        if args.cmd=='start': raise ValueError('Create a new idea using --idea, not --idea-dir.')
        IDEA_ROOT=Path(args.idea_dir).resolve()
    db_path=IDEA_ROOT/'workflow.db'
    if args.cmd!='start' and (not IDEA_ROOT.is_dir() or not db_path.is_file() or not db_path.resolve().is_relative_to(IDEA_ROOT)):
        raise ValueError('Idea directory or safe workflow.db not found; no database created.')
    if args.cmd=='start' and IDEA_ROOT.exists(): raise ValueError('Idea already exists; refusing to overwrite.')
    if args.cmd=='start':
        display=args.display_name or args.idea
        if '\n' in display or '\r' in display or not display.strip(): raise ValueError('Display name must be a single nonempty line.')
    args.run='idea'  # Internal database key; the user addresses the idea.
    SNAP_ROOT=OUTPUT_ROOT=IDEA_ROOT

    # Check a real leader-approved, exact framework graph before creating an idea.
    graphpath=None; approved=None; raw=None; sha=None; graph=None
    if args.cmd=='start':
        graph_arg=args.graph or 'workflow-versions/workflow-0.5.0.yaml'
        # Retain the recorded logical path in historical receipts even when the
        # reviewed byte-identical files live in the new framework directory.
        prefix='workflow-versions/'
        if not graph_arg.startswith(prefix):raise ValueError('Graph must name a reviewed workflow version.')
        graphpath=(VERSIONS_ROOT/graph_arg[len(prefix):]).resolve()
        if not graphpath.is_relative_to(VERSIONS_ROOT): raise ValueError('Graph must be inside the reviewed workflows directory.')
        raw=graphpath.read_bytes(); sha=hashlib.sha256(raw).hexdigest(); graph=validate(yaml.safe_load(raw))
        version=str(graph['workflow']['version']); rel=prefix+graphpath.relative_to(VERSIONS_ROOT).as_posix()
        if version not in ('0.4.0','0.5.0'):
            raise ValueError('Unsupported graph version for this mode: '+version)
        verify_guidance(graph,graphpath)
        approval_path=graphpath.with_suffix('.approval.json').resolve()
        if not approval_path.is_relative_to(VERSIONS_ROOT) or not approval_path.is_file():
            raise ValueError('Graph approval record is missing or unsafe.')
        try:
            proof=json.loads(approval_path.read_text(encoding='utf-8'))
            approved=proof['event']
            valid=(proof['graph_sha256']==sha and (approved.get('run_id')=='team-design' or approved.get('scope')=='framework-design')
                and approved['event_type']=='decision' and approved['decision']=='approved'
                and approved['actor']=='channel-leader' and approved['artifact']==rel
                and approved['artifact_version']==version and sha in approved['details']
                and graph['workflow'].get('status')=='approved')
        except (KeyError, TypeError, json.JSONDecodeError):
            valid=False
        if not valid: raise ValueError('Exact graph version/hash has not been recorded as approved.')
    if args.cmd=='start':
        IDEA_ROOT.mkdir(parents=True,exist_ok=False)
        graph_dest=IDEA_ROOT/'graph'/'workflow.yaml'; graph_dest.parent.mkdir()
        graph_dest.write_bytes(raw)
        guide_dest=graph_dest.parent / graph['workflow']['guidance']['path']
        guide_dest.parent.mkdir(parents=True,exist_ok=True)
        guide_dest.write_bytes(verify_guidance(graph,graphpath).read_bytes())
        (graph_dest.parent/'approval-provenance.json').write_text(json.dumps(proof,indent=2,ensure_ascii=False)+'\n')
        (IDEA_ROOT/'idea.md').write_text('# '+display+'\n\nGraph: `graph/workflow.yaml` (v'+version+').\n',encoding='utf-8')
        for folder in ('01-strategy','02-research','03-branding','snapshots'): (IDEA_ROOT/folder).mkdir()
        if version=='0.5.0': (IDEA_ROOT/'04-ideation').mkdir()
    con=connect(IDEA_ROOT/'workflow.db'); con.executescript(SCHEMA); con.execute('PRAGMA busy_timeout=5000')
    try:
        con.execute('BEGIN IMMEDIATE')
        if args.cmd=='start':
            if con.execute('SELECT 1 FROM helper_runs WHERE run_id=?',(args.run,)).fetchone(): raise ValueError('Run already exists.')
            con.execute('INSERT INTO helper_runs(run_id,graph_version,graph_sha256,graph_yaml,created_at) VALUES(?,?,?,?,?)',(args.run,version,sha,raw.decode(),now()))
            for name in graph['steps']:
                state='in_progress' if name in graph['workflow']['entry_steps'] else 'not_started'
                con.execute('INSERT INTO helper_steps(run_id,step,state) VALUES(?,?,?)',(args.run,name,state))
            event(con,args.run,'transition','workflow','system',details={'action':'started','graph_version':version,'graph_sha256':sha,'entry_steps':graph['workflow']['entry_steps'],'graph_approval_event_id':approved['id']})
            print(f'Started idea {IDEA_ROOT} with graph {version}.')
        elif args.cmd=='ideation-start':
            run,graph=get_run(con,args.run); require_unpaused(run);st=states(con,args.run)
            check_ideation_ready(con,args.run,graph,st)
            if active_rounds(con,args.run): raise ValueError('An ideation round is already active.')
            existing=con.execute('SELECT count(*) FROM helper_ideation_rounds WHERE run_id=?',(args.run,)).fetchone()[0]
            round_id=f'round-{existing+1:04d}'
            directory=(IDEA_ROOT/'04-ideation'/round_id).resolve()
            if not directory.is_relative_to(IDEA_ROOT): raise ValueError('Unsafe round directory.')
            directory.mkdir(parents=True,exist_ok=False)
            inputs={n:st[n]['approved_submission'] for n in graph['steps']['content_ideation']['prerequisites']}
            con.execute('INSERT INTO helper_ideation_rounds(run_id,round_id,state,input_versions,created_at) VALUES(?,?,?,?,?)',(args.run,round_id,'in_progress',json.dumps(inputs,sort_keys=True),now()))
            event(con,args.run,'decision','content_ideation','channel-leader',details={'action':'start_round','round_id':round_id,'note':args.note,'input_submission_ids':inputs})
            print('Started ideation '+round_id+'.')
        elif args.cmd=='history':
            get_run(con,args.run)
            rows=con.execute('SELECT * FROM events WHERE run_id=? ORDER BY id',(args.run,)).fetchall()
            print(json.dumps([dict(r) for r in rows],indent=2,ensure_ascii=False))
        elif args.cmd=='status':
            run,graph=get_run(con,args.run); st=states(con,args.run); info=[]
            for name,s in graph['steps'].items():
                row=st[name]; miss=missing(graph,st,name)
                item={'step':name,'role':s.get('role'),'state':row['state'],'missing_prerequisites':miss,'type':s['type']}
                for k in ('latest_submission','approved_submission'):
                    if row[k]:
                        r=con.execute('SELECT version,snapshot_path,sha256,input_versions FROM helper_submissions WHERE id=?',(row[k],)).fetchone()
                        item[k]=dict(r) if r else None
                if name=='brand_copy' and row['latest_submission']:
                    item['copy_reviews']=[dict(x) for x in con.execute('SELECT item,content_sha256,source_review_id,event_id FROM helper_copy_reviews WHERE submission_id=? ORDER BY item',(row['latest_submission'],))]
                if name=='channel_name' and row['approved_submission']:
                    selection=con.execute('SELECT selected_name,event_id FROM helper_name_selections WHERE submission_id=?',(row['approved_submission'],)).fetchone()
                    item['name_selection']=dict(selection) if selection else None
                info.append(item)
            rounds=[]
            for r in con.execute('SELECT * FROM helper_ideation_rounds WHERE run_id=? ORDER BY round_id',(args.run,)):
                item=dict(r)
                if item['latest_submission']:
                    sub=con.execute('SELECT version,snapshot_path,sha256 FROM helper_submissions WHERE id=?',(item['latest_submission'],)).fetchone()
                    item['latest_workbook']=dict(sub) if sub else None
                selections=con.execute('SELECT selected_ids,event_id,submission_id FROM helper_ideation_selections WHERE run_id=? AND round_id=? ORDER BY id',(args.run,item['round_id'])).fetchall()
                item['selection_history']=[{'idea_ids':json.loads(x['selected_ids']),'event_id':x['event_id'],'submission_id':x['submission_id']} for x in selections]
                rounds.append(item)
            print(json.dumps({'idea':IDEA_ROOT.name,'graph_version':run['graph_version'],'paused':bool(run['paused']),'pause_reason':run['pause_reason'],'steps':info,'ideation_rounds':rounds},indent=2,ensure_ascii=False))
        elif args.cmd=='brand-manifest':
            run,graph=get_run(con,args.run); st=states(con,args.run)
            if missing(graph,st,'brand_package'): raise ValueError('Package prerequisites are not approved.')
            verify_prerequisites(con,graph,st,'brand_package')
            print(json.dumps(expected_brand_manifest(con,st),indent=2,ensure_ascii=False))
        elif args.cmd=='submit':
            run,graph=get_run(con,args.run); require_unpaused(run); st=states(con,args.run)
            if args.step not in graph['steps'] or graph['steps'][args.step]['type']!='runnable': raise ValueError('Unknown or non-runnable step.')
            if args.step=='content_ideation':
                submit_round(con,args,graph,st);con.commit();return
            if args.round_id: raise ValueError('--round-id only applies to content_ideation.')
            if st[args.step]['state'] not in ('in_progress','changes_requested'): raise ValueError('Step must be in progress or have changes requested.')
            if missing(graph,st,args.step): raise ValueError('Step prerequisites are not approved.')
            verify_prerequisites(con,graph,st,args.step)
            src=Path(args.file).resolve(); expected=(OUTPUT_ROOT / graph['steps'][args.step]['output']['artifact']).resolve()
            if not expected.is_relative_to(OUTPUT_ROOT) or src!=expected or not src.is_file(): raise ValueError(f'Expected existing output file: {expected}')
            data=src.read_bytes(); sha=hashlib.sha256(data).hexdigest()
            if args.step=='brand_copy': copy_items(data)
            if args.step=='channel_name':
                from branding_review import shortlist_names
                shortlist_names(data)
            if args.step=='brand_package': validate_manifest(data,expected_brand_manifest(con,st))
            version=con.execute('SELECT COALESCE(MAX(version),0)+1 FROM helper_submissions WHERE run_id=? AND step=?',(args.run,args.step)).fetchone()[0]
            # A unique filename prevents collisions from a failed transaction; orphan files are harmless.
            dest=SNAP_ROOT/'snapshots'/args.step/f'v{version}-{uuid.uuid4().hex[:12]}-{src.name}'
            if not dest.resolve().is_relative_to(SNAP_ROOT): raise ValueError('Unsafe snapshot destination.')
            dest.parent.mkdir(parents=True,exist_ok=True); dest.write_bytes(data)
            inputs={n:st[n]['approved_submission'] for n in graph['steps'][args.step].get('prerequisites',[])}
            cur=con.execute('''INSERT INTO helper_submissions(run_id,step,version,original_path,snapshot_path,sha256,input_versions,created_at)
              VALUES(?,?,?,?,?,?,?,?)''',(args.run,args.step,version,src.relative_to(OUTPUT_ROOT).as_posix(),dest.relative_to(SNAP_ROOT).as_posix(),sha,json.dumps(inputs,sort_keys=True),now()))
            con.execute("UPDATE helper_steps SET state='awaiting_review',latest_submission=? WHERE run_id=? AND step=?",(cur.lastrowid,args.run,args.step))
            event(con,args.run,'submission',args.step,'agent',artifact=dest.relative_to(SNAP_ROOT).as_posix(),version=version,details={'sha256':sha,'input_submission_ids':inputs})
            print(f'Submitted {args.step} v{version} (sha256 {sha}).')
        else:
            run,graph=get_run(con,args.run); st=states(con,args.run); decision=args.decision
            if args.selected and (args.step!='content_ideation' or decision!='approve'): raise ValueError('--select only applies to approving an ideation round.')
            if args.round_id and args.step!='content_ideation' and not (decision=='revisit' and args.target=='content_ideation'): raise ValueError('--round-id only applies to ideation.')
            if args.step=='content_ideation' and decision not in ('pause','resume','revisit'):
                if args.name or args.item or args.carry_forward: raise ValueError('Branding review options do not apply to ideation.')
                require_unpaused(run);decide_round(con,args,graph,st);con.commit();return
            if (args.item or args.carry_forward) and (args.step!='brand_copy' or decision!='approve'):
                raise ValueError('--item and --carry-forward apply only to approving individual brand_copy items.')
            if args.name and (args.step!='channel_name' or decision!='approve'):
                raise ValueError('--name applies only to approving a channel name.')
            if decision=='pause':
                if run['paused']: raise ValueError('Already paused.')
                con.execute('UPDATE helper_runs SET paused=1,pause_reason=? WHERE run_id=?',(args.note or 'Paused by leader',args.run))
                event(con,args.run,'decision',args.step or 'workflow','channel-leader',decision='paused',details={'note':args.note})
            elif decision=='resume':
                if not run['paused']: raise ValueError('Workflow is not paused.')
                if run['pause_reason'].startswith('Awaiting design:'): raise ValueError('The current placeholder is not runnable; revisit an earlier step or design a later workflow phase.')
                con.execute("UPDATE helper_runs SET paused=0,pause_reason='' WHERE run_id=?",(args.run,))
                event(con,args.run,'note','workflow','channel-leader',details={'action':'resume','note':args.note})
            elif decision=='revisit':
                target=args.target
                if not target or target not in graph['steps'] or graph['steps'][target]['type']!='runnable': raise ValueError('Revisit requires a valid runnable --target.')
                miss=missing(graph,st,target)
                if miss: raise ValueError('Target has unapproved prerequisites: '+', '.join(miss))
                verify_prerequisites(con,graph,st,target)
                if target=='content_ideation':
                    row=find_round(con,args.run,args.round_id)
                    if row['state'] not in ('in_progress','changes_requested','awaiting_review','completed'): raise ValueError('Round is not eligible for revisit.')
                    con.execute("UPDATE helper_ideation_rounds SET review_origin=state,state='needs_review' WHERE run_id=? AND round_id=?",(args.run,row['round_id']))
                    con.execute("UPDATE helper_runs SET paused=0,pause_reason='' WHERE run_id=?",(args.run,))
                    event(con,args.run,'decision','content_ideation','channel-leader',decision='revisit',next_step=target,details={'round_id':row['round_id'],'note':args.note})
                    con.commit();print('Ideation round flagged for review.');return
                affected=[]; affected_rounds=[]
                for name in sorted(descendants(graph,target)):
                    if name=='content_ideation':
                        affected_rounds=flag_rounds(con,args.run)
                        setstate(con,args.run,name,'not_started');affected.append(name);continue
                    if graph['steps'][name]['type']!='runnable': continue
                    row=st[name]
                    if row['approved_submission']:
                        setstate(con,args.run,name,'needs_review'); affected.append(name)
                    elif row['state']!='not_started':
                        setstate(con,args.run,name,'not_started'); affected.append(name)
                setstate(con,args.run,target,'in_progress')
                con.execute("UPDATE helper_runs SET paused=0,pause_reason='' WHERE run_id=?",(args.run,))
                event(con,args.run,'decision',args.step or 'workflow','channel-leader',decision='revisit',next_step=target,details={'affected_steps':affected,'affected_rounds':affected_rounds,'note':args.note})
            else:
                require_unpaused(run)
                name=args.step
                if not name or name not in graph['steps'] or graph['steps'][name]['type']!='runnable': raise ValueError('A runnable --step is required.')
                row=st[name]; state=row['state']
                if missing(graph,st,name): raise ValueError('Step prerequisites are not approved.')
                verify_prerequisites(con,graph,st,name)
                if decision in ('approve','changes','reject') and state not in ('awaiting_review','needs_review'):
                    raise ValueError('Decision requires a submitted output or flagged approved output.')
                if decision=='approve' and state=='needs_review': raise ValueError('Use reaffirm to retain an existing flagged approval, or request changes.')
                if decision=='reaffirm' and state!='needs_review': raise ValueError('Only a flagged output can be reaffirmed.')
                sid=row['approved_submission'] if state=='needs_review' else row['latest_submission']
                subrow=con.execute('SELECT * FROM helper_submissions WHERE id=?',(sid,)).fetchone()
                if not subrow: raise ValueError('No relevant artifact version found.')
                snap=(SNAP_ROOT/subrow['snapshot_path']).resolve()
                if not snap.is_relative_to(SNAP_ROOT) or not snap.is_file() or hashlib.sha256(snap.read_bytes()).hexdigest()!=subrow['sha256']:
                    raise ValueError('Artifact snapshot is missing or changed; cannot record this decision.')
                if decision in ('approve','reaffirm'):
                    if name=='channel_name':
                        if decision=='approve':
                            selected=validate_selection(snap.read_bytes(),args.name)
                            eid=event(con,args.run,'decision',name,'channel-leader',decision='approved',artifact=subrow['snapshot_path'],version=subrow['version'],details={'selected_name':selected,'sha256':subrow['sha256'],'note':args.note})
                            con.execute('INSERT INTO helper_name_selections(submission_id,selected_name,event_id) VALUES(?,?,?)',(sid,selected,eid))
                        elif not con.execute('SELECT 1 FROM helper_name_selections WHERE submission_id=?',(sid,)).fetchone():
                            raise ValueError('Previous selected name is missing.')
                    elif name=='brand_copy':
                        if decision=='reaffirm':
                            parsed=copy_items(snap.read_bytes())
                            for item in ITEMS:
                                if not con.execute('SELECT 1 FROM helper_copy_reviews WHERE submission_id=? AND item=? AND content_sha256=?',(sid,item,parsed[item]['sha256'])).fetchone(): raise ValueError('Prior copy approval missing or mismatched: '+item)
                        else:
                            if args.item not in ITEMS: raise ValueError('Approve one required copy item using --item; whole-document approval is not supported.')
                            parsed=copy_items(snap.read_bytes()); itemhash=parsed[args.item]['sha256']; source=None
                            if args.carry_forward:
                                source=con.execute('''SELECT r.* FROM helper_copy_reviews r JOIN helper_submissions s ON s.id=r.submission_id
                                   WHERE s.run_id=? AND s.step=? AND s.id!=? AND r.item=? AND r.content_sha256=? ORDER BY r.id DESC LIMIT 1''',(args.run,name,sid,args.item,itemhash)).fetchone()
                                if not source: raise ValueError('No prior approval of this exact item content to carry forward.')
                                verified_submission(con,source['submission_id'])
                            eid=event(con,args.run,'decision',name,'channel-leader',decision='approved',artifact=subrow['snapshot_path'],version=subrow['version'],details={'item':args.item,'content_sha256':itemhash,'source_review_id':source['id'] if source else None,'action':'carry_forward' if source else 'individual_approval','note':args.note})
                            try:
                                con.execute('INSERT INTO helper_copy_reviews(submission_id,item,content_sha256,source_review_id,event_id) VALUES(?,?,?,?,?)',(sid,args.item,itemhash,source['id'] if source else None,eid))
                            except sqlite3.IntegrityError as exc: raise ValueError('Item already approved for this submission.') from exc
                            count=con.execute('SELECT count(*) FROM helper_copy_reviews WHERE submission_id=?',(sid,)).fetchone()[0]
                            if count<len(ITEMS):
                                con.commit(); print('Individual item decision recorded; other items still await review.'); return
                    elif name=='brand_package':
                        validate_manifest(snap.read_bytes(),expected_brand_manifest(con,st))
                if decision in ('approve','reaffirm'):
                    con.execute("UPDATE helper_steps SET state='approved',approved_submission=? WHERE run_id=? AND step=?",(sid,args.run,name))
                elif decision=='changes': setstate(con,args.run,name,'changes_requested')
                else:
                    setstate(con,args.run,name,'rejected')
                    con.execute('UPDATE helper_runs SET paused=1,pause_reason=? WHERE run_id=?',(f'Rejected: {name}; awaiting direction',args.run))
                event(con,args.run,'decision',name,'channel-leader',decision=('items_completed' if name=='brand_copy' and decision=='approve' else {'approve':'approved','reaffirm':'reaffirmed','changes':'changes_requested','reject':'rejected'}[decision]),artifact=subrow['snapshot_path'],version=subrow['version'],details={'sha256':subrow['sha256'],'note':args.note,'current_prerequisite_submission_ids':{n:st[n]['approved_submission'] for n in graph['steps'][name].get('prerequisites',[])}})
                if decision in ('approve','reaffirm'): refresh(con,args.run,graph)
            print('Decision recorded.')
        con.commit()
    except Exception:
        con.rollback(); raise
    finally: con.close()

if __name__=='__main__':
    try: main()
    except (ValueError, OSError, sqlite3.Error, yaml.YAMLError) as exc:
        print(f'Error: {exc}',file=sys.stderr); sys.exit(1)
