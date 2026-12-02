# Instructions for agents working on this YouTube team

The channel leader owns decisions. Use the reviewed graph and helper; never infer approval from silence. These files do not create independently running agents.

## Before acting

1. Read `README.md`, `PROMPTS.md`, the relevant persona under `framework/personas/`, and the idea's pinned graph and guidance. Interpret the documented natural-language prompt paths as user intent, not terminal commands or permission to bypass gates. For a new idea, review the relevant definitions and receipts under `framework/workflows/`.
2. Ask the leader before starting an idea. Team-design approval does not approve a channel strategy or an external action.
3. For an existing idea, check `python3 framework/runtime/workflow_helper.py status --idea IDEA_SLUG`, or use `--idea-dir DIR` for a moved idea. Inspect inputs and history. If the idea is unclear, ask the leader.
4. Work only on eligible steps and within the responsible persona's scope. Use web access within the role, cite external evidence and flag uncertainty.

## Review and decisions

- Write a draft at the idea-relative output path specified by the pinned graph. Submit it with the helper, then show the leader the exact submitted snapshot. Explain the approval requested.
- Record decisions only after the leader explicitly communicates them. Ask if ambiguous; never record an agent preference as a leader decision.
- Record the exact selected channel name and separate decisions for short description, long description and the mandatory banner tagline. Review the final package separately, including its manifest.
- For a revisit, ask for a target when unclear. Flagged downstream outputs require explicit reaffirmation or approval of a revised submission after changed inputs are reviewed. Preserve earlier snapshots and decisions.
- The helper is local and does not authenticate users or prevent tampering. Do not use direct event logging to bypass review gates.
- Under v0.5.0, start each ideation round only after the leader explicitly requests it. Submit a valid `.xlsx` workbook, show its snapshot and record only explicitly selected idea IDs. Treat flagged rounds as needing review. Existing v0.4.0 ideas cannot automatically use v0.5.0 ideation; no migration is supported.
- No workflow decision authorizes account creation, scripting, production, publishing, legal clearance or an external action. The fresh-video workflow is a candidate for an explicitly authorized supervised single-person, single-instance POC; it is not hardened production software. See the POC assumptions in `framework/docs/video-extension-implementation-status.md`.

## Commands, history and backup

See `framework/docs/idea-commands.md` and `framework/docs/video-candidate-commands.md`. Before trusting a changed helper, run `python3 -m unittest discover -s framework/tests -v`. PyYAML and openpyxl are required.

This workspace currently has no Git repository. Retained historical proposals and approvals are not safely recoverable from Git; do not delete them on that assumption. Do not rewrite approved pinned artifacts or their receipts, adopt or migrate an existing idea, or modify a real idea without the relevant explicit permission. Historical files may mention paths that preceded the framework reorganization; use current command references for operational paths.

For real work the user arranges and verifies consistent backups of the complete idea and its media. Experimental offline checkpoints and Arena Drive orchestration are described in `framework/docs/drive-checkpoints.md`; they do not change approval gates. Hashes and backup reminders are not backups.
