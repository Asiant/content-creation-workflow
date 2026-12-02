import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import hashlib
import json
import shutil
import sqlite3
import subprocess
import sys
import unittest
from pathlib import Path

import test_ideation as fixture

ROOT = (Path(__file__).resolve().parents[1] / 'runtime')


class VideoPreview(unittest.TestCase):
    def setUp(self):
        self.h = fixture.IdeationFlow('test_manual_rounds_selection_and_revisions')
        self.h.setUp()
        shutil.copy(ROOT / 'video_extension_preview.py', self.h.w / 'video_extension_preview.py')
        self.h.setup_brand()
        self.h.start_round()
        self.h.write_round('round-0001', fixture.workbook([fixture.ROW, ('ID-2','Other','Need','Angle','Source','Risk',None)]))
        self.h.round_decide('round-0001', 'approve', '--select', 'ID-1')

    def tearDown(self):
        self.h.tearDown()

    def preview(self, *args, ok=True):
        r = subprocess.run([sys.executable, str(self.h.w / 'video_extension_preview.py'),
                            '--idea-dir', str(self.h.idea), *args], text=True, capture_output=True)
        if ok:
            self.assertEqual(r.returncode, 0, r.stderr)
            return json.loads(r.stdout)
        self.assertNotEqual(r.returncode, 0, r.stdout)
        return r

    def selected(self, ident='ID-1', ok=True):
        return self.preview('--round-id','round-0001','--selected-id',ident,ok=ok)

    def tree_hashes(self):
        return {str(p.relative_to(self.h.idea)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.h.idea.rglob('*') if p.is_file()}

    def test_valid_provenance_is_read_only_and_not_adoption(self):
        before=self.tree_hashes(); result=self.selected(); after=self.tree_hashes()
        self.assertEqual(before,after)
        self.assertFalse(result['adoption_supported']);self.assertFalse(result['video_start_supported'])
        self.assertTrue(result['compatibility_not_yet_established'])
        p=result['selection_provenance']
        self.assertEqual(p['selected_idea_id'],'ID-1')
        self.assertEqual(p['workbook_version'],1)
        self.assertGreater(p['selection_event_id'],0)
        self.assertEqual(result['parent_version'],'0.5.0')
        self.assertFalse((self.h.idea/'video-graph').exists())

    def test_unselected_and_wrong_round_block(self):
        self.selected('ID-2',ok=False)
        self.preview('--round-id','round-9999','--selected-id','ID-1',ok=False)
        self.preview('--round-id','round-0001',ok=False)

    def test_tampered_workbook_is_blocked(self):
        snap=self.h.rounds()[0]['latest_workbook']['snapshot_path']
        (self.h.idea/snap).write_bytes(b'tampered')
        self.selected(ok=False)

    def test_stale_round_and_paused_parent_are_blocked(self):
        self.h.cmd('decide','--decision','revisit','--target','brand_package')
        self.selected(ok=False)
        self.h.submit('brand_package','03-branding/brand-package.md',self.h.package)
        self.h.decision('brand_package','approve')
        self.h.round_decide('round-0001','reaffirm')
        p=self.selected()['selection_provenance']
        self.assertGreater(p['selection_record_id'],1)
        self.h.cmd('decide','--decision','pause')
        self.selected(ok=False)

    def test_tampered_event_blocked(self):
        db=sqlite3.connect(self.h.idea/'workflow.db')
        with db:
            db.execute("UPDATE events SET actor='agent' WHERE id=(SELECT max(event_id) FROM helper_ideation_selections)")
        db.close()
        self.selected(ok=False)

    def test_tampered_parent_and_extension_are_blocked(self):
        guide=self.h.w/'workflow-versions/video-workflow-guidance-proposal.md'
        data=guide.read_bytes();guide.write_text('tampered')
        self.selected(ok=False)
        guide.write_bytes(data)
        (self.h.idea/'graph/workflow.yaml').write_text('tampered')
        self.selected(ok=False)

    def test_cannot_create_missing_idea(self):
        missing=self.h.root/'does-not-exist'
        r=subprocess.run([sys.executable,str(self.h.w/'video_extension_preview.py'),'--idea-dir',str(missing)],capture_output=True,text=True)
        self.assertNotEqual(r.returncode,0);self.assertFalse(missing.exists())


if __name__ == '__main__':
    unittest.main()
