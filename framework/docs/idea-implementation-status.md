# Idea-centered workflow implementation

**Status:** v0.5.0 graph and on-demand Excel ideation implemented and tested locally. The fictional `everyday-astronomy-test` completed a human-led path from the initial brief through one ideation selection; this does not test every revision or revisit path. Automated tests simulate leader decisions and are not actual approvals. The separate proposed video lifecycle is not implemented.

## Approved graph and persona

- v0.5.0 graph: `workflow-versions/workflow-0.5.0.yaml`, SHA-256 `73891852d00d80fe43fdf6dfb09892a4b295c90352f5333cb13744c7c26cfc08`.
- Its hash-pinned guidance is stored at `workflow-versions/guidance-proposals/workflow-guidance-0.5.0.md`. Its draft status heading reflects the text reviewed for approval; the graph approval record approves the graph and this exact guidance hash.
- Graph approval provenance: `workflow-versions/workflow-0.5.0.approval.json`.
- Content Ideator: `../personas/content-ideator.md`; approval provenance is `../persona-versions/content-ideator-2.0.0.approval.json`. Its proposal-time notes are historical; this status document records implementation.

## Behavior

A leader-requested round creates `04-ideation/round-NNNN/`. The helper validates a bounded `.xlsx` workbook, retains immutable snapshots, records specific selected IDs and notes against the exact workbook and input versions, and permits later rounds only on explicit request. Upstream revisits flag affected rounds for review. See `idea-commands.md` for the interface, exact workbook columns, constraints and decision flow.

The v0.4.0 graph remains available only for ideas pinned to it or explicitly started on it; no migration to v0.5.0 is provided. Old fictional tests, their databases, earlier graphs, and the shared design-history database were removed by explicit leader direction. There is no global database.

The helper, files and SQLite are not authenticated or tamper-proof; graph policy fields are implemented as specific Python logic rather than a general YAML engine. Workbook validation does not verify content accuracy or legal compliance. Any real publication requires separate authorization and appropriate review.
