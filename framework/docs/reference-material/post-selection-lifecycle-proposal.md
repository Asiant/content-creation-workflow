# Proposed post-selection content life cycle

**Status:** Life-cycle scope approved by the leader; individual persona details, graph, storage mechanics and implementation remain proposed and require separate review.  
**Scope:** Extend the existing human-led YouTube team from a selected idea through creation, editing, publication, distribution, analysis and subsequent reuse or retirement. Format-agnostic: the leader chooses the format for each video.  
**Foundation:** Existing v0.5.0 channel strategy, independently owned research, branding and on-demand Excel ideation remain unchanged. Selection of an idea continues to permit further exploration only.

**Leader decisions:** The overall life cycle and per-video format choice are approved. Scheduling, publication and similar external actions will be performed by a human. Once scope and personas are approved, design YAML transitions and per-video storage mechanics before implementation. The leader requested specialist personas for research verification, thumbnail design, voice/footage, accessibility and rights, to be reviewed individually.

**Personas:** The leader approved the detailed Video Editor / Assembler, six specialist personas and the remaining proposed post-selection roles and their proposed checkpoints. Their approved files are in `personas/`, with receipts in `persona-versions/`. Exact cross-role dependencies, graph, storage and implementation remain subject to separate approval.

## 1. Design principles

1. **The leader directs the work.** Every approval refers to an exact submitted artifact or package; silence is not approval. A decision at one gate does not imply approval at the next.
2. **Single-responsibility roles.** Outputs have clear owners. One human or coding agent may perform multiple roles, but each acts within its defined responsibility. Approved role and skill lists would get one Markdown file per persona; detailed skills can be developed later.
3. **Research remains independent.** The channel-level audience, competitor and topic/search reports are not merged. Any new video-specific research is a separately owned `{researchername}-research-findings.md`, not a replacement for those reports.
4. **Web access is baseline.** Private analytics, channel accounts, uploads, paid ads and other external actions need separate access and permission. When data is missing, report the gap; do not fabricate it.
5. **Keep the helper narrow.** Propose YAML-defined stages and transitions with a Python/SQLite helper for history, provenance, review and dependency checks. AI work still happens in a coding agent or Arena; no autonomous orchestration system or dedicated UI is proposed.
6. **Approval is not an action.** Preparing an artifact, approving a production package or drafting a publishing plan does not itself upload, schedule, promote, spend, edit or delete anything externally. Each external action requires explicit, action-specific authorization, access and a record of outcome.
7. **Avoid assumed rules.** High engagement, search ranking, ideal posting times, a first-hour comment window, a fixed percentage of success, and the need to delete low-performing content cannot be guaranteed. Use measured evidence and clearly marked hypotheses.

## 2. Proposed per-video flow and gates

All stages below are proposed. Leaders can request changes or reject/pause at a gate; a revisit can target a suitable earlier stage with prerequisites satisfied. Optional stages require explicit leader direction and may be marked skipped with a reason rather than silently treated as complete.

