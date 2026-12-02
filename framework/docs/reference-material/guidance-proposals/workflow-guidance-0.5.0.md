# Workflow guidance — proposed v0.5.0

**Status:** Draft, for review together with the proposed graph. Not implemented.  
**Purpose:** Human-facing interpretation of the workflow and review rules. It does not execute or authenticate decisions. The graph and tested helper must enforce the structured mechanics; a written instruction alone is not an enforcement mechanism.

## Approval and decisions

The channel leader reviews the exact submitted artifact version, and where applicable the individual item. Do not infer approval from silence. Preserve earlier versions and decisions. Approval of a component is not authorization to create accounts or publish.

- **Approve:** Follow the step's approved successors when their prerequisites are satisfied.
- **Request changes:** Return to the same step for revision and resubmission.
- **Reject:** Pause and ask the leader for direction; do not advance automatically.
- **Revisit:** Select a specific runnable step and validate its prerequisites first.
- **Pause:** Pause; resume only after the leader explicitly directs it.

## Revisits and dependencies

A revisit can target any runnable step whose prerequisites are satisfied. If they are not, block and show what is missing. Mark transitive dependent outputs `needs_review` and preserve their earlier approvals and versions. Do not reuse a flagged output until the leader reviews it in light of changed inputs and explicitly reaffirms it or approves a new version. Follow normal approved transitions once the target has been approved.

## Parallel successors

A step may list more than one approved successor. Each successor must satisfy its own prerequisites and approval gate. The current graph itself is sequential.

## Branding review

### Name

The leader selects a specific name from the submitted shortlist. Record it with its shortlist version. Selecting a name does not authorize creating an account.

### Copy

The short description, long description, and banner tagline are all required; the tagline is not optional. Obtain an explicit decision for each item against its source document version and exact content hash. Advance only when all three are approved.

A changed item needs a new approval. An unchanged item may retain a prior approval only if its exact section content hash is unchanged; preserve the original approval and source version and record the carry-forward explicitly. Do not imply the whole later document was approved when only a section from an earlier version was approved.

### Final package

Present the manifest with the exact approved versions and hashes of brand direction, selected name, each copy item, visual direction, logo, and banner. Final package approval is separate from component approval and does not authorize account creation or publication.

## Idea-local storage and portability

Each idea has its own database, working artifacts and immutable submission snapshots. Preserve the exact pinned graph, this guidance file, and graph-approval provenance with the idea. Resolve the graph's guidance reference relative to the graph file. The guidance file's SHA-256 is pinned in the graph; a missing, mismatched or unsafe reference must block use, not silently fall back to another document. The helper still needs to be designed and tested to implement this behavior.

Relative references must remain valid when an idea directory is moved. Package and back up the database consistently with the snapshots, pinned graph and guidance. An idea package is not itself the shared helper; continuing work requires a compatible helper. SQLite and file hashes are local integrity aids, not authentication or tamper-proof auditing.

## Stage outputs

Paths in the graph are relative to the idea directory. The initial and final strategy use separate working files; preserve approved snapshots of both. Each researcher owns a separate findings file. Branding contains separate direction, name, copy, visual direction, logo, banner and package outputs. Ideation becomes available after the approved brand package and is started only on explicit leader request.


## On-demand ideation rounds — proposed

The leader explicitly requests each round; approval of the brand package does not itself start one. An idea may have only one active round at a time. Creating a new round produces a stable round identifier and working directory; prior rounds, snapshots, selections and events are preserved. The leader can request changes to a submitted workbook, select one or more exact idea IDs for further exploration, reject the round, pause, or revisit an earlier step. A rejected or paused round must not start a new round automatically. A new round after a completed or rejected one requires another explicit leader request.

A submitted `.xlsx` workbook has one `Ideas` sheet with the columns specified in the graph. Each row has a unique stable idea ID within the round. The decision/notes column must be blank in the submitted shortlist: selection and conditions are recorded in the idea database against the exact workbook version and hash, not inferred from spreadsheet cells. Record the selected IDs exactly as the leader supplies them, and reject nonexistent or duplicate IDs. At least one selection is required for a selection approval; reject or request changes instead if none is selected. Unselected rows remain proposals. Choosing ideas permits only further exploration, not scripting, production, scheduling or publication.

Validate the workbook as an actual safe-to-read `.xlsx` file, check the sheet, headers, required fields and ID uniqueness before snapshotting; reject formulas in shortlist cells rather than evaluating them. Bound file and row sizes. A valid workbook or passing checks does not prove factual accuracy, legal compliance or content quality. The concrete validation limits and implementation must be reviewed and tested.

Revisions in a round receive new submission versions and retain earlier snapshots and decisions. When approved upstream strategy, research or branding is revisited, identify dependent round selections for review and preserve their original decisions and files; do not silently reuse flagged selections. No migration of existing v0.4.0 ideas is provided by this proposal.
