# Proposed video workflow guidance and storage design

**Status:** Draft for leader review; not approved or implemented. Read with `video-workflow-proposed.yaml`. The YAML describes intended policies, not an executable engine. Existing v0.5.0 ideas and helpers remain unchanged.

## 1. Design and adoption

Propose a **separately pinned video-workflow extension** attached to an existing idea package, not a silent replacement of its approved channel graph. The parent remains pinned to its existing graph. The extension would have its own graph, this guidance, exact hashes and a separate leader approval receipt, all copied into the idea package at adoption. Each video would pin the particular extension graph and approval provenance it used.

Adoption requires a future approved and tested compatibility procedure and an explicit leader decision for each idea. It would extend the idea-local SQLite schema with new video-specific records; **this is a proposed schema change**, not something v0.5.0 already supports. A compatibility procedure would have to check the parent version, source selection, database state and snapshots, preserve all old records, support failure recovery and avoid mutating or silently reinterpreting the parent graph. If compatibility is not approved or fails, use a fresh compatible test instead. The existing astronomy test does not gain video stages merely by approving this proposal.

This approach is a recommendation for review, not a promise of migration. A separately approved design could choose a different approach. One idea-local database remains the intended constraint. No account, agent runtime, UI or publishing integration is added.

## 2. Identity, provenance and storage

A leader explicitly requests a new video from a currently valid selected idea or from an explicitly approved derived-content decision. A proposed stable video ID uses a safe 1–64 character slug and cannot collide within the idea; a display name can change. Multiple video records from one selection need separate explicit requests. A selected ID alone never starts a video or authorizes a script.

At creation, pin the **actual existing** parent selection event, round ID, selected row ID, submitted workbook version, hash and snapshot, plus the approved strategy, research and brand inputs used. Verify that the selection event explicitly contains that exact row ID, that its round is not `needs_review`, that parent prerequisites remain valid, and that the snapshot/hash is intact. Do not confuse database submission/event IDs with artifact version numbers. A repurposed video links to the approved lifecycle decision and its exact source video/version; its legal and workflow provenance must remain traceable. No new selection event is fabricated for a derivative.

Proposed working layout:

```text
ideas/<idea-slug>/
  workflow.db                               # existing, extended only after approval
  graph/                                    # original pinned parent graph, unchanged
  video-graph/                              # pinned extension, guidance and approval provenance
  05-videos/<video-id>/
    video.md                                # display label, source, current format and purpose
    01-brief/video-brief.md
    02-research/video-researcher-research-findings.md
    03-writing/outline.md
    03-writing/script.md
    03-writing/fact-verifier-verification-report.md
    04-production/production-plan.md
    04-production/footage/                  # working visuals and manifest
    04-production/voice/                    # working narration and notes
    05-edit/                                # draft, final candidate, asset/QC manifest
    06-reviews/                             # factual, rights and accessibility reports
    07-publishing/                          # copy, thumbnail, package manifest
    08-distribution/                        # optional plans
    09-analysis/<analysis-id>/              # repeated reports
    10-lifecycle/<review-id>/               # repeated decision briefs
  snapshots/video/<video-id>/<step-id>/     # exact submitted artifacts and bundles
```

Research reports remain individually owned. Working files are not approvals. A submission can contain multiple files: a canonical manifest pins every included file's idea-relative path, media type, byte size, SHA-256, version, relevant source versions and role. The reviewed snapshot includes the exact manifest **and** immutable copies of all files necessary to reproduce the review, not only a pointer to a mutable working file. A new revision creates a new submission and cannot overwrite earlier snapshots. Never display a scratch or edited working file as if it were the approved version.

For large video/audio files, propose stream-copying into the same idea-local snapshot tree, validating size and hash before commit, and failing safely if space is insufficient. No unapproved external link or hash-only placeholder counts as an exact reviewed media snapshot. Workspace persistence has practical size limits; warn before submitting large artifacts and require a consistent external backup arranged by the leader if necessary. A future separately approved storage option may be needed for larger production media. This draft does not claim durability beyond the workspace's capabilities.

Paths must be safe relative paths within the idea package; reject traversal, symlink escapes and collisions. SQLite and SHA-256 are integrity aids, not authentication, legal proof or tamper-proof audit. Back up the database consistently with all snapshots and pinned graphs. Never store sensitive personal consent documents in an unsuitable shared workspace by default; record the minimum necessary and make secure evidence handling a separate design decision.

## 3. Records and narrow helper responsibilities

Proposed new idea-local database entities: video record and source provenance; video graph pin; per-video step states; immutable submission and bundle items; explicit leader decisions and conditions; authorization events; external action attempts and evidence; analysis and lifecycle cycle identifiers; dependency edges and review flags. Exact SQL schema, transactions and CLI are not yet implemented or approved.

