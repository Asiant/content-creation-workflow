# Selective workspace: experimental offline primitives

**Not a usable Drive workspace yet.** These local tools do not connect to Drive, establish a complete inventory, discover all task dependencies, open a workflow, save to Drive, publish a completion record, or refresh a browsable current view. Do not adopt or modify a real project with them. They are building blocks for `selective-drive-workspace-design.md`, and their supplied metadata is not independently authenticated.

## Inventory format

An agent or operator supplies an inventory JSON with exactly `schema`, `project_id`, `generation`, `framework_commit`, and `files`. Each regular file entry has exactly `path`, `size`, `sha256`, and a nonempty ordered `objects` list; each object has exactly `file_id`, `size`, and `sha256`. File IDs in this prototype use ASCII letters, numbers, underscores and hyphens. The framework commit is the full 40- or 64-character lowercase Git object ID; pinning it does not prove the checkout is clean or compatible. A single object's hash must equal the file hash; multipart object hashes identify the individual chunks and the outer hash identifies their reconstructed content. Empty files are supported. Directories are implied by paths; empty directories are not currently represented. This format is experimental, not a completion record or an established migration format.

Example using a **fictional empty file** (the hash is the SHA-256 of zero bytes):

```json
{
  "schema": "arena-selective-workspace-v1/inventory",
  "project_id": "fixture-project",
  "generation": "fixture-generation",
  "framework_commit": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "files": [{
    "path": "notes/empty.txt",
    "size": 0,
    "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "objects": [{
      "file_id": "fixture-object",
      "size": 0,
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
    }]
  }]
}
```

Do not reuse fictional IDs as connector evidence. A schema-valid inventory does not prove that a paginated Drive listing was complete, that objects still exist, that their hashes are trustworthy, or that it represents a completed save. Duplicates, unsafe paths, case collisions, file/directory conflicts, SQLite transient sidecars and excessive sizes/counts are rejected. The limits are 100,000 files, 10,000 objects per file, 16 GiB per file and 64 GiB total.

## Selecting and materializing

For a disposable fixture only:

```sh
python3 framework/runtime/selective_workspace.py validate --inventory /tmp/fixture/inventory.json
python3 framework/runtime/selective_workspace.py plan --inventory /tmp/fixture/inventory.json --path workflow.db --prefix 05-videos/video-001
python3 framework/runtime/selective_workspace.py materialize --inventory /tmp/fixture/inventory.json --payload-dir /tmp/fixture/payload --destination /tmp/fixture/new-idea --path workflow.db --prefix 05-videos/video-001
```

Selection is explicit: `--path` selects a file; `--prefix` selects files beneath a directory. The caller must find *all* required inputs and pinned snapshots; directory membership does not determine workflow dependencies. Downloaded object bytes must already be in the payload directory under their exact object IDs. Verify connector results, securely place each downloaded file under its own ID and avoid filename collisions; the CLI does not call the connector or provide an automated transfer. It hashes each payload and the reconstructed file. Unselected objects need not be local. A failed operation retains a named private staging directory; it never overwrites the destination. Promotion uses Linux atomic no-replace rename and fails closed where unavailable. The resulting tree is partial. Materialization does not check SQLite integrity, workflow pins, provenance, approval status or required media; run no real workflow from that partial tree.

To add selected files later, stop all workspace writers and use `hydrate --inventory INVENTORY --payload-dir PAYLOAD --workspace-dir IDEA --staging-dir STAGING --path FILE --writers-paused`. The workspace, staging and payload directories must be separate and non-overlapping. Existing files are reused only when their size and hash match; changed or symlinked paths stop the operation instead of being overwritten. If `workflow.db` is selected, any SQLite sidecars stop hydration. All destination paths are preflighted before installation, but installations are individual atomic no-replace operations, not a transaction: if one fails, the error lists already installed verified files and retains the staging directory. No cleanup occurs automatically. A `--writers-paused` flag is an assertion, not a lock.

For a verified **standalone local SQLite backup**, `python3 framework/runtime/selective_inspect.py --inventory INVENTORY --database PATH/TO/workflow.db --video VIDEO_ID` offers read-only hints from the recorded parent snapshots, selected video snapshots and latest/approved recorded video media. The database bytes must match the inventory and pass integrity checks; the parent graph identity and recorded required snapshot/media hashes are compared with inventory metadata. It reports older media missing or different but does not classify a historical gap as authorized. Hints do **not** validate actual graph approvals or the video pin, discover all cross-video/unrecorded/task-specific inputs, verify remote objects, or establish workflow readiness. Review and fetch remaining dependencies explicitly before considering any real task.

