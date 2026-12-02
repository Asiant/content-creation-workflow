"""Prototype pure dependency checks for the reviewed video graph.

Not an executor, decision recorder, authorization mechanism or security boundary.
Callers must validate every record and immutable snapshot against the database;
truth values passed to this module alone do not prove any human approval.
"""
from collections import defaultdict

EXTERNAL = frozenset({
    'current_selected_idea_or_approved_derived_decision', 'valid_pinned_extension',
    'required_rights_and_safety_resolved', 'action_specific_leader_authorization',
    'required_package_rights_and_safety_resolved',
})
QUALIFIERS = frozenset({'approved','submitted','explicitly_authorized','resolved','confirmed_published'})
STATES = frozenset({'not_started','in_progress','submitted','awaiting_review','approved',
                    'changes_requested','rejected','paused','needs_review','skipped',
                    'authorized','confirmed_published'})


def _dep(ref, steps):
    if not isinstance(ref,str) or not ref:
        raise ValueError('Invalid prerequisite reference.')
    if '.' not in ref:
        if ref not in EXTERNAL:
            raise ValueError('Unknown external prerequisite: '+ref)
        return None, ref
    name, qualifier = ref.rsplit('.',1)
    if name not in steps or qualifier not in QUALIFIERS:
        raise ValueError('Unknown step or prerequisite status: '+ref)
    return name, qualifier


def validate_graph(graph):
    if not isinstance(graph,dict) or not isinstance(graph.get('steps'),dict) or not graph['steps']:
        raise ValueError('Graph must have steps.')
    steps=graph['steps']
    adjacency=defaultdict(set)
    for name, step in steps.items():
        if not isinstance(step,dict): raise ValueError('Invalid step: '+name)
        refs=step.get('requires',[])
        if not isinstance(refs,list) or len(set(refs))!=len(refs): raise ValueError('Invalid or duplicate prerequisites: '+name)
        for ref in refs:
            source,_=_dep(ref,steps)
            if source:
                if source==name:raise ValueError('Self prerequisite: '+name)
                adjacency[source].add(name)
        nxt=step.get('next',[])
        if not isinstance(nxt,list) or any(target not in steps for target in nxt):
            raise ValueError('Invalid successor list: '+name)
    seen=set();visiting=set()
    def dfs(node):
        if node in visiting:raise ValueError('Cyclic prerequisites.')
        if node in seen:return
        visiting.add(node)
        for child in adjacency[node]:dfs(child)
        visiting.remove(node);seen.add(node)
    for node in steps:dfs(node)
    return graph


def _state_record(name, states):
    record=states.get(name,{'state':'not_started'})
    if not isinstance(record,dict) or record.get('state') not in STATES:
        raise ValueError('Unknown state for '+name)
    return record


def _positive_id(value):
    return type(value) is int and value > 0


def _satisfied(step, qualifier, record):
    state=record['state']
    if state in ('needs_review','rejected','paused','changes_requested','not_started','in_progress'):
        return False
    if qualifier=='submitted':
        return state in ('submitted','awaiting_review','approved') and _positive_id(record.get('submission_id'))
    if qualifier=='approved':
        return state=='approved' and _positive_id(record.get('decision_event_id'))
    if qualifier=='explicitly_authorized':
        return state=='authorized' and _positive_id(record.get('decision_event_id'))
    if qualifier=='confirmed_published':
        evidence=record.get('evidence_ref')
        return state=='confirmed_published' and _positive_id(record.get('action_event_id')) and isinstance(evidence,str) and bool(evidence.strip())
    if qualifier=='resolved':
        if state=='approved':return _positive_id(record.get('decision_event_id'))
        can_skip=bool(step.get('conditional')) or 'explicit_skip' in str(step.get('activation',''))
        return (state=='skipped' and can_skip and _positive_id(record.get('decision_event_id'))
                and isinstance(record.get('skip_reason'),str) and bool(record['skip_reason'].strip()))
    raise ValueError('Unsupported qualifier.')


def missing_prerequisites(graph, step_name, states, external):
    """Return unsatisfied prerequisites; this is not approval or authorization."""
    validate_graph(graph)
    steps=graph['steps']
    if step_name not in steps:raise ValueError('Unknown step: '+str(step_name))
    if not isinstance(states,dict) or not isinstance(external,dict):raise ValueError('States and external conditions must be maps.')
    missing=[]
    for ref in steps[step_name].get('requires',[]):
        source, qualifier=_dep(ref,steps)
        if source is None:
            if external.get(qualifier) is not True:missing.append(ref)
        else:
            record=_state_record(source,states)
            if not _satisfied(steps[source],qualifier,record):missing.append(ref)
    return missing


def transitive_dependents(graph, step_name):
    """Compute prerequisite descendants only; callers must persist review flags."""
    validate_graph(graph); steps=graph['steps']
    if step_name not in steps:raise ValueError('Unknown step: '+str(step_name))
    found=set(); frontier=[step_name]
    while frontier:
        source=frontier.pop()
        for target,step in steps.items():
            deps=[_dep(x,steps)[0] for x in step.get('requires',[])]
            if source in deps and target not in found:
                found.add(target);frontier.append(target)
    return sorted(found)