The helper should validate eligible steps, explicit decisions, exact file and provenance hashes, approvals, review dependencies, optional skips, cross-video links and action status. It must not execute AI tasks, upload, schedule, post, purchase, delete or access accounts. Every individual human action is separately authorized and scoped to a named human-performed action, target account/platform, exact package/assets, settings, timing and spending when relevant. No personal credentials need be stored. Record attempt/outcome as `not_started`, `completed`, `failed` or `unverified`, preserving evidence, source, timestamp and uncertainty. An authorization is not evidence of completion, and an upload or scheduled status is not evidence of public publication. Human-provided evidence may be recorded without pretending it was independently verified.

For file/SQLite consistency, write to temporary contained paths, hash and validate, atomically finalize, then transactionally record the submission; define recovery for interruptions, orphan snapshots and partial database writes. No approval may be attached to missing or unverified bytes. Conflicting transactions and replays must not create duplicate or silent approvals. Test failure modes before adopting.

## 4. Gates, optional items and specialist handoffs

The leader selects the format and scope in the video brief. Outline approval and **separate explicit script-drafting authorization** precede script drafting. The script can be submitted to the verifier before the leader approves it; the exact verification report and script version must be reviewed, then the script receives its own decision. Production-plan approval and **separate explicit authorization of specific production work** are required before creation.

For conditional visual, voice and thumbnail tasks, the leader explicitly decides `required` or `not_applicable` for the chosen video; skips include a reason and remain in history. A missing specialist result is not automatically treated as skipped. Production authorization specifies allowed tasks and sources; it does not grant third-party rights or external-action permissions. The approved editor may assemble only authorized inputs and must distinguish placeholders. Rough cut and final render each get a separate decision.

The proposed final checks cover the exact final candidate, relevant captions, text and assets: factual recheck, rights review and accessibility review. After publishing copy and the thumbnail decision, distinct package-level specialist reports cover new or changed claims, visual assets and accessibility concerns in those exact components. Earlier reports may be referenced only for unchanged components and only with explicit scope; they must not silently cover materials created later. Reports identify scope and gaps. Require the leader to review each report; unresolved rights, consent or safety issues are not converted into permission or legal clearance by acceptance. The future policy must block use where necessary rights/consent are not established, while allowing a leader to revise or obtain qualified advice. Accessibility exceptions may be recorded transparently but are not claims of compliance. Review dates, scientific details and changing platform requirements may need rechecking. The final package cites all exact approved components and review reports and receives its own decision.

A video may have no thumbnail or narration where the leader explicitly marks that component not applicable. Each corresponding specialist's exact artifact, if required, has its own leader review. Editor, copywriter and other roles do not replace independent verification, rights or accessibility reviews.

## 5. Revisions, revisits and repeated cycles

- Changes requested return to the same step and create a new submission; reject pauses the video until leader direction. Revisit validates prerequisites, flags transitive dependents `needs_review`, and preserves prior decisions and bytes. Reaffirmation requires an explicit decision against the exact previous version in light of changed inputs; otherwise revise and approve a new version.
- A material upstream channel, selection, video or asset change flags dependent video work and published-package references for review through recorded dependency edges. Cross-video derived work must also be flagged when its source is affected. This is a proposed helper change, not existing functionality. Do not re-use flagged outputs without review. Historical external publication is not undone or rewritten by local flags.
- After a human has actually published, the leader can request a distribution plan and/or analysis. Both are optional and repeatable by explicit request. Absence of private data must be reported, never treated as zero.
- A lifecycle review can be requested after publication even when analytics are absent, such as an urgent safety correction; it must describe missing inputs. Selecting retain/monitor records the decision. Selecting update, repurpose or retire starts only separately authorized planning; every external action remains human-performed and specifically authorized.
- Republishing, editing a live item, cancelling a schedule, cross-posting or deleting needs a separate action record and verification of the actual platform state. Link derived content to the source and its selection decision; do not automatically start or publish it.

## 6. Implementation and acceptance tests — proposal

Before use, review and approve the graph and guidance, compatibility/adoption method, data model, storage limits, helper scope and test plan. Then implement narrowly with tests for: parent and extension hash/provenance; explicit video starts; selected ID/event/version mismatch and tampering; separate authorization; current vs stale and optional steps; script verification before script approval; distinct rough/final approvals; asset/review manifest validation; unavailable rights and safety; human actions and honest outcome states; repeated analysis/lifecycle; derived links; cross-scope revisit propagation; no destructive effects on already-published content; path traversal and file failures; rollback/recovery; existing v0.5.0 tests; and moving/consistent backup of idea packages. Verify the helper refuses unsupported graph versions and dangerous or missing inputs. Test with real leader decisions in a fictional example only after explicit permission.

## 7. Review requested

Approve, request changes to, or reject the proposed video graph and this guidance together. In particular, review the **separately pinned extension and additive idea-local database schema**, exact-human-action model, specialist gates, large-media limitations and revisit behavior. Approval is design approval only: no code, migration, video work, account access or external publication is authorized.
