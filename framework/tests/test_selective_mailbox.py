"""Mailbox protocol exercised by a disposable in-process operator."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime'; sys.path.insert(0, str(RUNTIME))
import selective_mailbox as mailbox
import selective_save_executor as saving
import test_selective_save_executor as fixtures


def atomic(path, data):
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_bytes(data); os.replace(temp, path)


class Operator:
    def __init__(self, directory, backend, decision=True):
        self.directory = directory; self.backend = backend; self.decision = decision
        self.stop = threading.Event(); self.seen = set(); self.operations = []; self.errors = []
        self.thread = threading.Thread(target=self.run, daemon=True)

    def start(self): self.thread.start()
    def close(self): self.stop.set(); self.thread.join(timeout=3)

    def run(self):
        while not self.stop.is_set():
            for path in self.directory.glob('request-*.json'):
                if path in self.seen: continue
                self.seen.add(path)
                try:
                    r = json.loads(path.read_text()); op = r['operation']; a = r['arguments']; self.operations.append(op)
                    if op == 'stat': value = self.backend.stat(a['file_id'])
                    elif op == 'find': value = self.backend.find(a['parent_id'], a['name'])
                    elif op == 'read':
                        atomic(Path(r['output_payload']), self.backend.read(a['file_id'])); value = None
                    elif op == 'create': value = self.backend.create(a['parent_id'], a['name'], Path(r['input_payload']).read_bytes())
                    elif op == 'confirm': value = self.decision
                    elif op == 'move': value = self.backend.move(a['file_id'], a['old_parent_id'], a['new_parent_id'], a['new_name'])
                    else: raise ValueError('Unexpected fixture operation')
                    response = {'schema': mailbox.RESPONSE, 'id': r['id'], 'ok': True, 'value': value}
                    atomic(Path(r['response_file']), json.dumps(response).encode())
                except Exception as exc:
                    self.errors.append(exc); self.stop.set()
            time.sleep(.005)


class MailboxTests(unittest.TestCase):
    def test_timed_out_request_leaves_recoverable_request(self):
        with tempfile.TemporaryDirectory() as temp:
            box = mailbox.Mailbox(temp, timeout=.04, poll_interval=.01)
            with redirect_stdout(StringIO()), self.assertRaisesRegex(TimeoutError, 'inspect'):
                box.stat('fixture-id')
            self.assertEqual(len(list(Path(temp).glob('request-*.json'))), 1)

    def test_disposable_save_is_driven_through_mailbox_and_confirmed(self):
        fixture = fixtures.ExecutorTests('test_completed_only_after_content_readback_and_marker_last'); fixture.setUp()
        try:
            directory = fixture.work/'mailbox'; directory.mkdir()
            operator = Operator(directory, fixture.backend); operator.start()
            try:
                with redirect_stdout(StringIO()):
                    box = mailbox.Mailbox(directory, timeout=5, poll_interval=.01)
                    result = saving.execute(box, fixture.base_file, fixture.previous, 'previous-id', fixture.cap['stage'],
                                            fixture.stage, fixture.core, 'vid-one', box.confirm, True)
                self.assertEqual(result['state'], 'completed_on_injected_transport')
                self.assertIn('confirm', operator.operations)
                self.assertLess(operator.operations.index('confirm'), operator.operations.index('create'))
                self.assertTrue(fixture.backend.creates[-1].endswith('.complete.json'))
                self.assertEqual(operator.errors, [])
            finally: operator.close()
        finally: fixture.tearDown()

    def test_rejected_confirmation_blocks_create(self):
        fixture = fixtures.ExecutorTests('test_declined_and_missing_pause_never_write'); fixture.setUp()
        try:
            directory = fixture.work/'mailbox'; directory.mkdir()
            operator = Operator(directory, fixture.backend, decision=False); operator.start()
            try:
                with redirect_stdout(StringIO()), self.assertRaisesRegex(saving.IncompleteSave, 'not confirmed'):
                    box = mailbox.Mailbox(directory, timeout=5, poll_interval=.01)
                    saving.execute(box, fixture.base_file, fixture.previous, 'previous-id', fixture.cap['stage'],
                                   fixture.stage, fixture.core, 'vid-one', box.confirm, True)
                self.assertNotIn('create', operator.operations)
                self.assertEqual(fixture.backend.creates, [])
            finally: operator.close()
        finally: fixture.tearDown()


if __name__ == '__main__': unittest.main()
