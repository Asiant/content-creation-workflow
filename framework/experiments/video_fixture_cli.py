#!/usr/bin/env python3
"""Disposable-fixture-only command interface for developing the video workflow.

This is NOT a production interface. It cannot adopt an existing idea and it
requires fixture markers. Nothing here performs creative or external actions.
All decisions and authorizations must be explicitly directed by the leader.
"""
# Experimental tools may use shared framework runtime checks.
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent.parent / 'runtime'))

import argparse
import json
import sqlite3
import sys
from pathlib import Path

import video_fresh_fixture as fresh
import video_fresh_inspect as inspection
import video_workflow_fixture as video

# A closed allowlist, not arbitrary Python function dispatch.
OPS = {
    'create-video': video.create_video,
    'current-derived-source': video.current_derived_source,
    'create-derived-video': video.create_derived_video,
    'reaffirm-derived-source': video.reaffirm_derived_source,
    'status': video.status,
    'history': video.history,
    'current-parent-source': video.current_parent_source,
    'reaffirm-parent-source': video.reaffirm_parent_source,
    'submit': video.submit,
    'decide': video.decide,
    'request-candidate-revision': video.request_candidate_revision,
    'resume-rejected-step': video.resume_rejected_step,
    'resume-rejected-cycle': video.resume_rejected_cycle,
    'authorize-script': video.authorize_script,
    'authorize-production': video.authorize_production,
    'skip-component': video.skip_component,
    'approve-script': video.approve_script,
    'approve-render': video.approve_render,
    'package-preflight': video.record_package_preflight,
    'expected-package': video.expected_package,
    'authorize-human-action': video.authorize_human_action,
    'record-human-action': video.record_human_action,
    'reaffirm-publication-report': video.reaffirm_publication_report,
    'revisit': video.revisit,
    'start-cycle': video.start_cycle,
    'submit-cycle': video.submit_cycle,
    'decide-cycle': video.decide_cycle,
    'authorize-distribution-action': video.authorize_distribution_action,
    'check-distribution-action': video.check_distribution_action,
    'record-distribution-action': video.record_distribution_action,
}


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='command',required=True)
    start=sub.add_parser('fresh',help='Create a new idea in an explicitly marked disposable test team only')
    start.add_argument('--team-dir',required=True)
    start.add_argument('--slug',required=True)
    start.add_argument('--display-name',required=True)
    scan=sub.add_parser('inspect-fresh',help='Read-only checks of a possibly interrupted fixture')
    scan.add_argument('--team-dir',required=True)
    scan.add_argument('--slug',required=True)
    op=sub.add_parser('call',help='Execute one explicitly chosen fixture operation')
    op.add_argument('--idea-dir',required=True)
    op.add_argument('--operation',required=True,choices=sorted(OPS))
    op.add_argument('--args-json',default='{}',help='JSON object of named operation arguments; never include credentials')
    args=parser.parse_args(argv)
    if args.command=='fresh':
        result={'idea_dir':str(fresh.create_fresh_fixture(args.team_dir,args.slug,args.display_name)),
                'fixture_only':True}
    elif args.command=='inspect-fresh':
        result=inspection.inspect_fixture(args.team_dir,args.slug)
    else:
        try:kwargs=json.loads(args.args_json)
        except json.JSONDecodeError as exc:raise ValueError('Invalid JSON operation arguments.') from exc
        if not isinstance(kwargs,dict) or 'root' in kwargs:raise ValueError('Operation arguments must be a JSON object without root.')
        # Bind first so malformed arguments fail without invoking an operation.
        import inspect
        function=OPS[args.operation]
        try:inspect.signature(function).bind(Path(args.idea_dir),**kwargs)
        except TypeError as exc:raise ValueError('Invalid arguments for '+args.operation+': '+str(exc)) from exc
        from video_media_refs import backup_reminder
        if args.operation=='revisit':
            print('Reminder: '+backup_reminder('before_major_revisit'),file=sys.stderr)
        if args.operation=='authorize-human-action':
            print('Reminder: '+backup_reminder('before_publication'),file=sys.stderr)
        if args.operation=='authorize-distribution-action':
            print('Reminder: '+backup_reminder('before_distribution'),file=sys.stderr)
        result=function(Path(args.idea_dir),**kwargs)
        if args.operation in ('approve-render',) or (args.operation=='decide' and kwargs.get('decision') in ('approve','reaffirm') and kwargs.get('step') in video.MEDIA_STEPS | {'publishing_package'}):
            print('Reminder: '+backup_reminder('after_approval'),file=sys.stderr)
        if args.operation=='record-human-action' and kwargs.get('outcome')=='completed':
            print('Reminder: '+backup_reminder('after_publication'),file=sys.stderr)
        if args.operation=='record-distribution-action' and kwargs.get('outcome')=='completed':
            print('Reminder: '+backup_reminder('after_distribution'),file=sys.stderr)
    print(json.dumps({'fixture_only':True,'result':result},ensure_ascii=False,indent=2,default=str))


if __name__=='__main__':
    try:main()
    except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
        print('Fixture operation failed: '+str(exc),file=sys.stderr)
        sys.exit(1)
