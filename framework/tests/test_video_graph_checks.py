import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
import copy
import sys
import unittest
from pathlib import Path
import yaml

ROOT=(Path(__file__).resolve().parents[1] / 'runtime')
sys.path.insert(0,str(ROOT))
from video_graph_checks import validate_graph,missing_prerequisites,transitive_dependents


def approved(id=1):return {'state':'approved','decision_event_id':id}
def submitted(id=1):return {'state':'submitted','submission_id':id}
def authorized(id=1):return {'state':'authorized','decision_event_id':id}

class VideoGraphChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graph=yaml.safe_load((ROOT.parent/'workflows'/'video-workflow-0.1.0.yaml').read_bytes())
    def test_graph_valid_and_invalid_refs_cycles_fail(self):
        self.assertEqual(validate_graph(self.graph),self.graph)
        graph=copy.deepcopy(self.graph);graph['steps']['outline']['requires'].append('unknown.approved')
        with self.assertRaises(ValueError):validate_graph(graph)
        graph=copy.deepcopy(self.graph);graph['steps']['video_brief']['requires'].append('outline.approved')
        with self.assertRaises(ValueError):validate_graph(graph)
    def test_script_fact_check_requires_submitted_script(self):
        self.assertEqual(missing_prerequisites(self.graph,'script_fact_review',{},{}),['script_candidate.submitted'])
        self.assertEqual(missing_prerequisites(self.graph,'script_fact_review',{'script_candidate':submitted()},{}),[])
        self.assertEqual(missing_prerequisites(self.graph,'script_approval',{'script_candidate':submitted()},{}),['script_fact_review.approved'])
        self.assertEqual(missing_prerequisites(self.graph,'script_approval',{'script_candidate':submitted(),'script_fact_review':approved()},{}),[])
    def test_script_authorization_is_distinct_from_outline_approval(self):
        self.assertEqual(missing_prerequisites(self.graph,'script_candidate',{'authorize_script_drafting':approved()},{}),['authorize_script_drafting.explicitly_authorized'])
        self.assertEqual(missing_prerequisites(self.graph,'script_candidate',{'authorize_script_drafting':authorized()},{}),[])
    def test_skip_must_be_conditional_explicit_and_reasoned(self):
        states={'edit_breakdown':approved(),'visual_assets':{'state':'skipped','decision_event_id':9,'skip_reason':'not needed'},
                'voice_narration':{'state':'skipped','decision_event_id':10,'skip_reason':'  '}}
        self.assertEqual(missing_prerequisites(self.graph,'rough_cut',states,{}),['voice_narration.resolved'])
        states['voice_narration']['skip_reason']='no spoken audio'
        self.assertEqual(missing_prerequisites(self.graph,'rough_cut',states,{}),[])
        states['edit_breakdown']={'state':'skipped','decision_event_id':11,'skip_reason':'not needed'}
        self.assertIn('edit_breakdown.resolved',missing_prerequisites(self.graph,'rough_cut',states,{}))
    def test_publication_not_inferred_from_upload_or_schedule(self):
        for state in ('approved','submitted','authorized'):
            self.assertEqual(missing_prerequisites(self.graph,'analysis_cycle',{'human_publication_action':{'state':state,'decision_event_id':3}},{}),['human_publication_action.confirmed_published'])
        record={'state':'confirmed_published','action_event_id':3,'evidence_ref':'human confirmed'}
        self.assertEqual(missing_prerequisites(self.graph,'analysis_cycle',{'human_publication_action':record},{}),[])
    def test_needs_review_blocks_and_external_is_explicit(self):
        states={'final_candidate':submitted(),'final_fact_review':approved(),'rights_review':approved(),
                'accessibility_review':{'state':'needs_review','decision_event_id':5}}
        self.assertEqual(missing_prerequisites(self.graph,'final_render_approval',states,{}),['accessibility_review.approved','required_rights_and_safety_resolved'])
        states['accessibility_review']=approved()
        self.assertEqual(missing_prerequisites(self.graph,'final_render_approval',states,{'required_rights_and_safety_resolved':True}),[])
    def test_graph_descendants_include_production_publishing_and_cycles(self):
        descendants=transitive_dependents(self.graph,'script_candidate')
        for name in ('script_fact_review','script_approval','rough_cut','publishing_package','human_publication_action','analysis_cycle'):
            self.assertIn(name,descendants)
        self.assertNotIn('outline',descendants)
    def test_record_ids_are_positive_integers(self):
        for bad in (True,'1',0,None):
            self.assertEqual(missing_prerequisites(self.graph,'script_fact_review',{'script_candidate':submitted(bad)},{}),['script_candidate.submitted'])

if __name__=='__main__':unittest.main()
