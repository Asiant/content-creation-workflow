# Proposed video extension: compatibility, storage and helper design

**Status:** Draft for leader review; not approved or implemented.  
**Basis:** The leader approved the video graph and guidance as a basis for further design. The exact reviewed graph and guidance are preserved under `workflow/workflow-versions/`, with approval receipt `video-workflow-0.1.0.approval.json`. That decision did **not** approve schema changes, adoption, implementation or video work. The reviewed graph itself retains its draft label; the receipt describes the scope of approval.  
**Goal:** Add video-specific mechanics without silently changing an idea's existing channel graph or introducing an autonomous platform.

## 1. Recommendation and scope

Use a separately pinned video extension alongside the existing v0.5.0 parent graph. Keep **one SQLite database per idea** and add video-specific tables through an explicitly approved, versioned, compatible schema extension. Do not rewrite the parent's graph, approval receipt, idea selection or prior history. A channel can adopt the extension only after the design, required code and tests have been separately approved and an actual leader explicitly requests adoption for that channel.

This proposal is an **additive compatibility procedure**, not an automatic graph migration. It still modifies an existing database schema and therefore needs separate approval. A new/fresh compatible test remains the fallback if compatibility is not approved or cannot be established. The fictional astronomy idea remains unchanged for now. No existing selected idea is automatically converted to a video.

The reviewed graph and guidance say what should happen; the helper must implement and test the specific policies. Several proposed dependency/status values in that YAML are **new vocabulary**, not supported by the existing v0.5.0 helper.

## 2. Existing parent provenance: concrete anchors

Read the parent's own verified graph and its `workflow.db` using the existing helper's integrity rules. The current v0.5.0 implementation records:

- `helper_ideation_rounds`: round state, selected submission and input provenance.
- `helper_ideation_selections`: selected IDs, exact submission ID and leader decision event ID.
- `helper_submissions`: human-visible artifact version, snapshot path and hash.
- `events`: actual decision history. A submission ID or event ID is not the same thing as the human-visible workbook version.

Before allowing a video from an existing selection, verify the idea is not paused, graph/guidance/approval provenance and required parent snapshots are intact, current prerequisites are approved, the round is completed and not `needs_review`, the source selection is still the current usable selection, the actual selected ID occurs in that selection event and in its exact workbook snapshot, and the selected submission matches the round. Persist all of these identifiers and hashes in the video record. Do not create or infer an approval event.

A later explicit reaffirmation or revision can create another selection event. A video tied to an earlier decision must be flagged for review and may adopt the later source only via a recorded leader decision; keep the original relationship in history. Derived content instead references the actual source video and an approved lifecycle-selection event; it does not fabricate an ideation selection.

## 3. Proposed adoption sequence

1. **Preview, no writes:** report exact idea path, parent graph/version/hash, extension version/hash and approval scope, DB schema signature, current health, selected-round availability, estimated disk requirements and compatibility problems. Refuse unsupported parent/schema versions, failed integrity checks, unsafe paths or insufficient space. Never claim the candidate extension works with a parent without a tested compatibility matrix.
2. **Leader authorization:** explicitly request adoption for this particular idea and state that new tables and pinned files will be added. This is distinct from approving the framework design. No video is started.
3. **Consistent backup:** take a SQLite backup using the backup API and copy the matching parent graph and referenced snapshots while writes are quiesced; confirm hashes. Explain storage location and completeness. A backup is not a guarantee against all platform loss.
4. **Prepare and commit:** stage verified extension graph, guidance and approval provenance in a safe idea-relative location. Add only approved versioned schema objects in a transaction, with an adoption record identifying their versions and source hashes. Define and implement the filesystem/SQLite reconciliation protocol before use. Do not overwrite parent files or previous extension pins.
5. **Verify:** reopen via a compatible helper, check parent and extension integrity, schema version, provenance and history, and show the adoption event. No per-video execution starts without another explicit request.
6. **Failure:** block further operations; preserve diagnostics and avoid pretending success. If recovery is unsafe, restore the consistent backup only after confirming there have been no subsequent writes or external effects; otherwise use a reviewed recovery procedure. Never delete user artifacts or revert human-performed actions automatically.

Successful adoption preserves the prior database and graph content, but necessarily adds records and files. It must be tested on copies before any real existing idea. No automatic migration for v0.4.0 is proposed.

## 4. Proposed data model (logical, not final SQL)

All identities are scoped to the idea's database. Use unique stable IDs, explicit schema versioning, foreign keys and constraints supported by actual SQLite tests. The table names and exact fields are proposals.

| Entity | Purpose and important fields |
|---|---|
| `video_extension_meta` | Adopted extension version, pinned graph/guidance/provenance hashes, schema version and adoption event. |
| `videos` | Stable video ID, display name, chosen format when confirmed, status, created time and extension graph pin. A display-name edit does not change the ID. |
| `video_sources` | Parent idea run, round, selection row/event, selected ID, workbook submission ID/version/hash/path and approved channel input versions; or an explicit derived source video/version and lifecycle decision. Source type is mutually exclusive and validated. |
| `video_steps` | Video ID, step ID, state, latest and approved submission references, review origin and input-dependency fingerprint. |
| `video_submissions` and `video_bundle_items` | Monotonic per-video/per-step submission version; exact snapshot/manifest paths, hashes, file sizes, input references and creation time. One bundle can contain multiple immutable files. |
| `video_events` | Append-only-in-normal-operation decisions, transitions, skips, authorizations and flags, with actor, exact referenced versions, time, reason and conditions. Links to parent `events` where applicable; do not broaden parent event CHECK constraints silently. |
| `video_dependencies` | Edges between exact parent or video inputs and dependent outputs, including derived-content links and review status. |
| `video_cycles` | Stable IDs and state for repeatable distribution, analysis and lifecycle cycles, each with their own versions and decisions. |
| `video_external_actions` | Exact leader authorization, human performer, action, platform/account identifier, approved asset/package versions, settings, timing and spend when applicable; attempts, outcome, evidence and timestamps. Do not store credentials. |

