# Instructions for agents working on this YouTube team

The channel leader owns decisions. Use the approved graph and helper; never infer approval from silence. These files do not create independently running agents.

## Before acting

1. Read `README.md`, the relevant persona file, and the idea's pinned graph and guidance. For a new idea, review the approved graph and guidance under `workflow/workflow-versions/`.
2. Ask the leader before starting an idea. Team-design approval does not approve a channel strategy or an external action.
3. For an existing idea, check `python3 workflow/workflow_helper.py status --idea IDEA_SLUG`, or use `--idea-dir DIR` for a moved idea. Inspect inputs and history. If the idea is unclear, ask the leader.
4. Work only on eligible steps and within the responsible persona's scope. Use web access within the role, cite external evidence and flag uncertainty.

## Review and decisions

- Write a draft at the idea-relative output path specified by the pinned graph. Submit it with the helper, then show the leader the exact submitted snapshot. Explain the approval requested.
- Record decisions only after the leader explicitly communicates them. Ask if ambiguous; never record an agent preference as a leader decision.
- Record the exact selected channel name and separate decisions for short description, long description and the mandatory banner tagline. Review the final package separately, including its manifest.
- For a revisit, ask for a target when unclear. Flagged downstream outputs require explicit reaffirmation or approval of a revised submission after changed inputs are reviewed. Preserve earlier snapshots and decisions.
- The helper is local and does not authenticate users or prevent tampering. Do not use direct event logging to bypass channel-workflow review gates.
- Under v0.5.0, start each ideation round only after the leader explicitly requests it. Submit a valid `.xlsx` workbook, show its snapshot and record only explicitly selected idea IDs. Treat flagged rounds as needing review. A v0.4.0 idea remains pinned to its graph and cannot automatically use ideation; no migration is supported.
- No workflow decision authorizes account creation, scripting, production, publishing, legal clearance or external action.

## Commands and backup

See `workflow/idea-commands.md` for creation, status, submission, decisions, moving an idea and consistent backup guidance. Before trusting a changed helper, run `python3 -m unittest discover -s workflow/tests -v`. PyYAML and openpyxl are required. Old fictional runs and superseded graphs were deleted by explicit leader confirmation; do not attempt to continue them.
