import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / 'experiments'))
"""Run the fictional lifecycle through independent candidate CLI processes."""
import inspect
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import test_video_candidate_workflow as scenario
import video_candidate_cli as cli
import video_workflow_candidate as core


class CliProxy:
    def __getattr__(self,name):
        value=getattr(core,name)
        operations={function.__name__:operation for operation,function in cli.OPS.items()}
        if not callable(value) or name not in operations:return value
        def run(*args,**kwargs):
            bound=inspect.signature(value).bind(*args,**kwargs)
            data=dict(bound.arguments);root=data.pop('root')
            def convert(x):
                if isinstance(x,Path):return str(x)
                if isinstance(x,list):return [convert(v) for v in x]
                if isinstance(x,dict):return {k:convert(v) for k,v in x.items()}
                return x
            cmd=[sys.executable,str(scenario.ROOT/'video_candidate_cli.py'),'call','--idea-dir',str(root),
                 '--operation',operations[name],'--args-json',json.dumps(convert(data))]
            result=subprocess.run(cmd,capture_output=True,text=True)
            if result.returncode:raise ValueError(result.stderr)
            return json.loads(result.stdout)['result']
        return run


class CandidateCliFullLifecycle(unittest.TestCase):
    def test_fictional_lifecycle_via_cli(self):
        test=scenario.FreshVideoCandidateWorkflowTests('test_fixture_production_reviews_and_human_publication_records')
        test.setUp()
        try:
            with patch.object(scenario,'video',CliProxy()):
                test.test_fixture_production_reviews_and_human_publication_records()
        finally:test.tearDown()

if __name__=='__main__':unittest.main()
