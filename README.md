# YouTube AI team — human-led framework

A channel leader directs the work and approves each checkpoint. The framework contains reusable role descriptions, reviewed workflow definitions and local helpers; it does not run independent agents or perform external actions. Approval of an idea permits exploration only, not script drafting, production, account creation or publication.

## Project layout

```text
youtube-team/
├── README.md
├── AGENTS.md
├── PROMPTS.md          # Natural-language start/resume and review prompts
├── framework/
│   ├── settings.json    # Configurable root for complete idea folders
│   ├── personas/        # Current personas and their approval records
│   ├── workflows/       # Reviewed graph/guidance files, receipts and lean scope
│   ├── runtime/         # Parent and fresh-video candidate helper code
│   ├── docs/            # Commands, status and retained reference material
│   ├── tests/           # Automated tests and fictional fixtures
│   └── experiments/    # Unsupported fixture and prototype code
└── ideas/               # Individual idea-local work; not reorganized
```

Current personas live in `framework/personas/`; persona approval records are in `framework/personas/approvals/`. Reviewed workflow files and their receipts are in `framework/workflows/`. The parent v0.5.0 graph supports explicit, repeatable ideation rounds. The video extension is a **fresh-only candidate for a supervised single-person, single-instance POC**, not hardened production software; it does not adopt or migrate existing ideas. It records lean media references rather than automatically copying media. See `framework/docs/video-extension-implementation-status.md` for the leader-accepted POC limits, test evidence and remaining risks.

The workspace is **not currently a Git repository**. Historical proposals, receipts and superseded files have therefore been preserved in `framework/docs/reference-material/` and, where still needed or historically retained, `framework/workflows/` and `framework/personas/approvals/`. A verified `pre-reorganization-framework.zip` there retains the original framework source files, excluding ideas, pending a Git-backed preservation decision. This local archive is not an independent backup. Do not delete historical files on the assumption that Git can restore them. The older files can be reconsidered after a durable Git history or other preservation is explicitly established and verified.

## Commands

For natural-language prompts to give a coding agent or Arena, including start and resume examples, see `PROMPTS.md`. These prompts do not bypass review or authorization gates.

Run from the team root. Python, PyYAML and openpyxl are required.

- Experimental offline checkpoints and Arena Drive orchestration: `framework/docs/drive-checkpoints.md`.
- Selective Drive workspace proposal and offline primitives (not yet an end-to-end integration): `framework/docs/selective-drive-workspace-design.md` and `framework/docs/selective-workspace-primitives.md`.
- Parent command reference: `framework/docs/idea-commands.md`.
- Fresh-video candidate reference: `framework/docs/video-candidate-commands.md`. This covers supervised POC use, not hardened production deployment.
- Tests: `python3 -m unittest discover -s framework/tests -v`.
- Unsupported fixture commands: `framework/docs/video-fixture-commands.md`.

For example, the parent helper's status command is `python3 framework/runtime/workflow_helper.py status --idea IDEA_SLUG`. Creating a new idea requires an explicit leader request. A video-enabled fresh idea must use the candidate fresh initializer; simply running the parent `start` command does not add video tables.

`framework/settings.json` configures `ideas_root`, defaulting to `ideas` relative to the team root. An absolute path is also accepted. Each complete idea folder—including its SQLite database, snapshots, written artifacts and media—lives under that root. Changing the setting does not move existing ideas; `--idea-dir` can address a particular existing location. This is a filesystem path, not a cloud integration. Fresh initialization requires Linux atomic no-replace rename; cloud-synced and network-mounted filesystems have not been validated, particularly for a live SQLite database. See `framework/docs/idea-commands.md`.

## Decisions, lineage and backup

The leader chooses names and explicitly reviews short and long descriptions, banner tagline, assembled brand package and each subsequent checkpoint. Start ideation rounds only on explicit request and record exact selections. Script, specific production tasks and each human external action require separate authorization. The local records do not authenticate identities or independently prove legal rights, factual accuracy or platform state.

Each idea keeps its own local database, pinned workflow, artifacts and snapshots; the framework reorganization does not migrate, adopt or change existing ideas. For a real project, the user must arrange and verify a consistent backup of the entire idea package and its media, particularly after approvals, before replacing/deleting media or major revisits, and before/after external actions. A hash cannot restore missing files. Workspace persistence is best-effort and size-limited. The helper neither creates nor verifies backups.
