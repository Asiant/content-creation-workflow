"""Browsable-view refresh and recovery on a fictional in-memory transport."""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1]/'runtime'; sys.path.insert(0, str(RUNTIME))
import selective_projection as projection
import selective_projection_executor as view
import selective_save_executor as save
from test_selective_save_executor import FakeTransport


def h(data): return hashlib.sha256(data).hexdigest()


class ViewTransport(FakeTransport):
    def __init__(self):
        super().__init__(); self.moves = []; self.fail_move_after = None

    def move(self, fid, old_parent, new_parent, new_name):
        item = self.files[fid]
        if item['parent'] != old_parent: raise ValueError('Wrong parent')
        item['parent'] = new_parent; item['name'] = new_name
        self.moves.append((fid, new_parent, new_name))
        if self.fail_move_after == new_name:
            self.fail_move_after = None
            raise TimeoutError('simulated uncertain move')


class ProjectionExecutorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = Path(self.tmp.name)
        self.source = self.root/'source'; self.source.write_bytes(b'new')
        self.journals = self.root/'journals'; self.journals.mkdir()
        self.backend = ViewTransport(); self.backend.seed('old', 'current', 'draft.md', b'old')
        old = {'file_id':'old', 'parent_id':'current', 'name':'draft.md', 'size':3, 'sha256':h(b'old'), 'verification':'download_sha256'}
        self.plan = {'schema':projection.PLAN, 'plan_id':'plan1', 'project_id':'fixture', 'generation':'g1',
                     'path':'draft.md', 'name':'draft.md', 'size':3, 'sha256':h(b'new'),
                     'current_folder_id':'current', 'history_folder_id':'history',
                     'stage_name':'.arena-stage-plan1', 'archive_name':'.arena-previous-plan1', 'old':old}
        self.proposals = []

    def tearDown(self): self.tmp.cleanup()

    def run_refresh(self, decision=True):
        return view.execute(self.backend, self.plan, self.source, self.journals,
                            lambda p: self.proposals.append(p) or decision)

    def test_confirmed_refresh_preserves_old_and_reports_separate_receipt(self):
        result = self.run_refresh()
        self.assertEqual(result['status'], 'projection_refreshed_on_injected_transport')
        self.assertEqual(self.backend.files['old']['parent'], 'history')
        self.assertEqual(self.backend.files['old']['name'], self.plan['archive_name'])
        fid = result['receipt']['current']['file_id']
        self.assertEqual(self.backend.files[fid]['data'], b'new')
        self.assertEqual(self.backend.files[fid]['name'], 'draft.md')
        self.assertEqual(len(self.backend.creates), 1)
        self.assertEqual(len(self.backend.moves), 2)
        self.assertNotIn('approval', result['receipt'])
        self.assertEqual(self.run_refresh()['receipt'], result['receipt'])
        self.assertEqual(len(self.backend.creates), 1); self.assertEqual(len(self.backend.moves), 2)

    def test_decline_or_external_change_does_not_write(self):
        with self.assertRaisesRegex(save.IncompleteSave, 'not confirmed'): self.run_refresh(False)
        self.assertEqual(self.backend.creates, []); self.assertEqual(self.backend.moves, [])
        self.backend.files['old']['data'] = b'edited externally'
        with self.assertRaisesRegex(ValueError, 'metadata mismatch'): self.run_refresh()
        self.assertEqual(self.backend.creates, []); self.assertEqual(self.backend.moves, [])

    def test_uncertain_stage_upload_is_inspected_and_reused(self):
        self.backend.fail_after = self.plan['stage_name']
        with self.assertRaisesRegex(save.IncompleteSave, 'outcome uncertain'): self.run_refresh()
        self.assertEqual(len(self.backend.creates), 1); self.assertEqual(self.backend.moves, [])
        self.run_refresh()
        self.assertEqual(len(self.backend.creates), 1); self.assertEqual(len(self.proposals), 2)

    def test_uncertain_archive_and_final_moves_are_inspected(self):
        self.backend.fail_move_after = self.plan['archive_name']
        with self.assertRaisesRegex(save.IncompleteSave, 'Move outcome uncertain'): self.run_refresh()
        self.assertEqual(self.backend.files['old']['parent'], 'history')
        self.backend.fail_move_after = self.plan['name']
        with self.assertRaisesRegex(save.IncompleteSave, 'Move outcome uncertain'): self.run_refresh()
        result = self.run_refresh()
        self.assertEqual(result['receipt']['current']['sha256'], h(b'new'))
        self.assertEqual(len(self.backend.creates), 1); self.assertEqual(len(self.backend.moves), 2)

    def test_unrecognized_name_or_missing_journal_never_overwrites(self):
        self.backend.seed('other', 'current', 'draft.md', b'other')
        with self.assertRaisesRegex(ValueError, 'Ambiguous'): self.run_refresh()
        self.assertEqual(self.backend.creates, []); self.assertEqual(self.backend.moves, [])
        del self.backend.files['other']
        self.backend.files['old']['parent'] = 'history'; self.backend.files['old']['name'] = self.plan['archive_name']
        self.backend.seed('unrecognized', 'current', 'draft.md', b'new')
        with self.assertRaisesRegex(ValueError, 'Unrecognized current'): self.run_refresh()
        self.assertEqual(self.backend.creates, []); self.assertEqual(self.backend.moves, [])

    def test_initial_view_creation(self):
        self.backend.files.pop('old'); self.plan['old'] = None
        result = self.run_refresh()
        self.assertEqual(len(self.backend.moves), 1)
        self.assertEqual(result['receipt']['current']['name'], 'draft.md')


if __name__ == '__main__': unittest.main()
