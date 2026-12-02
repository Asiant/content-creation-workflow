import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
from video_media_refs import backup_reminder,describe_media,verify_media

class VideoMediaReferences(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        self.media=self.root/'05-videos/demo/final.mp4';self.media.parent.mkdir(parents=True)
        self.media.write_bytes(b'fictional media bytes')
        self.rel='05-videos/demo/final.mp4'
    def tearDown(self):self.tmp.cleanup()
    def files(self):return sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*') if p.is_file())
    def test_reference_does_not_copy_or_approve(self):
        before=self.files();ref=describe_media(self.root,self.rel,'video/mp4')
        self.assertEqual(ref['size'],len(b'fictional media bytes'))
        self.assertTrue(verify_media(self.root,ref));self.assertEqual(before,self.files())
    def test_changed_missing_and_restored_media(self):
        ref=describe_media(self.root,self.rel,'video/mp4');self.media.write_bytes(b'different media')
        with self.assertRaises(ValueError):verify_media(self.root,ref)
        self.media.unlink()
        with self.assertRaises(ValueError):verify_media(self.root,ref)
        self.media.write_bytes(b'fictional media bytes');self.assertTrue(verify_media(self.root,ref))
    def test_reject_unsafe_paths_and_symlinks(self):
        for path in ('../media.mp4','/tmp/file','05-videos//demo/final.mp4','05-videos/../final.mp4','05-videos\\demo'):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):describe_media(self.root,path,'video/mp4')
        (self.root/'link').symlink_to(self.media)
        with self.assertRaises(ValueError):describe_media(self.root,'link','video/mp4')
        (self.root/'linkdir').symlink_to(self.media.parent,target_is_directory=True)
        with self.assertRaises(ValueError):describe_media(self.root,'linkdir/final.mp4','video/mp4')
    def test_bad_reference_and_empty_file(self):
        ref=describe_media(self.root,self.rel,'video/mp4')
        for val in (dict(ref,sha256='bad'),dict(ref,size=True),dict(ref,extra='x')):
            with self.assertRaises(ValueError):verify_media(self.root,val)
        self.media.write_bytes(b'')
        with self.assertRaises(ValueError):describe_media(self.root,self.rel,'video/mp4')
    def test_backup_is_a_reminder_not_a_copy(self):
        before=self.files()
        for moment in ('after_approval','before_replace_or_delete','before_major_revisit','before_publication','after_publication'):
            self.assertIn('ack up',backup_reminder(moment))
        self.assertEqual(before,self.files())
        with self.assertRaises(ValueError):backup_reminder('anything')

if __name__=='__main__':unittest.main()