`compare --baseline OLD --observed NEW` reports added/missing paths, changed bytes and changed object mappings without applying changes. Its output is only as complete and trustworthy as the supplied inventories: an incomplete listing can look like removals. The caller must paginate and inspect the source, present differences for human direction, and preserve exact approved snapshots. This is not conflict resolution or a concurrent-writer safety mechanism.

## Capturing selected local changes

```sh
python3 framework/runtime/selective_capture.py --inventory /tmp/fixture/inventory.json --idea-dir /tmp/fixture/idea --staging-dir /tmp/fixture/staging --path draft.md --path workflow.db --writers-paused
```

The existing idea and staging directories must be non-overlapping. The flag is an operator assertion: stop *all* writers first and keep them stopped until capture finishes. Selected regular files are copied into a new private stage and hashed; missing selected files cause failure, never implicit deletion. `workflow.db` uses SQLite backup and integrity/foreign-key checks, including committed WAL data, with sidecar stability checks. A nonempty rollback journal fails for manual inspection. File/DB metadata checks do not prove no concurrent modification; paused writers remain essential. Existing `snapshots/`, `graph/` and `video-graph/` files cannot be silently changed in a capture. This does not identify all approved artifacts, all dependencies, or validate the workflow; actual decisions remain with existing helpers and the leader. A failed stage is retained for inspection. Potential credential filenames are blocked, but arbitrary secrets cannot be automatically detected: inspect all selected data before any transfer.

`capture.json` reports new/changed/unchanged **selected** files against supplied metadata. It is not a Drive receipt, verified remote state, complete project inventory, backup, or permission to upload.

## Preparing selective transfers

`selective_transfer.py prepare --baseline BASELINE --capture-dir CAPTURE --staging-dir STAGING --part-size BYTES` rechecks the captured bytes, requires a standalone SQLite backup, preserves the supplied baseline, and stages only new or changed file chunks. The default is 90 MiB and the maximum is 100 MiB per object; discover the actual connector limits before choosing a size. Multipart staging does not make a pre-existing inaccessible large Drive file downloadable. A failed staging directory is retained.

The operator may record **actual** connector results in a transfer receipt with `schema` `arena-selective-workspace-v1/transfer-receipt`, `plan_id`, `destination_folder_id`, `state` (`partial`, `uncertain`, `verified`), and `objects`. Every object entry contains `name` (a plan part name), `file_id`, `parent_id`, `size`, `sha256`, `verification` (`remote_sha256`, `download_sha256`, `metadata_only`, or `uncertain`) and `revision` (string or null). `validate-receipt --baseline BASELINE --stage STAGE --receipt RECEIPT` checks supplied claims; it cannot contact Drive. A verified receipt requires exact IDs, parent, sizes, hashes and content verification for *every* part; metadata or size alone never suffices. Inspect ambiguous uploads before retrying and retain partials.

`candidate --baseline BASELINE --capture-dir CAPTURE --stage STAGE --receipt RECEIPT --output NEW_JSON` rechecks the capture and staged chunks and creates a **candidate inventory**, preserving every unchanged baseline entry and never inferring deletions. It does not overwrite an output. The prior baseline's completeness, authenticity, object existence and verification history have not been established; the new inventory is not a published completion record or a recoverable completed save. These helpers cannot implement the required save protocol until baseline provenance, full transfer evidence, completion-last and resume validation are implemented.

No Drive object, deletion, approval or external action is created by these utilities. Actual upload, completion-last, safe retry orchestration, external-edit reconciliation and current-view refresh remain unimplemented.

## Experimental local completion and projection evidence

`selective_validate.py` compares a standalone, paused-writer SQLite backup and locally available pinned files against an inventory and checks recorded parent/video snapshots and media against inventory metadata. It rejects SQLite sidecars and verifies pinned graph/provenance through the existing helpers. It does not discover every task dependency, validate remote content or authenticate the supplied inventory. **All recorded media must be present in the inventory with matching hashes; historical-gap authorization is not implemented.** A missing or changed recorded media file is rejected even if someone supplies a gap assertion. This conservative restriction must not be relaxed until active, historical, cross-video and action dependencies are audited.

`selective_seal.py baseline` and `advance` can create local *candidate* completion records, and `check` checks their shape and relationship to inventory bytes. `baseline` requires explicit operator assertions that listing scope is complete and writers are paused; `advance` checks the previous supplied record, transfer receipt, inventory, pinned core and prior generation linkage. Both require supplied content-verification evidence for each object and the inventory. None of these assertions or connector responses is independently authenticated or fetched, and neither command checks that a completion record exists on Drive or was uploaded last. A candidate record is not a completed save. The caller must separately propose every save to the user, receive explicit confirmation, perform and inspect each operation, and verify a final marker only after the required content is verified. These utilities cannot enforce that interaction or ordering and are not a ready-to-use save workflow. In particular, local `check` does not establish that the marker is authentic, current, complete or remotely present.

