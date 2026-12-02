# Selective Drive-backed workspace — proposed design, not implemented

This is a design for an agent-operated project workspace, not a Drive filesystem or a completed implementation. Existing checkpoint commands do not implement it. Experimental **offline primitives only** are described in `selective-workspace-primitives.md`; complete dependency discovery, Drive save and resume, authenticated completion, adoption execution, external-edit import and the browsable current view are not implemented. Read-only adoption and reconciliation reports are experimental and rely on supplied observations. Existing approval gates and one active person/session per project remain in force. Do not use this document as permission to modify or adopt a real project.

## Intent

Run the framework from a pinned Git commit. Store project artifacts and workflow state in Drive. On open, bring down only the small project index, instructions, compatible pinned graphs, SQLite snapshot and files needed for the chosen work; other media remains remote. The agent suggests the last active task and the user can redirect it. Existing helpers and media processors run locally. A partial workspace is never presented as a complete backup. Manual transfers are used when running the framework outside Arena; the framework does not contain a Drive client or a second authentication flow.

## Save and recovery

The agent proposes a save after meaningful work and waits for explicit user confirmation. Coordinate and pause writers while capturing a SQLite backup and the changed local tree. Upload new immutable content, confirm remote content by trustworthy hash or readback, and upload a completion record last. The record identifies exact objects, hashes, paths, size, database snapshot, framework and workflow identities, and retained references to unchanged verified remote content. The prior completed state remains available. Size alone is not content verification. An interrupted or ambiguous upload is inspected before a safe retry; if still incomplete, report it and retain partial work. No automatic deletion or cleanup.

A separate browsable current view should expose useful current artifacts with stable names where safely achievable. It is a projection, not the authority for determining a completed state. Updating it must not alter historical approval snapshots. A refresh can temporarily lag or fail; report this explicitly and do not mistake it for a failed or new approval. Connector support for safe stable-name updates of large workspace files is unproven and needs a concrete tested protocol before implementation claims this capability. Never create ambiguous duplicates or overwrite an unrelated user file. Resolve uncertain operations by inspection, not blind retry. Publication to an external platform is separate and not authorized.

## Selective materialization

Validate manifest structure, path safety, collisions, exact remote IDs, sizes and hashes before use. Select explicit task inputs and recursively identified dependencies, recording what has and has not been downloaded. Verify downloaded bytes before writing to safe local paths. Fail closed and explain missing or unverified dependencies rather than assuming a partial workspace is complete. Do not execute project-provided scripts as part of inspection. A local cache is an optimization only: check bytes before reuse, do not silently replace local edits, and do not clean up without separate permission. Existing absolute-path builders may require a compatible local layout and must not be rewritten silently.

The current workflow helpers may validate historical snapshots or media outside the selected task. Their assumptions must be audited and adapted without weakening approval checks: distinguish unavailable unselected bytes from verified bytes, and distinguish explicitly authorized historical media gaps from missing active media. A subset check must never claim complete-project integrity. A reviewed artifact's approval applies only to its exact bytes.

## External edits and existing projects

On explicit reconciliation, compare a paginated Drive inventory against the last saved inventory, show differences and request direction. Do not automatically merge, overwrite local changes, or carry approvals onto changed bytes. Decisions about edits to approved artifacts are case-by-case while preserving original snapshots and their approvals. This is not a lock or a guarantee against concurrent writers; users coordinate the single active session.

Before adopting an existing project, inventory and assess Drive objects, path collisions, SQLite sidecars, hashes, pinned versions, active and historical media, and transfer feasibility. Present the trade-offs between in-place adoption and a separate copy before any project writes. Do not modify or migrate k2k without separate authorization. Test on disposable fixtures first. Existing Drive content is not assumed to be a completed workspace or verified backup.

## Large media

Discover connector capabilities at runtime. Current ordinary connector uploads and downloads have a 100 MiB per-file limit; its advertised download URL is not present in the actual input schema. A listed resumable-upload mechanism is not a verified end-to-end transfer solution here and does not establish a corresponding large download. Do not persist credentials or temporary authorized URLs. Prefer ordinary playable Drive files where supported. Otherwise explicitly request a user-provided local copy or use verified chunks for a managed working representation, explaining that chunks are not directly playable. Never claim that chunking an inaccessible existing large Drive file solves its initial download.

## Acceptance before claiming implementation

- Disposable parent and video fixtures: open a selected task without fetching unrelated media; verify actual bytes; fail for missing active dependencies, changed approved bytes, unsafe paths and ambiguous mappings.
- Draft changes require save confirmation; unchanged verified objects are reused; completion is last; incomplete, failed and uncertain operations remain recoverable and never appear completed.
- Test changed Drive files, manually reconciled edits, earlier approvals, workflow and framework identity, SQLite backup with paused writers, and concurrent-session limitations.
- Test recoverable current-view refresh, stable names where supported, prior immutable versions and no unintended deletion or sharing changes.
- Demonstrate supported large-file handling and document limits, plus a manual local-computer workflow with no new credentials or authentication.
- Test adoption planning without writes to real projects, including explicit historical gaps. Full checkpoint functionality and its known gaps remain separate until resolved.
