# Idea-centered artifact layout — proposal

**Status:** Historical approved proposal; implementation and the approved v0.4.0 graph are described in `idea-implementation-status.md` and `idea-commands.md`.  
**Recorded direction:** The leader agreed to one database per idea and a friendly idea name. After this proposal, the leader explicitly directed deletion of old fictional runs, graph versions and the shared design database; references below to preserving existing runs or a team-design database describe the earlier scope and are superseded. Migration remains out of scope.

## Proposed layout

```text
youtube-team/
├── personas/                         # Shared roles
├── workflow/                         # Shared helper, graph versions, tests, team-design DB
└── ideas/
    └── india-finance-learning/       # Stable, readable idea folder name
        ├── idea.md                   # Display name, purpose, and pinned graph reference
        ├── workflow.db               # Idea-specific state, decisions, and history
        ├── graph/                    # Exact pinned graph and approval provenance
        ├── 01-strategy/
        │   ├── initial-brief.md
        │   └── final-strategy.md
        ├── 02-research/
        │   ├── audience-researcher-research-findings.md
        │   ├── competitor-researcher-research-findings.md
        │   └── youtube-topic-search-researcher-research-findings.md
        ├── 03-branding/
        │   ├── brand-direction.md
        │   ├── channel-name-options.md
        │   ├── channel-copy.md
        │   ├── visual-direction.md
        │   ├── logo.png
        │   ├── banner.png
        │   └── brand-package.md
        └── snapshots/                # Immutable submissions grouped by step
```

The stage directories are working files; exact submissions and approvals continue to reference immutable snapshots. Each researcher owns a separate file. A separate package can contain all of an idea's data without including other ideas. The framework and helper are not automatically part of that package, so continuing a workflow still requires a compatible helper and its dependencies.

## Identity and scope

- Idea display name is human-friendly and can be changed independently of the stable, unique folder slug. The idea name is not necessarily the eventual channel name.
- For the first implementation, propose one workflow execution per idea. Keep any internal ID needed by the helper as an implementation detail. Multiple independent experiments within one idea are not designed or approved yet; revisit that separately if needed.
- Store the idea database, pinned graph, graph-approval provenance, working artifacts and submitted snapshots together. Keep design decisions in the shared team-design database.

## Required mechanics to design and test

1. Add explicit per-idea roots and database selection to the narrow helper and logger; avoid creating or silently selecting the wrong database. Existing commands and v0.1/v0.2 histories must remain usable.
2. Define safe, portable relative paths for idea-local snapshots, graphs and package links. Verify path containment and reject unsafe names or collisions. Moving an idea directory must not require rewriting artifact references.
3. Pin an exact approved graph and hash inside each idea and retain verifiable provenance of the existing leader approval. Design how the separate design-level graph approval is checked and recorded without inventing a new human approval. Do not silently weaken the graph-approval gate.
4. Propose and seek approval for a new graph version with stage-relative output paths, separate initial and final strategy working files, and unchanged review gates. Existing approved graph snapshots must not be edited.
5. Preserve individual name and copy approvals, dependency checks, revisit/reaffirmation behavior, hashes and final package manifest. Keep publication, account creation, and automated agents out of scope.
6. Test fresh idea initialization, multiple isolated idea databases, graph provenance, exact snapshot hashing and manifest validation, moving an idea directory, missing/tampered files, collision/path safety, revisit behavior, and existing v0.1/v0.2 regression tests. SQLite history is not an authenticated or tamper-proof audit log.
7. Back up the database consistently with its pinned graph and snapshots. If writes are active, use an appropriate consistent SQLite backup procedure rather than assuming an arbitrary live file copy is safe.
8. Update documentation and agent instructions only when the implementation reflects the agreed behavior. Test with a fresh fictional idea, with explicit new leader approvals. Do not move or import decisions from prior runs.

## Review requested

Approve, revise, or reject this proposal before changing the framework. A new graph version still requires its own explicit approval before it is used. No real channel or publication is authorized.