`selective_projection.py` describes a conservative **offline** current-view protocol for one already verified completed-inventory path. A plan requires a complete supplied listing for the target name, verified source bytes, a separate history folder, and (for replacement) an exact match with a prior managed-view receipt. It stages a new object under a unique name, preserves the recognized previous object in history, and expects final verified content and a complete final listing containing exactly one target name before issuing a local projection receipt. It does not perform, order, atomically lock, or recover Drive operations, authenticate evidence, ensure listing completeness, manage folders, or prevent concurrent external changes. Intermediate states may lack a browsable current file. Stop and inspect uncertain operations; never blindly retry or overwrite an unrelated file. The caller must test the connector's supported move/rename behavior and obtain confirmation for the save first. Stable updates of large binary files remain unproven; files above the supplied connector limit are refused and a manual playable copy or managed chunks must be considered. Projection receipts are not approval records and do not transfer approvals.

## Adoption discussion and external-change review

`selective_adoption.py` accepts a **supplied, flattened** observation and produces a read-only discussion report. Its input has schema `arena-selective-workspace-v1/adoption-observation`, `root_folder_id`, boolean `listing_complete`, and `objects`. Each object must have exactly `id`, `parent_id`, `name`, `kind` (`folder`, `file`, `native`, `shortcut`, or `other`), `size` (integer or null), `sha256` (lowercase hash or null), and boolean `downloadable`. Folder `size` and `sha256` are null. Each listed object has one parent, including children of subfolders; the root is identified separately. The caller must supply every page for every folder and report incomplete or truncated results accurately. Do not convert unknown metadata to invented sizes or hashes. Connector metadata is only an observation and cannot prove the bytes.

For a disposable listing:

```sh
python3 framework/runtime/selective_adoption.py --observation /tmp/fixture/listing.json --transfer-limit 104857600 --output /tmp/fixture/adoption-report.json
```

The report flags ambiguous names, unsafe paths, sidecars, missing core files, unsupported/unavailable items, incomplete metadata, unreachable objects, and configured transfer/workspace limits. It describes in-place and separate-copy trade-offs. Even a report with no structural blockers is **not** proof of complete scope, byte integrity, workflow compatibility, approval status or readiness, and is not permission to adopt. It does not inspect database contents or establish active versus historical media. It does not make any Drive calls. A real adoption still requires complete read-only inspection, exact byte verification and the user's choice and explicit approval before writes.

`selective_reconcile.py` reports supplied inventory differences for human review; it never imports, merges, overwrites or transfers approvals. To compare selected local files, stop all writers and use:

```sh
python3 framework/runtime/selective_reconcile.py observe-local --baseline /tmp/fixture/baseline.json --directory /tmp/fixture/idea --path draft.md --writers-paused --output /tmp/fixture/local.json
python3 framework/runtime/selective_reconcile.py report --baseline /tmp/fixture/baseline.json --observed /tmp/fixture/observed.json --local /tmp/fixture/local.json --listing-complete --output /tmp/fixture/review.json
```

The local observation hashes only explicitly named existing regular files. Omitted paths—including unhydrated remote media—are **unknown**, not local deletions. Missing selected files fail rather than implying deletion. The live `workflow.db` cannot be observed this way; review a consistent SQLite backup separately. The paused-writers flag is an assertion, not a lock. The report marks simultaneous observed local/remote changes as potential conflicts and calls out workflow state, pins and snapshots as sensitive, but it cannot identify every approved artifact: **every** difference requires individual human direction. `--listing-complete` is also an assertion, not evidence that Drive pagination was complete; an incomplete listing may falsely appear to show missing files. Supply only reviewed, verified data; separately fetch and hash any bytes before considering import. Actual connector listing, approval decisions and import operations are not implemented here.

## Experimental injected-transport executors and mailbox

The repository now includes experimental open, save and current-view executors (`selective_open_executor.py`, `selective_save_executor.py`, `selective_projection_executor.py`). Disposable in-memory tests exercise confirmed save, content readback, completion-last, selective reopen without unrelated media, a separate projection refresh, and several interrupted/ambiguous-operation recovery cases. **There is not yet a verified live Google Drive adapter or a complete task-readiness implementation.** The caller must supply a trustworthy transport, genuine user confirmation and externally coordinate paused writers and the single active session. These tests do not establish that a supplied inventory is complete or authenticated, automatically reconcile edits in the Drive current view, prove approvals, or validate unrecorded dependencies.