| Stage | Owner and main output | Leader checkpoint | Boundaries and dependencies |
|---|---|---|---|
| **A. Start selected video** | Workflow assistant: a video record linking the exact selected idea ID, round, workbook version/hash and selection decision. | Explicitly request starting work on a particular selected ID. | Idea selection alone does not start scripting or production. Multiple selected IDs can become separate records. |
| **B. Video brief & plan** | Video Strategist: goal, proposed audience, format, scope, angle, research questions, success measures, constraints and proposed next actions. | Approve the brief or request changes. | No assumption that a channel has historical analytics. Calendar dates are provisional; approval does not schedule. |
| **C. Video-specific research** | Video Researcher: separate `video-researcher-research-findings.md`, with source links, access dates, key claims, evidence limitations and unresolved questions. | Approve findings as a limited input, request more research or revisit the brief. | Cite independent sources, check time/location/safety where relevant, distinguish audience or demand hypotheses from measurements; do not merge channel-level researcher files. |
| **D. Outline & script** | Scriptwriter: versioned outline and, only after outline approval and explicit authorization to draft a script, a format-appropriate script with source/claim notes. | Separate outline and script approvals. | Script approval is not factual/legal clearance or permission to record. For formats without spoken narration, script can be a structured visual/text sequence. |
| **E. Production plan** | Production Planner: shot/scene list, required graphics, audio, contributor needs, access, equipment, rights and safety considerations, plus proposed practical workflow. | Approve plan and explicitly authorize the intended production activities. | Disclose tool capabilities and missing footage, people, licenses or tools. A plan is not a finished video; no external action occurs from plan approval alone. |
| **F. Create and edit** | Video Editor/Assembler: drafts and a finished candidate, with an asset/rights and version manifest. Separate creator roles may later be proposed if needed. | Review draft(s); separately approve the exact final render and its asset manifest. | Human-provided recording or editing may be needed; the framework must not claim footage, licenses, voice consent or final-quality checks it does not have. Revisions preserve previous renders. |
| **G. Publishing package** | Publishing Copy Specialist: proposed title, description, thumbnail brief or asset, metadata, accessibility items and a preflight checklist. | Approve the package and exact final video together; separately approve any schedule proposal. | Metadata and thumbnail are not presumed accurate or legally cleared. Human must verify rights, claims, captions, format, platform policy and file quality. Separate thumbnail specialist may be proposed if design is needed. |
| **H. Publish** | Workflow assistant records a leader-approved action plan; a human performs scheduling and publication. | Explicit authorization immediately before a specified upload/schedule/publish action, covering account, artifact version and settings. | No account access is assumed. Capture confirmation, platform link and timestamp if available; distinguish proposed, authorized, completed, failed and unverified. Do not call something published without evidence. |
| **I. Distribute & engage** | Distribution Planner: optional channel-specific, versioned promotion/engagement proposal. | Approve each specified external action, platform, content and spend, if any. | No automatic cross-posting, comments, outreach or paid advertising. A plan can be skipped or deferred. No claim that a first-hour response causes algorithmic promotion. |
| **J. Measure** | Performance Analyst: dated, source-labelled observations against the brief's goal and defined measurement window; include missing data, caveats and suggestions. | Approve the analysis as input or request revision/additional observation. | Public evidence and authorized private analytics only. Record dates, denominators and time windows; no access or metrics assumed, no causal inference from one datapoint. Analysis can be repeated on explicit request. |
| **K. Repurpose, update, retain or retire** | Lifecycle Strategist: evidence-linked options and trade-offs for one exact published item. | Select a specific option or retain/monitor; approve any subsequent plan and separately authorize external changes. | Repurposing starts a linked new content record; updates preserve history and check platform capabilities. Retirement, deletion or archiving is never automatic or recommended solely because performance is low. Feed any broader learning back to channel research/strategy only via a leader-approved revisit. |

## 3. Proposed roles and handoffs

The roles below have approved persona files and proposed checkpoints. The table is a high-level summary; the persona files govern the role details. Existing channel-level roles remain separate.

| Proposed role | Single responsibility | Owns | Does not own |
|---|---|---|---|
| Video Strategist | Turn one selected idea into an actionable video brief. | Video brief and goal. | New channel strategy or scripting. |
| Video Researcher | Investigate evidence and claims for the video. | A separate research findings file. | Final script or independent audience/competitor reports. |
| Scriptwriter | Develop the approved brief and research into an outline and script. | Outline and script. | Claim clearance, production or publication. |
| Production Planner | Translate an approved script into a feasible plan. | Production plan and asset requirements. | Actual recording, publishing or licensing approval. |
| Video Editor/Assembler | Assemble and edit available, authorized materials into a candidate video. | Edit versions, final candidate and technical/asset manifest. | Granting rights, deciding publication, claiming unavailable capabilities. |
| Publishing Copy Specialist | Prepare video-level publishing copy and metadata. | Title/description/metadata and thumbnail brief. | Channel-level brand copy, independent thumbnail art or upload. |
| Distribution Planner | Propose optional distribution and engagement actions. | Distribution plan. | Posting, spending, private access or replying without permission. |
| Performance Analyst | Interpret available performance observations. | Dated analysis report. | Accessing private accounts without permission or promising causation. |
| Lifecycle Strategist | Recommend retain, update, repurpose or retire options. | Lifecycle decision brief. | Unilateral external changes or channel strategy decisions. |

