"""Adoption discussion preflight with synthetic listings; no Drive access."""
import copy
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNTIME = Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
import selective_adoption as adoption
import selective_workspace as ws


def obj(fid, parent, name, kind='file', size=4, digest='a'*64, downloadable=True):
    if kind == 'folder':
        size = digest = None
    return {'id': fid, 'parent_id': parent, 'name': name, 'kind': kind,
            'size': size, 'sha256': digest, 'downloadable': downloadable}


def observation():
    return {'schema': adoption.SCHEMA, 'root_folder_id': 'root', 'listing_complete': True,
            'objects': [obj('db', 'root', 'workflow.db'), obj('graph', 'root', 'graph', 'folder'),
                        obj('yaml', 'graph', 'workflow.yaml'), obj('proof', 'graph', 'approval-provenance.json'),
                        obj('media', 'root', '05-videos', 'folder'), obj('clip', 'media', 'clip.mp4', size=200)]}


class AdoptionPreflightTests(unittest.TestCase):
    def test_report_is_not_an_authorization_even_without_structural_blockers(self):
        report = adoption.analyze(observation(), 100)
        self.assertEqual(report['blockers'], [])
        self.assertEqual(report['status'], 'discussion_only_not_ready_or_authorized')
        self.assertEqual({x['choice'] for x in report['options']}, {'in_place', 'separate_copy'})
        self.assertEqual([x['path'] for x in report['files']], ['05-videos/clip.mp4', 'graph/approval-provenance.json', 'graph/workflow.yaml', 'workflow.db'])
        self.assertIn('exceeds_transfer_limit', [x['code'] for x in report['warnings']])
        self.assertIn('content_and_listing_unverified', [x['code'] for x in report['warnings']])

    def test_listing_collisions_sidecars_and_unreachable_objects(self):
        data = observation(); data['listing_complete'] = False
        data['objects'] += [obj('db2', 'root', 'WORKFLOW.DB'), obj('wal', 'root', 'workflow.db-wal'),
                            obj('cyc1', 'cyc2', 'one', 'folder'), obj('cyc2', 'cyc1', 'two', 'folder'),
                            obj('orphan', 'missing', 'lost.txt')]
        codes = [x['code'] for x in adoption.analyze(data, 100)['blockers']]
        for code in ('incomplete_listing', 'ambiguous_sibling_names', 'sqlite_sidecar', 'unreachable_or_cyclic_object'):
            self.assertIn(code, codes)
        self.assertEqual(codes.count('unreachable_or_cyclic_object'), 3)

    def test_unsafe_names_unsupported_missing_metadata_and_large_file(self):
        data = observation()
        data['objects'] += [obj('bad', 'root', '../other'), obj('link', 'root', 'link', 'shortcut', size=None, digest=None, downloadable=False),
                            obj('big', 'root', 'huge.mp4', size=ws.MAX_FILE+1)]
        codes = [x['code'] for x in adoption.analyze(data, 100)['blockers']]
        for code in ('unsafe_path', 'unsupported_object_kind', 'not_downloadable', 'missing_content_metadata', 'exceeds_workspace_file_limit'):
            self.assertIn(code, codes)

    def test_unsafe_folder_is_not_expanded_and_children_are_unreachable(self):
        data = observation(); data['objects'] += [obj('unsafe', 'root', '../folder', 'folder'),
                                                  obj('child', 'unsafe', 'file.txt')]
        report = adoption.analyze(data, 100)
        self.assertIn('unsafe_path', [x['code'] for x in report['blockers']])
        self.assertIn({'code': 'unreachable_or_cyclic_object', 'object_id': 'child', 'parent_id': 'unsafe'}, report['blockers'])

    def test_invalid_observation_rejected(self):
        for mutate in (lambda d: d['objects'].append(copy.deepcopy(d['objects'][0])),
                       lambda d: d.update(listing_complete='true'),
                       lambda d: d['objects'][0].update(sha256='bad'),
                       lambda d: d['objects'][0].update(parent_id='https://bad')):
            data = observation(); mutate(data)
            with self.assertRaises(ValueError): adoption.analyze(data, 100)
        with self.assertRaises(ValueError): adoption.analyze(observation(), 0)

    def test_cli_writes_new_report_only_and_does_not_touch_observation(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp); source = directory/'observation.json'; out = directory/'report.json'
            source.write_text(json.dumps(observation()), encoding='utf-8'); before = source.read_bytes()
            args = [sys.executable, str(RUNTIME/'selective_adoption.py'), '--observation', str(source), '--transfer-limit', '100', '--output', str(out)]
            run = subprocess.run(args, capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(json.loads(out.read_text())['status'], 'discussion_only_not_ready_or_authorized')
            self.assertEqual(source.read_bytes(), before)
            self.assertNotEqual(subprocess.run(args, capture_output=True).returncode, 0)


if __name__ == '__main__':
    unittest.main()
