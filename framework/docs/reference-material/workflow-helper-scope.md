# Workflow helper scope

**Version:** 1.0.0  
**Status:** Approved by the channel leader.

## Purpose
Provide a small, persistent, deterministic workflow helper for a coding agent or Arena AI. The agent performs the work and communicates with the leader; the helper handles workflow mechanics that should not depend on the agent inferring or remembering state.

## In scope
- Track the current step and its review status.
- Record explicit leader approvals against exact output versions.
- Determine eligible transitions according to the approved YAML graph.
- Handle loop-backs and flag affected downstream work for review.
- Persist workflow state and history in local SQLite across sessions.
- Preserve submitted output versions.
- Provide concise instructions for the agent to use the personas, graph, and helper.
- Add a few basic tests for the workflow rules.

## Outside scope
No separate user interface, autonomous agent runner, agent-to-agent messaging system, model integrations, background service, or full orchestration platform is required. The coding agent or Arena AI provides conversation, reasoning, file operations, and role execution.

## Boundaries
The leader makes approval decisions. The agent must not treat silence as approval. The workflow helper provides state and transition support, not authentication or tamper-proof audit guarantees.

The original narrow scope was approved. For the current implemented interface and status, see `idea-commands.md` and `idea-implementation-status.md`.
