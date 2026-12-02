# Selective workspace: experimental offline primitives

**Not a usable Drive workspace yet.** These local tools do not connect to Drive, establish a complete inventory, find dependencies, open a workflow, save to Drive, publish a completion record, or refresh a browsable current view. Do not adopt or modify a real project with them. They are building blocks for `selective-drive-workspace-design.md`, and their supplied metadata is not independently authenticated.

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

Selection is explicit: `--path` selects a file; `--prefix` selects files beneath a directory. The caller must find *all* required inputs and pinned snapshots; directory membership does not determine workflow dependencies. Downloaded object bytes must already be in the payload directory under their exact object IDs. Verify connector results, securely place each downloaded file under its own ID and avoid filename collisions; the CLI does not call the connector or provide an automated transfer. It hashes each payload and the reconstructed file. Unselected objects need not be local. A failed operation retains a named private staging directory; it never overwrites the destination. Promotion uses Linux atomic no-replace rename and fails closed where unavailable. It creates a new partial tree, not an incrementally hydrated existing working folder. It does not check SQLite integrity, workflow pins, provenance, approval status or required media; run no real workflow from that partial tree.

`compare --baseline OLD --observed NEW` reports added/missing paths, changed bytes and changed object mappings without applying changes. Its output is only as complete and trustworthy as the supplied inventories: an incomplete listing can look like removals. The caller must paginate and inspect the source, present differences for human direction, and preserve exact approved snapshots. This is not conflict resolution or a concurrent-writer safety mechanism.

## Capturing selected local changes

```sh
python3 framework/runtime/selective_capture.py --inventory /tmp/fixture/inventory.json --idea-dir /tmp/fixture/idea --staging-dir /tmp/fixture/staging --path draft.md --path workflow.db --writers-paused
```

The existing idea and staging directories must be non-overlapping. The flag is an operator assertion: stop *all* writers first and keep them stopped until capture finishes. Selected regular files are copied into a new private stage and hashed; missing selected files cause failure, never implicit deletion. `workflow.db` uses SQLite backup and integrity/foreign-key checks, including committed WAL data, with sidecar stability checks. A nonempty rollback journal fails for manual inspection. File/DB metadata checks do not prove no concurrent modification; paused writers remain essential. Existing `snapshots/`, `graph/` and `video-graph/` files cannot be silently changed in a capture. This does not identify all approved artifacts, all dependencies, or validate the workflow; actual decisions remain with existing helpers and the leader. A failed stage is retained for inspection. Potential credential filenames are blocked, but arbitrary secrets cannot be automatically detected: inspect all selected data before any transfer.

`capture.json` reports new/changed/unchanged **selected** files against supplied metadata. It is not a Drive receipt, verified remote state, complete project inventory, backup, or permission to upload. No object, deletion, approval or external action is created by these utilities. Upload, completion-last, safe retry, external-edit reconciliation and current-view refresh remain unimplemented.
