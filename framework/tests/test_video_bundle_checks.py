import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
from video_bundle_checks import validate_bundle


class BundleChecks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name)
        (self.root/'audio').mkdir();(self.root/'audio'/'voice.wav').write_bytes(b'fictional audio bytes')
        self.item={'path':'audio/voice.wav','size':21,'sha256':hashlib.sha256(b'fictional audio bytes').hexdigest(),'media_type':'audio/wav'}
        self.assertEqual(self.item['size'],len(b'fictional audio bytes'))
    def tearDown(self):self.tmp.cleanup()
    def manifest(self,items=None):return json.dumps({'version':1,'files':items if items is not None else [self.item]}).encode()
    def test_valid_read_only(self):
        before=(self.root/'audio/voice.wav').read_bytes()
        r=validate_bundle(self.root,self.manifest())
        self.assertEqual(r['files'][0]['path'],'audio/voice.wav')
        self.assertEqual(before,(self.root/'audio/voice.wav').read_bytes())
    def test_detect_tampering_and_limits(self):
        (self.root/'audio/voice.wav').write_bytes(b'changed')
        with self.assertRaises(ValueError):validate_bundle(self.root,self.manifest())
        (self.root/'audio/voice.wav').write_bytes(b'fictional audio bytes')
        with self.assertRaises(ValueError):validate_bundle(self.root,self.manifest(),max_total_bytes=10)
    def test_bad_and_duplicate_paths(self):
        for path in ('../outside','/etc/passwd','audio//voice.wav','audio/../voice.wav','audio\\voice.wav','audio/./voice.wav'):
            with self.subTest(path=path):
                item=dict(self.item,path=path)
                with self.assertRaises(ValueError):validate_bundle(self.root,self.manifest([item]))
        with self.assertRaises(ValueError):validate_bundle(self.root,self.manifest([self.item,self.item]))
    def test_symlinks_forbidden(self):
        (self.root/'alias').symlink_to(self.root/'audio',target_is_directory=True)
        with self.assertRaises(ValueError):validate_bundle(self.root,self.manifest([dict(self.item,path='alias/voice.wav')]))
        (self.root/'audio'/'link').symlink_to(self.root/'audio'/'voice.wav')
        with self.assertRaises(ValueError):validate_bundle(self.root,self.manifest([dict(self.item,path='audio/link')]))
    def test_bad_json_and_fields(self):
        for data in (b'{}',b'not json',b'{"version":1,"version":1,"files":[]}',self.manifest([]),
                     self.manifest([dict(self.item,size=True)]),self.manifest([dict(self.item,sha256='abc')])):
            with self.subTest(data=data):
                with self.assertRaises(ValueError):validate_bundle(self.root,data)

if __name__=='__main__':unittest.main()