The executor transport contract is `stat(id)` returning `{file_id,parent_id,name,size,sha256}`, `read(id)` returning exact bytes, `find(parent,name)` returning `{complete,file_ids}` after a complete exact-name listing, `create(parent,name,bytes)` creating a new object without overwrite, and (for projection) `move(id,old_parent,new_parent,new_name)` without overwrite. Remote SHA-256 is required for retained objects; selected/new objects are additionally read back and hashed. Reads and writes are limited to 100 MiB per object; no inaccessible existing large media is silently chunked. `find.complete` is only as truthful as the adapter, including pagination and shared-drive scope. The save executor rechecks the prior marker/inventory and remote object metadata, produces a proposal, requires a true confirmation callback, checks local capture bytes, uploads new immutable parts and inventory, and creates the completion record last. If an upload or move outcome is uncertain, it stops; a later attempt requires confirmation again and inspects exact names before reuse. If a completion marker already exists, missing referenced parts are not recreated. A projection refresh separately asks for confirmation, stages the replacement, preserves the old current object in history and verifies the final unique name; approval snapshots are separate. Stop for manual review if any result is ambiguous.

The `selective_mailbox.py` command provides a **file-mailbox handoff**, not a built-in Google Drive client. It can run the executors while a trusted Arena agent or manual operator performs each requested action. The agent must use the actual current connector schema and never claim that a constructed response is independent evidence. The program logs a `mailbox_request` event naming a new request JSON. It waits for the exact response filename in that request. A response JSON has exactly `{ "schema": "arena-selective-workspace-v1/mailbox-response", "id": REQUEST_ID, "ok": true, "value": VALUE }`; publish it atomically only after the corresponding real operation is resolved. For failures use `ok: false` and stop for inspection. `read` writes the exact raw bytes to the requested `output_payload` file before publishing a response whose value is null; `create` supplies an `input_payload` file for the operator to upload. The request and response ID must match. The mailbox retains all request/response files and payloads; use a private directory outside Git and outside project folders, keep secrets and temporary authorized URLs out, and clean up only with appropriate permission.

Operator obligations for each request:

- `confirm`: show the exact proposal to the user and wait for an explicit decision; respond with that boolean, never infer consent from a prior save. A refusal must not trigger any writes.
- `stat`: retrieve the exact ID and actual parent, name, size and SHA-256; a missing or untrusted hash is a blocker, not a fabricated value. A transport result must use the exact contract above.
- `read`: download the exact ID using a supported connector operation, preserve raw bytes and respect the discovered download limit. Do not assume UTF-8 text encoding for binary data or claim a successful read if the response is truncated.
- `find`: list **all** pages for the exact name in the exact folder, including relevant shared-drive settings; inspect any incomplete/truncated result. Return `complete: false` if completeness is not established. Names must be safely escaped in connector queries. Never treat a partial listing as an empty result.
- `create`: only after the executor's confirmation, upload the provided workspace payload as a new ordinary file in the specified folder; do not convert it, overwrite another object or alter sharing. Return the actual created ID. If the outcome is uncertain, report failure, retain the stage and inspect before retrying.
- `move`: verify the exact ID and its current parent first; only then rename/move the recognized managed object, removing the old parent when adding a new one. Never overwrite a destination or move an unrecognized file. On an uncertain result, stop and inspect rather than repeating blindly.

The local computer workflow can use the same handoff with manual transfers and local file reads/writes; it does not create a framework login. This still requires a working, operator-verified method for obtaining hashes, IDs and actual bytes. Arena tool calls and responses are not automatically dispatched by the mailbox; the agent must drive them. The `save` and `refresh-view` commands emit confirmation requests; `open` returns a last-task **suggestion**, and the user may redirect before work starts. Historical missing media is still rejected; current-view reconciliation, task-specific dependency discovery, complete adoption and live connector integration remain incomplete.

## Recorded parent-step prerequisites

For a **parent-only**, standalone local workflow snapshot, `selective_parent_readiness.py --inventory INVENTORY --idea-dir IDEA --step STEP` checks the pinned parent graph and approval provenance with the existing helper, verifies core bytes, and reports each direct recorded prerequisite's approval state and inventory/local snapshot hash. Paused workflows, missing or changed prerequisite snapshots and missing/different inventory entries are reported as blocked; malformed core, SQLite sidecars, unsupported video-enabled workflows and specialized ideation operations fail closed. This is not a complete task dependency resolver or permission to perform a workflow action: unrecorded/user-provided inputs, deeper or specialized workflow requirements, framework compatibility, task eligibility and external dependencies still require review, and the existing helpers remain responsible for enforcing every gate. A partial workspace is not a complete backup. Inspect only a stable, quiescent copy: file and database checks are not atomic against concurrent writers. The implementation temporarily changes the parent helper's module-level path globals and is not thread-safe; invoke it as an isolated CLI process, not concurrently in a shared Python interpreter.