These structures are conceptual. Design foreign-key behavior and transaction boundaries before implementation; avoid storing unsafe personally identifying information in notes or manifests. Enforce source selection through application checks plus suitable database constraints. Do not silently fall back if foreign keys are disabled or provenance is missing.

## 5. Commands and state checks — illustrative only

Propose a small helper interface for: preview/adopt extension; explicitly start one selected or derived video; status/history; submit a single file or bundle; decide/skip/revisit/reaffirm against exact versions; authorize a specific script or production action; start a dated analysis/lifecycle cycle; and record each authorized human external action and evidence. Exact CLI spelling and ergonomics are open; no commands here are implemented. No AI task runner or external platform integration is included.

Every operation should validate the pinned graphs and approved provenance, safe paths, referenced snapshot hashes, source selection and prerequisites. It should reconcile parent and derived dependencies before showing a ready status or accepting a decision. An explicit leader request records a specific actor, target, artifact version, conditions and decision; local data is not an authenticated identity mechanism. A leader can choose changes, rejection/pause, revisit and explicit reaffirmation as described in the approved design basis.

**Legacy-helper safety:** The existing v0.5.0 helper knows nothing about video records and can change parent state without immediately updating the extension. After adoption, instruct agents to use only the compatible helper for all parent and video operations. At every compatible-helper read/write, scan relevant parent events since the last reconciliation and compare current prerequisite/selection versions and states against stored lineage; flag impacted videos and descendants `needs_review` before allowing reuse. A parent revisit followed by reaffirmation must not disappear merely because the final bytes are unchanged. If prior events cannot be interpreted or event continuity/integrity cannot be established, fail closed and request review. Direct old-helper, manual database or filesystem changes cannot be prevented or authenticated; extension status may remain stale until a compatible helper next reconciles it. Do not promise instantaneous cross-process synchronization or tamper-proof history.

## 6. File snapshots and failure recovery

- Use containment-checked, idea-relative paths and reject traversal, symlink escapes and collisions. Create uniquely named temporary files under the idea root; stream-copy and hash each artifact, then atomically rename completed files and record exact bundles and database decisions transactionally.
- Filesystem and SQLite cannot be committed as one native atomic transaction. Track a pending submission/recovery state and implement a tested recovery protocol for failures before or after rename or database commit. Orphan files are not approvals. Do not delete or replace user files automatically during recovery.
- Missing, changed or unreadable snapshots, hash/size mismatch or unresolved pending state block dependent approvals and use. A valid hash verifies matching bytes, not content quality, safety, rights, identity or consent.
- Large renders can exceed workspace snapshot or disk limits. Warn before submission, check available space and require full snapshot bytes; fail safely when unavailable. A user-arranged consistent backup may be necessary; no cloud integration or hash-only proxy is assumed.
- Whole-idea portability includes parent and extension graph/guidance/receipts, SQLite backup, video working outputs and all referenced immutable snapshots. The helper and required dependencies travel separately. Test relocation and backup restoration.

## 7. Proposed implementation tests

1. Preserve v0.5.0 behavior and run its existing tests unchanged; reject unsupported parent/schema versions and absent approval provenance.
2. Preview makes no changes; adoption needs actual leader authorization, leaves parent pinned graph and history unchanged, and handles backup and interrupted adoption without false success.
3. Video start rejects absent, stale, unselected, wrong-round or tampered source IDs/workbooks; exact event/submission/version provenance remains intact. Multiple videos and derived content require explicit requests.
4. Script, production, specialist and package gates enforce the reviewed design, including separate authorization, exact versions, conditional explicit skips, rights/safety blockers and no implicit approval.
5. Bundle manifests capture all bytes and exact component dependencies; detect mutations, unsafe paths, duplicate versions and interrupted copies. Test large-media failure and recovery.
6. Human actions require precise authorization; `authorized`, `uploaded`, `scheduled`, `published`, `failed` and `unverified` are not conflated. No helper command performs external actions.
7. Parent and video revisits flag transitive video and derived outputs, preserve historical publication and require explicit review; test parent changes made through older tooling and reconciliation before reuse.
8. Analysis and lifecycle cycles require explicit requests; missing data is not zero; repurpose preserves lineage and retire/delete never happens automatically.
9. Test concurrency, SQLite rollback, consistent backup/restore, moved idea directories, missing/tampered graphs/guidance/receipts, no sensitive credential persistence, and human-led fictional walkthrough separately from automated tests.

## 8. Decisions requested

Approve this compatibility/storage/helper design as a basis for implementation, request changes, or reject it. Confirm specifically whether the **additive schema procedure for existing v0.5.0 idea databases** is acceptable in principle; actual adoption would still require a per-idea request, verified backup and passing tests. If not, use a fresh compatible test and leave existing ideas unchanged.

Implementation, adoption of the astronomy idea, video creation and publication each require their own subsequent explicit authorization. This document does not grant them.
