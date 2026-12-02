# Idea workflow commands (v0.5.0)

The assistant must obtain the leader's explicit approval to start an idea and at every checkpoint. The commands implement state management, not agent execution. Run them from the team root; these examples do not themselves authorize decisions.

## Create and inspect an idea

```sh
python3 framework/runtime/workflow_helper.py start --idea india-finance-learning --display-name 'India finance learning'
python3 framework/runtime/workflow_helper.py status --idea india-finance-learning
python3 framework/runtime/workflow_helper.py history --idea india-finance-learning
```

`--idea` is a stable folder slug (1–64 ASCII letters, numbers, underscores, or hyphens; first character alphanumeric) under the configured ideas root. The separate display name in `idea.md` is human-readable and can be edited without changing the slug. One idea has one workflow execution for now. Creation refuses an existing idea directory. A failed creation due to filesystem or database errors can leave an incomplete directory: inspect it and remove or repair it deliberately before retrying; never overwrite existing data blindly.

## Configure complete-idea storage

Set `ideas_root` in `framework/settings.json`. For example, the default is:

```json
{"ideas_root": "ideas"}
```

A relative path is resolved from the team root; an absolute path identifies a different parent directory. Each idea folder, including `workflow.db`, pinned graph, snapshots, working artifacts and media, lives beneath this root. `~` and environment variables are not expanded. The configured path and its ancestors must not be symlinks or non-directories. Invalid settings fail closed. If the settings file is absent, `ideas` is the default.

Changing the setting affects subsequent slug-based lookups and fresh creation; **it does not move, adopt or migrate an existing idea**. The same slug could exist independently in two roots. To open a particular existing idea after changing the setting, use `--idea-dir` with its full path. Do not change the setting during an active operation; fresh initialization checks that the setting did not change between its planning and parent-start steps.

This setting is a filesystem path, not a cloud provider integration or a backup. The user chooses the path and handles any synchronization. A live SQLite database on a synchronized or network-mounted filesystem may suffer locking, synchronization or corruption issues; those filesystems and their crash behavior have not been validated. A normal local filesystem is the recommended POC location. The video fresh initializer additionally requires Linux atomic no-replace rename supported by that filesystem.

The new idea contains its own `workflow.db`, working stage folders, immutable `snapshots/`, and `graph/` containing the exact pinned graph, guidance and a copy of the graph's approval record. References are relative to the idea directory. An internal identifier is used inside the database; it is not a user-facing idea name. No global database is used.

## Submit and review

Write the step's output at the idea-relative path stated by the graph. From the team root:

```sh
python3 framework/runtime/workflow_helper.py submit --idea india-finance-learning --step initial_channel_brief --file ideas/india-finance-learning/01-strategy/initial-brief.md
python3 framework/runtime/workflow_helper.py decide --idea india-finance-learning --step initial_channel_brief --decision approve
python3 framework/runtime/workflow_helper.py decide --idea india-finance-learning --step initial_channel_brief --decision changes --note 'Leader feedback'
python3 framework/runtime/workflow_helper.py decide --idea india-finance-learning --decision revisit --target initial_channel_brief
```

For naming, `decide --step channel_name --decision approve --name 'Exact shortlisted name'` records the leader's choice. For copy, approve each separately using `--item short_description`, `--item long_description`, and `--item banner_tagline`. Identical previously approved sections may be explicitly carried forward using `--carry-forward`. `brand-manifest --idea SLUG` produces the required provenance manifest after its prerequisites are approved. The assembled package remains a separate approval.

## On-demand ideation

Only start a round after the leader explicitly asks. Once branding and all prerequisites are approved, the ideation step becomes `available` but does not start on its own. One round can be active at a time.

```sh
python3 framework/runtime/workflow_helper.py ideation-start --idea india-finance-learning --note 'Leader requested ideation'
python3 framework/runtime/workflow_helper.py status --idea india-finance-learning
python3 framework/runtime/workflow_helper.py submit --idea india-finance-learning --step content_ideation --round-id round-0001 --file ideas/india-finance-learning/04-ideation/round-0001/video-idea-shortlist.xlsx
python3 framework/runtime/workflow_helper.py decide --idea india-finance-learning --step content_ideation --round-id round-0001 --decision approve --select IDEA-001 --select IDEA-002 --note 'Leader selected these ideas'
```

Use real, explicitly selected IDs in place of examples. At least one unique exact ID is required. `--decision changes` requests a revision; `--decision reject` rejects the round and pauses the idea until explicit resume or revisit. A fresh round requires a fresh leader request. After an upstream revisit, affected rounds are flagged `needs_review`; once prerequisites are approved again, use `--decision reaffirm` for a previously completed selected round or `--decision changes` to revise it. Reaffirmation must follow an explicit leader review. To flag one round directly, use `decide --decision revisit --target content_ideation --round-id round-0001`.

The workbook must be a real `.xlsx` file, at most 5 MiB, with an `Ideas` sheet and these exact headers in this order: `Idea ID`, `Working title`, `Viewer need`, `Angle`, `Sources`, `Assumptions / risks`, `Leader decision / notes`. Supply 1–200 rows. The first six cells of each row must be nonempty text; IDs are 1–64 ASCII letters, digits, underscores or hyphens, beginning with a letter or digit, unique case-insensitively within the round. Leave the last column blank. Formulas, macros and external workbook links are rejected; archive and cell limits apply. The workbook is a versioned snapshot; selections and conditions live in SQLite and are never inferred from spreadsheet edits. Workbook versions increment across all rounds in an idea.

## Moving and backup

Copy the entire idea directory, including `workflow.db`, `graph/` and `snapshots/`; do not change or omit the pinned files. When SQLite may be receiving writes, take a coordinated backup using SQLite's backup API and ensure it corresponds to the copied snapshots; an arbitrary live copy is not guaranteed consistent. Review links inside user-authored artifacts too: portability of an arbitrary absolute link is not guaranteed by the helper.

After moving an idea, use the same compatible framework with:

```sh
python3 framework/runtime/workflow_helper.py status --idea-dir /path/to/moved-idea
python3 framework/runtime/workflow_helper.py history --idea-dir /path/to/moved-idea
```

Use `--idea-dir` instead of `--idea` for other commands as well. It only opens an existing idea; it does not create one. The helper checks the pinned graph, approval provenance and guidance on each operation and checks referenced snapshots as they are used. A missing or changed pinned file blocks operations. These checks do not authenticate a human decision or prevent deliberate database tampering. The copied provenance preserves the original framework approval event, not an independently authenticated signature.

The logger supports `history --idea-dir DIR` for inspecting the idea database. Do not use `workflow_log.py record` to bypass the workflow helper's review gates.

## Limits

- New `--idea` starts default to the approved v0.5.0 graph and check its graph-side approval record before creating an idea. The record preserves the leader decision and graph hash; it does not authenticate the decision. Existing v0.4.0 ideas remain pinned to their graph and cannot automatically use v0.5.0 ideation; no migration is supported.
- PyYAML and openpyxl are required. Workbook validation checks format and structure, not factual accuracy, creative quality or legal compliance.
- Graph policy fields state intended behavior; the helper implements specific rules in Python rather than dynamically executing arbitrary YAML policies. Adding a graph version or policy requires code review and tests.
- Selecting video ideas authorizes further exploration only. No scripting, production, scheduling, account creation, publication, financial compliance or trademark clearance is authorized.
