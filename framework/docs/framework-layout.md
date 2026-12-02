# Framework layout

```text
youtube-team/
├── README.md
├── AGENTS.md
├── framework/
│   ├── settings.json  # Configured parent directory for complete idea folders
│   ├── personas/      # Current roles; approvals/ holds existing receipts
│   ├── workflows/     # Reviewed graphs, guidance, scope and receipts
│   ├── runtime/       # Parent and fresh-video candidate mechanics
│   ├── docs/          # Current command/status guidance and retained reference material
│   ├── tests/         # Automated tests and fictional test helpers
│   └── experiments/   # Unsupported fixture and copied-media prototypes
└── ideas/             # Default idea root; configurable without moving ideas
```

The user preferred Git history to separate framework `history/` or `versions/` directories. This workspace is **not currently a Git repository**, so old proposals and approved records have been preserved in the working tree for now. Historical proposals are under `docs/reference-material/`; a byte-verified `pre-reorganization-framework.zip` there contains the original framework files and no ideas, pending a Git-backed preservation decision. This archive is not an independent backup. All previously retained graph versions and receipts remain in `workflows/`, and persona approvals remain in `personas/approvals/`. Some reviewed files are still needed by the runtime. None should be removed until a durable Git history or another preservation method exists, and runtime dependencies and receipts have been reviewed. Git alone is not a backup of idea databases or media.

The runtime checks reviewed workflow bytes and receipts. Parent receipts retain their historical logical `workflow-versions/…` paths; the helper maps those logical paths to the current physical `framework/workflows/` files without rewriting approval receipts. Historical design documents may contain old paths, which are preserved as historical context. Use current `idea-commands.md` and `video-candidate-commands.md` for operational paths.

The fresh-video candidate remains experimental and fresh-only; no existing idea has been adopted, migrated or modified. Creating a real idea or performing a real external action requires separate authorization.
