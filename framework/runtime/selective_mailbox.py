#!/usr/bin/env python3
"""File-mailbox transport for an interactive Arena agent or manual operator.

The process never contacts Drive or authenticates a user. A separate trusted
operator fulfills each request using a connected app or manual transfers. A
response is supplied through an atomic local file rename; actual connector
results and a real user confirmation must be checked by the operator. Never put
credentials, authorized URLs or tokens in the mailbox.
"""
import argparse
import json
import os
import sys
import time
import uuid
from pathlib import Path

import selective_capture as capture
import selective_open_executor as opening
import selective_projection_executor as projection
import selective_save_executor as saving
import selective_workspace as ws

REQUEST = 'arena-selective-workspace-v1/mailbox-request'
RESPONSE = 'arena-selective-workspace-v1/mailbox-response'


class Mailbox:
    def __init__(self, directory, timeout=1800, poll_interval=0.2):
        self.directory = ws._safe_dir(directory)
        if type(timeout) not in (int, float) or not 0 < timeout <= 86400:
            ws.fail('Invalid mailbox timeout')
        if type(poll_interval) not in (int, float) or not 0 < poll_interval <= 5:
            ws.fail('Invalid mailbox poll interval')
        self.timeout = timeout; self.poll_interval = poll_interval

    def _request(self, operation, arguments, payload=None):
        if operation not in ('stat', 'read', 'find', 'create', 'move', 'confirm'):
            ws.fail('Invalid mailbox operation')
        rid = uuid.uuid4().hex
        request_file = self.directory/('request-'+rid+'.json')
        response_file = self.directory/('response-'+rid+'.json')
        response_payload = self.directory/('response-'+rid+'.payload')
        payload_path = None
        if payload is not None:
            if not isinstance(payload, bytes) or len(payload) > saving.transfer.MAX_PART:
                ws.fail('Invalid mailbox input payload')
            payload_path = self.directory/('request-'+rid+'.payload')
            saving._write_matching(payload_path, payload)
        request = {'schema': REQUEST, 'id': rid, 'operation': operation, 'arguments': arguments,
                   'input_payload': str(payload_path) if payload_path else None,
                   'output_payload': str(response_payload) if operation == 'read' else None,
                   'response_file': str(response_file)}
        temp_request = self.directory/('.request-'+rid+'.tmp')
        with temp_request.open('x', encoding='utf-8') as out:
            json.dump(request, out, indent=2, ensure_ascii=False); out.write('\n')
        os.rename(temp_request, request_file)
        print(json.dumps({'event':'mailbox_request', 'request_file':str(request_file)}, ensure_ascii=False), flush=True)
        deadline = time.monotonic() + self.timeout
        while not response_file.exists() and not response_file.is_symlink():
            if time.monotonic() >= deadline:
                raise TimeoutError('Mailbox response timed out; inspect operation before retry')
            time.sleep(self.poll_interval)
        response = ws.read_json(response_file)
        if not isinstance(response, dict) or set(response) != {'schema','id','ok','value'} or response['schema'] != RESPONSE or response['id'] != rid or type(response['ok']) is not bool:
            ws.fail('Invalid or mismatched mailbox response')
        if not response['ok']:
            raise RuntimeError('Mailbox operator reported failure; inspect before retry')
        if operation == 'read':
            if response['value'] is not None:
                ws.fail('Read response value must be null; use the requested payload file')
            source = capture._source(self.directory, response_payload.name)
            size, digest = capture._hash(source)
            return saving._local_file(source, size, digest)
        return response['value']

    def stat(self, fid):
        ws._id(fid); return self._request('stat', {'file_id': fid})

    def read(self, fid):
        ws._id(fid); return self._request('read', {'file_id': fid})

    def find(self, folder, name):
        ws._id(folder); return self._request('find', {'parent_id': folder, 'name': name})

    def create(self, folder, name, data):
        ws._id(folder); return self._request('create', {'parent_id': folder, 'name': name}, data)

    def move(self, fid, old_parent, new_parent, new_name):
        ws._id(fid); ws._id(old_parent); ws._id(new_parent)
        return self._request('move', {'file_id': fid, 'old_parent_id': old_parent,
                                      'new_parent_id': new_parent, 'new_name': new_name})

    def confirm(self, proposal):
        value = self._request('confirm', proposal)
        if type(value) is not bool:
            ws.fail('Confirmation response must be a boolean user decision')
        return value


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--mailbox', required=True)
    p.add_argument('--timeout', type=float, default=1800)
    sub = p.add_subparsers(dest='command', required=True)
    s = sub.add_parser('save')
    for key in ('baseline', 'previous', 'previous-id', 'capture-dir', 'stage-dir', 'core-dir'):
        s.add_argument('--'+key, required=True)
    s.add_argument('--last-task'); s.add_argument('--writers-paused', action='store_true')
    o = sub.add_parser('open')
    for key in ('completion-id', 'folder', 'checkout', 'staging-dir', 'destination'):
        o.add_argument('--'+key, required=True)
    o.add_argument('--path', action='append', default=[])
    v = sub.add_parser('refresh-view')
    for key in ('plan', 'source', 'journal-dir'):
        v.add_argument('--'+key, required=True)
    a = p.parse_args()
    try:
        mailbox = Mailbox(a.mailbox, a.timeout)
        if a.command == 'save':
            result = saving.execute(mailbox, a.baseline, a.previous, a.previous_id, a.capture_dir, a.stage_dir,
                                    a.core_dir, a.last_task, mailbox.confirm, a.writers_paused)
        elif a.command == 'open':
            result = opening.open_workspace(mailbox, a.completion_id, a.folder, a.checkout, a.staging_dir, a.destination, a.path)
        else:
            result = projection.execute(mailbox, ws.read_json(a.plan), a.source, a.journal_dir, mailbox.confirm)
        print(json.dumps({'event':'result', 'result':result}, ensure_ascii=False), flush=True)
        return 0
    except (ValueError, OSError, RuntimeError, TimeoutError, json.JSONDecodeError) as exc:
        print(json.dumps({'event':'incomplete', 'error':str(exc)}, ensure_ascii=False), flush=True)
        return 1


if __name__ == '__main__':
    sys.exit(main())
