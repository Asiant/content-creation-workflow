# Proposed framework folder structure

**Proposal for discussion only — no files have been moved.** This concerns the reusable framework, not the structure or contents of individual ideas. It preserves fresh-only behavior; it does not propose migration of existing idea databases.

```text
youtube-team/
├── README.md                    # Entry point: what is usable and how to start
├── AGENTS.md                    # Instructions for coding agents / Arena
└── framework/
    ├── personas/
    │   ├── active/              # Current approved specialist personas
    │   └── history/             # Versioned personas and approval receipts
    │
    ├── workflows/
    │   ├── channel/             # Parent strategy, branding and ideation workflow
    │   │   ├── current/         # Clearly labeled active graph and guidance
    │   │   ├── versions/        # Immutable approved graphs, guidance and receipts
    │   │   └── proposals/       # Unapproved or superseded drafts
    │   └── video/               # Post-selection lifecycle workflow
    │       ├── current/         # Clearly labeled graph, guidance and scope
    │       ├── versions/        # Immutable approved design/graph and receipts
    │       └── proposals/       # Drafts and superseded proposals
    │
    ├── runtime/
    │   ├── channel/             # Parent state, ideation and branding mechanics
    │   ├── video/               # Candidate per-video mechanics and initialization
    │   ├── shared/              # Only genuinely shared helpers, such as logging
    │   └── cli/                 # Thin command entry points and argument handling
    │
    ├── docs/
    │   ├── getting-started.md   # Prerequisites and safe entry points
    │   ├── commands/            # Parent and candidate command references
    │   ├── status/              # Current implementation and known limitations
    │   └── design-history/      # Historical design decisions and test reports
    │
    ├── tests/
    │   ├── channel/             # Parent and ideation tests
    │   ├── video/               # Candidate lifecycle and safety tests
    │   └── fixtures/            # Small fictional test inputs, not user projects
    │
    └── experiments/             # Explicitly unsupported prototypes/fixture code
        ├── fixture-workflow/
        └── old-snapshot-prototype/
```

## Why this grouping

- **Approved definitions vs. implementation:** personas and workflow specifications explain roles and gates; runtime code enforces the supported mechanics. The code does not automatically execute arbitrary YAML.
- **Current vs. historical:** active material is easy to find while versioned approved files, receipts and superseded proposals remain traceable. A `current/` directory should contain a documented pointer or deliberate copy; it must not silently overwrite the canonical approved version.
- **Supported candidate vs. experiments:** the fresh-only candidate stays visibly labeled as a candidate; old fixture and copied-media prototypes cannot be mistaken for supported runtime or the lean-media approach.
- **Tests vs. real work:** reusable test inputs and code live with the framework. Actual idea-local databases, submitted artifacts, media references and snapshots are not part of this proposal.
- **No new product layer:** this is ordinary project organization, not a new UI, orchestration engine, integration or external publication service.

## Mapping from today's files

| Today | Proposed home |
|---|---|
| `personas/*.md` | `framework/personas/active/` |
| `persona-versions/` | `framework/personas/history/` |
| Parent approved workflow and guidance under `workflow/workflow-versions/` | `framework/workflows/channel/versions/` |
| Video approved graph/design/receipts under `workflow/workflow-versions/` | `framework/workflows/video/versions/` |
| `workflow_helper.py`, `branding_review.py`, `ideation_review.py` | `framework/runtime/channel/` |
| `video_workflow_candidate.py`, fresh initializer and inspectors | `framework/runtime/video/` |
| `video_candidate_cli.py` and parent command entry point | `framework/runtime/cli/` |
| `workflow/tests/` | `framework/tests/`, grouped by scope |
| Persona/workflow proposals and status/command documents | Relevant `proposals/` and `docs/` folders; retain historical context |
| Fixture-only helpers and old copied-media snapshot prototype | `framework/experiments/`, clearly marked unsupported |

The exact split of shared logging, validation and graph-checking code should follow dependency review rather than forcing every module into a category prematurely. A dependency manifest (for example `pyproject.toml`) could be added if we later agree on packaging; that is not required just to organize the files.

## Important before any actual reorganization

1. **Review the proposal with you first.** This document does not move, delete, overwrite or rename files.
2. Existing modules, tests, CLI commands, approval receipts and pinned artifacts refer to particular paths; simply moving folders would break them. Map dependencies and update entry points deliberately, retaining compatibility wrappers where useful.
3. Preserve approved files and receipts byte-for-byte, their relationships, history and hashes. Verify all pin and provenance checks after any relocation. Do not rewrite historical approvals to make a move work.
4. Preserve the currently stopped fictional walkthrough and all existing ideas without adopting, moving or modifying their databases. A separate compatibility review is needed before changing how an old idea locates framework code; it is not permission to migrate it.
5. Implement any approved reorganization in small, reversible steps, updating documentation and running automated tests after each step. Keep the candidate visibly non-production-ready until its remaining safety work is resolved.
