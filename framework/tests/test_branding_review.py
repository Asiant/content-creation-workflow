import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = (Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0, str(ROOT))
from branding_review import copy_items, shortlist_names, validate_selection, validate_manifest

COPY = b'''# Copy\n\n## Short description\nShort.\n\n## Long description\nLong.\n\n## Banner tagline - required\nTag.\n\n## Notes\nNot part of tagline.\n'''
SHORTLIST = b'''# Options\n## Shortlist\n| Name | Notes |\n|---|---|\n| **Alpha** | A |\n| Beta | B |\n\n## Other\nGamma\n'''

class BrandingReviewTests(unittest.TestCase):
    def test_hashes_are_section_specific_and_exact(self):
        items = copy_items(COPY)
        self.assertEqual(items['banner_tagline']['content'], 'Tag.\n\n')
        self.assertEqual(items['banner_tagline']['sha256'], hashlib.sha256(b'Tag.\n\n').hexdigest())
        changed = copy_items(COPY.replace(b'Long.', b'Longer.'))
        self.assertEqual(items['short_description']['sha256'], changed['short_description']['sha256'])
        self.assertNotEqual(items['long_description']['sha256'], changed['long_description']['sha256'])
        self.assertEqual(items['banner_tagline']['sha256'], changed['banner_tagline']['sha256'])
    def test_missing_empty_and_duplicate_fail(self):
        for data in [COPY.replace(b'## Banner tagline - required',b'## Other'),
                     COPY.replace(b'Tag.',b''),
                     COPY+b'\n## Short description\nDuplicate\n']:
            with self.subTest(data=data):
                with self.assertRaises(ValueError): copy_items(data)
    def test_shortlist_selection_is_not_a_substring_search(self):
        self.assertEqual(shortlist_names(SHORTLIST), ['Alpha','Beta'])
        self.assertEqual(validate_selection(SHORTLIST,'Alpha'),'Alpha')
        for name in ['Al','Gamma','', 'alpha']:
            with self.assertRaises(ValueError): validate_selection(SHORTLIST,name)
    def test_manifest_must_equal_expected_exactly(self):
        expected={'components':{'logo':{'version':1,'sha256':'abc'}},'copy':{'tagline':{'source_version':1,'sha256':'def'}}}
        doc=('Package\n```brand-manifest-json\n'+json.dumps(expected)+'\n```\n').encode()
        self.assertEqual(validate_manifest(doc,expected),expected)
        changed=copy.deepcopy(expected);changed['copy']['tagline']['source_version']=2
        with self.assertRaises(ValueError): validate_manifest(doc,changed)
        with self.assertRaises(ValueError): validate_manifest(doc+doc,expected)
        with self.assertRaises(ValueError): validate_manifest(b'```brand-manifest-json\n{"a":1,"a":2}\n```',{})

if __name__=='__main__': unittest.main()
