# YouTube AI team — human-led framework

## Purpose

A channel leader directs an AI team for developing a YouTube channel. The leader makes decisions and approves checkpoints. Persona files describe responsibilities; the helper tracks workflow mechanics. Neither creates independently running agents or authorizes publication.

## Shared rules

- Web access is a baseline capability for every role. Cite relevant external evidence and flag uncertainty.
- Access to private accounts, creating accounts, publication and other external actions require separate permission.
- The leader's explicit decision is required at each checkpoint. Preserve exact submissions and earlier decisions; do not infer approval from silence.
- Approved personas and skill lists are in one Markdown file per role under `personas/`. Detailed skills can be developed later.
- Each researcher owns a separate `{researchername}-research-findings.md` file.

## Approved personas

- `personas/channel-strategist.md`
- `personas/audience-researcher.md`
- `personas/competitor-researcher.md`
- `personas/youtube-topic-search-researcher.md`
- `personas/brand-strategist.md`
- `personas/channel-naming-specialist.md`
- `personas/brand-visual-designer.md`
- `personas/brand-copywriter.md`
- `personas/content-ideator.md` — persona and checkpoint approved.
- `personas/video-editor-assembler.md` — persona and proposed checkpoints approved; post-selection workflow is not yet implemented.
- `personas/fact-verification-specialist.md` — persona and proposed checkpoints approved; graph and implementation are separate.
- `personas/thumbnail-designer.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/voice-narration-specialist.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/footage-visual-assets-specialist.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/accessibility-specialist.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/rights-permissions-specialist.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/video-strategist.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/video-researcher.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/video-scriptwriter.md` — persona and proposed checkpoints approved; graph and implementation are separate.
- `personas/production-planner.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/publishing-copy-specialist.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/distribution-planner.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/performance-analyst.md` — persona and proposed checkpoint approved; graph and implementation are separate.
- `personas/lifecycle-strategist.md` — persona and proposed checkpoint approved; graph and implementation are separate.

The approved v0.5.0 graph supports manually triggered, repeatable content ideation rounds. The post-selection video extension has a **fresh-only candidate tested with fictional workflows, but is not ready for real use**; see `workflow/video-extension-implementation-status.md` and `workflow/video-candidate-commands.md`. It does not migrate existing ideas. Media use integrity-checked references and user-managed backups rather than automatic duplicate media snapshots. An introduction video is an optional later production deliverable requiring separate approvals.

## Framework and ideas

`workflow/` contains the shared helper, approved v0.5.0 graph and pinned guidance, graph approval records, and tests. There is no global database. `AGENTS.md` and personas remain at the team root. The helper requires Python and PyYAML; ideation workbook validation also requires openpyxl. It does not run AI tasks.

Each new idea lives under `ideas/<idea-slug>/` with its own `workflow.db`, stage-organized working outputs, immutable submission snapshots, pinned graph, guidance and copied graph-approval provenance. The idea's display name is separate from its stable folder slug. One idea has one workflow execution for now. See `workflow/idea-commands.md` for commands and backup guidance.

The approved branding phase includes separate checkpoints for direction, name selection, short and long descriptions, the mandatory banner tagline, visual direction, logo, banner, and the final package with provenance. After branding, the leader may explicitly start ideation rounds and select specific ideas from an Excel shortlist. Approvals never authorize account creation, scripting, production or publication.

Old fictional tests and superseded graph files were deleted at the leader's explicit confirmation. The leader subsequently directed removal of the shared design-history database. Graph approvals are preserved alongside the corresponding graphs; approved persona files remain. Earlier individual historical persona approval events were not retained. There is no migration support: existing ideas remain pinned to their own graph. A v0.4.0 idea cannot automatically use v0.5.0 ideation.

## History and tests

Idea workflow events are held in each idea's own database. The graph's approval record preserves the original leader decision and exact graph hash. Local databases, approval records and hashes are not authentication or tamper-proof audit systems.

Back up the complete idea directory consistently, including its database, snapshots, pinned graph and guidance; see `workflow/idea-commands.md`. Run the local test suite with `python3 -m unittest discover -s workflow/tests -v`.