**Leader direction on specialists:** Propose and review separate specialist personas for factual verification, thumbnail design, voice/narration, footage, accessibility and rights. The exact split, handoffs, optionality and checkpoints still require review. Specialists do not automatically provide legal certification, private access or capabilities the available tools lack. The editor retains detailed assembly, audio and presentation skills while handing specialist work to the appropriate role. The existing workflow assistant coordinates and records; it is not an autonomous publisher.

## 4. Proposed artifacts and traceability

A possible organization inside the existing channel/idea package:

```text
ideas/<channel-slug>/
  04-ideation/<round-id>/...                 # existing; unchanged
  05-videos/<video-id>/                     # proposed
    video.md                                # source selection and working brief
    01-research/video-researcher-research-findings.md
    02-script/outline.md
    02-script/script.md
    03-production/production-plan.md
    03-production/asset-manifest.md
    04-edit/                              # candidate renders and review notes
    05-publishing/                        # copy, thumbnail, preflight and action record
    06-distribution/                      # optional plans and action records
    07-analysis/                          # dated, repeatable reports
    08-lifecycle/                         # decisions and linked reuse plans
```

The exact folder names, snapshot policy for large media, per-video ID rules, data schema and YAML graph are **not decided or implemented**. Design should retain one idea-local SQLite database unless the leader approves a different model. Video records need stable IDs and pin the original selected workbook, exact selected row ID and actual selection event, approved channel inputs and any parent video for derived work. Multiple videos may link to the same selected idea only by explicit leader request.

Images, audio and video can be large; storage, backups and hash/snapshot mechanics need a practical design and tests before implementation. No hash or SQLite event should be represented as authenticated or tamper-proof.

## 5. Transitions, revisits and repeated cycles

- Model each video's stages and leader gates in a reviewed YAML graph, with explicit prerequisites, optional/skip handling, branches and return paths. The existing helper executes specific Python policies; a graph edit alone does not create functioning logic.
- Request changes loops to the responsible stage and preserves old versions. Reject pauses that work and requires leader direction. A revisit checks prerequisites and flags affected transitive dependents `needs_review`; earlier approvals remain in history but cannot silently be reused. Reaffirmation or a new approval is explicit.
- Upstream channel strategy/research/brand changes can affect selected ideas and linked videos. Proposed dependency logic should identify impacted records and distinguish a historical published version from future work; it must not claim that flagging can undo publication.
- Analysis is repeatable on request against a defined date range. Repurposing creates a linked new video or other content item, subject to its own approvals. Any platform/account-specific action remains individually authorized.
- Scheduled events and external platform state are not controlled by local status alone. Recheck actual external state and record cancellations or changes explicitly before treating them as completed.

## 6. Existing v0.5.0 idea and implementation boundary

The fictional astronomy channel is pinned to v0.5.0, which ends at idea selection and has no migration support. **This proposal does not change it, start a video, or imply it can run a new graph.** If the leader approves a design, review personas and a new graph/guidance first, then separately decide how existing pinned ideas, including the fictional test, could use it. A migration or compatible extension must be explicitly designed, approved and tested; otherwise a fresh compatible test is needed. Do not rewrite provenance or assume prior decisions authorize new stages.

## 7. Leader decisions requested

1. Does this draft cover the intended complete life cycle, with a format chosen per video?
2. Is the proposed role split appropriate, especially the open question about separate research verification, thumbnail design, voice/footage and accessibility/rights?
3. Should scheduling and publication be represented as **leader-performed actions recorded by the helper**, or should a future, separately authorized external integration be designed as well? Neither option gives automatic permission.
4. Once scope and personas are approved, should we design the YAML transitions and per-video storage mechanics before implementing anything?

**No approval is inferred from this draft.**
