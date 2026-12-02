#!/usr/bin/env python3
"""Persistent event log for the human-led workflow; not a workflow engine."""
import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

def connect(db_path):
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    con.execute('''CREATE TABLE IF NOT EXISTS events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id TEXT NOT NULL,
        event_type TEXT NOT NULL CHECK (event_type IN ('decision', 'instruction', 'submission', 'transition', 'note')),
        step TEXT NOT NULL,
        actor TEXT NOT NULL,
        decision TEXT,
        artifact TEXT,
        artifact_version TEXT,
        next_step TEXT,
        occurred_at TEXT,
        occurred_date TEXT NOT NULL,
        details TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'local',
        import_key TEXT UNIQUE
    )''')
    con.commit()
    return con


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    history = subs.add_parser('history', help='Print events as JSON')
    history.add_argument('--run', help='Filter by internal workflow ID')
    history.add_argument('--idea-dir', required=True, help='Existing idea directory')
    record = subs.add_parser('record', help='Append a structured event')
    record.add_argument('--idea-dir', required=True, help='Existing idea directory; do not bypass workflow approvals')
    record.add_argument('--run', default='idea', help='Internal workflow ID (default: idea)')
    record.add_argument('--type', required=True, choices=['decision', 'instruction', 'submission', 'transition', 'note'])
    record.add_argument('--step', required=True)
    record.add_argument('--actor', required=True, help='Identity recorded for this event; not authenticated')
    record.add_argument('--decision', choices=['approved', 'changes_requested', 'rejected', 'paused', 'revisit'])
    record.add_argument('--artifact')
    record.add_argument('--version')
    record.add_argument('--next-step')
    record.add_argument('--details', default='')
    args = parser.parse_args()
    root=Path(args.idea_dir).resolve()
    db=root/'workflow.db'
    if not root.is_dir() or not db.is_file() or not db.resolve().is_relative_to(root):
        parser.error('Existing idea directory and safe workflow.db are required; no database was created.')
    with connect(db) as con:
        if args.command == 'history':
            sql = 'SELECT * FROM events'
            params = ()
            if args.run:
                sql += ' WHERE run_id = ?'
                params = (args.run,)
            rows = con.execute(sql + ' ORDER BY id', params).fetchall()
            print(json.dumps([dict(row) for row in rows], indent=2, ensure_ascii=False))
        else:
            if args.type == 'decision' and not args.decision:
                parser.error('decision events require --decision')
            if args.type != 'decision' and args.decision:
                parser.error('--decision is only valid for decision events')
            if args.decision == 'approved' and not (args.artifact and args.version):
                parser.error('new approvals require --artifact and --version')
            if args.decision == 'revisit' and not args.next_step:
                parser.error('revisit requires --next-step')
            now = datetime.now(timezone.utc)
            con.execute('''INSERT INTO events
                (run_id, event_type, step, actor, decision, artifact, artifact_version,
                 next_step, occurred_at, occurred_date, details, source)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                (args.run, args.type, args.step, args.actor, args.decision, args.artifact,
                 args.version, args.next_step, now.isoformat(), now.date().isoformat(),
                 args.details, 'local'))
            print('Event recorded.')


if __name__ == '__main__':
    main()
