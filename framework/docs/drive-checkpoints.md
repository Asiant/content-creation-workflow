# Arena-connected idea checkpoints (experimental v1)

This is a **local packaging tool plus agent orchestration**, not a Drive filesystem, sync service or Drive client. SQLite and all workflow/media processing stay on a local filesystem. One person and one active session per idea are assumed. Manually coordinate stale copies or simultaneous sessions; there are no locks, leases, head checks, merges or sync. A checkpoint grants no artifact, production, publication, purchase, account or other approval. Existing gates remain in force.

## Important limitations before use

- **Historical deletion gaps are not yet supported.** Every database-recorded media reference, even an old one, must still be present and match. An idea with previously authorized deleted media fails preparation/verification; do not remove references or invent media to bypass this. This is intentionally stricter than the requested historical-gap behavior and prevents acceptance for such projects.
- The capture requires *all* workflow, SQLite and other idea-file writers stopped from before preparation until it finishes. The tool cannot enforce that assumption. The database backup API is coordinated with a copied tree and a before/after inventory; this does not prove absence of concurrent writes.
- Validation checks SQLite integrity/foreign keys, the parent graph and approval provenance with the existing helper, the video pin when present, all recorded snapshots and all recorded video media references. It does **not** identify unrecorded external input dependencies, authenticate decisions, prove legal clearance, validate arbitrary user-authored content, or establish remote durability. The user must review the scope and dependencies. Archived references to media outside the idea are not gathered.
- Built-in names/extensions reject some common credential files, but cannot reliably detect secrets in arbitrary content. Inspect the complete idea and staging for credentials or temporary authorized URLs **before capture/upload**; never put them in the idea, archives, settings, receipts, Git, or chat. The complete idea contents are sensitive.
- Local validation and synthetic test receipts do not establish that any actual Drive upload/download or restore was tested. Connection settings do not prove access. Connector transfer limitations may prevent an actual operation. The agent must discover capabilities and check them each session.
- These utilities require the current compatible framework, PyYAML and openpyxl. The recorded Git commit is the checkout's HEAD if available, otherwise `unknown`; it does not attest uncommitted changes, source provenance, or guarantee compatibility. An unknown commit is not a migration instruction. Existing builders and documents with absolute paths are not rewritten; restore to a compatible layout or review them manually. Unsupported pinned workflows/format fail closed; no adoption or migration is done.

## Configuration

Existing `framework/settings.json` and `ideas_root` semantics are unchanged. Optionally copy `framework/checkpoint-settings.example.json` to ignored `framework/checkpoint-settings.json` and edit locally. `storage_mode` is `local-only` (default) or `arena-drive-checkpoints`; `destination_folder_id` is a Drive **ID**, not a URL or filesystem path; `local_working_directory` and `temporary_staging_directory` are local paths relative to the team root or absolute. The CLI uses the staging setting when `--staging-dir` is omitted. The agent uses the mode, folder ID and working directory as preferences; configuration alone neither connects nor authorizes access. `local_working_directory` does not change `ideas_root`; choose an explicit `--idea-dir`/restore destination. Do not put IDs for real destinations in tracked examples. Do not put credentials in settings.

## Local commands (no connector calls)

Run from the team root after agreeing the exact scope and pausing writers:

```sh
python3 framework/runtime/checkpoint.py prepare --idea-dir /local/ideas/example --staging-dir /local/checkpoint-staging --part-size 94371840 --writers-paused
# Use the checkpoint_dir printed above; one new UUID directory per attempt.
python3 framework/runtime/checkpoint.py verify --checkpoint-dir /local/checkpoint-staging/CHECKPOINT_DIRECTORY
python3 framework/runtime/checkpoint.py restore --checkpoint-dir /local/checkpoint-staging/CHECKPOINT_DIRECTORY --destination /local/ideas/restored-example
python3 framework/runtime/workflow_helper.py status --idea-dir /local/ideas/restored-example
```

Part size is in bytes, selected **after** discovering the actual connector limit; it is not a guarantee that the connector can transfer the result. The internal file inventory (`inventory.json`) and external transport manifest (`manifest.json`) are distinct; neither hashes itself. The manifest hashes the inventory and ordered raw tar parts. The later completion record hashes the manifest and each exact remote object. Empty files and directories are retained. SQLite sidecars are excluded because `workflow.db` is captured via SQLite backup; everything else *inside* the idea is included, including files named cache, audit or review. External research cache, external cleanup/audit receipts, other ideas, root scratch files, original uploads outside the idea and legacy framework archives are not included. Identify and preserve those separately if needed. Nothing is deleted remotely or locally by this workflow; cleanup is a separately authorized action after preservation is verified.

Restore verifies in a private sibling staging directory, then uses Linux atomic no-replace rename; it fails where unavailable or if the destination exists. It does not silently adopt, overwrite or migrate an existing project. A failed restore is not presented at the requested path. Verification uses fixed limits (16 GiB/file, 64 GiB total, 100,000 entries), rejects links, special files, path traversal, collisions, duplicate/unexpected/missing archive members and unlisted parts. A checksum is compared to actual bytes, not merely repeated from a manifest. No automatic local or remote cleanup/pruning occurs.

## Arena agent: save (remote operations, not local CLI calls)

1. Discover the current Google Drive connector tools and schemas with Arena. Check connection, capabilities, limits and accessibility. If disabled/disconnected/error, explain the required user action and stop. Resolve the configured destination ID, follow shortcuts to their target, confirm it is a folder and that the actual destination is accessible and writable. Do not guess an ID. Ask the user to confirm save scope and destination; pause all writers.
2. Prepare and run local `verify` as above; inspect limitations and secrets. Record the checkpoint UUID. Use a unique versioned naming convention in the destination, e.g. `checkpoint-UUID-manifest.json`, `checkpoint-UUID-inventory.json`, `checkpoint-UUID-archive.part00000` and ultimately `checkpoint-UUID.complete.json`. Upload each as **new** binary objects (never convert to Workspace documents, overwrite existing files, or change sharing). If metadata supplies a name different from the local name, the receipt `name` still uses the local manifest name; preserve a mapping from it to the exact Drive ID.
3. Respect the discovered per-call limits. Set part size accordingly; inventory and manifest themselves must also fit. If not transferable, stop incomplete. Resumable mechanisms may require transient authorized URLs: never persist these in settings, archives, Git or receipts. An uncertain result must be reconciled using recorded IDs and UUID/object names, checking every page and exact object metadata/content before retrying. Do not blindly create duplicates; stop for user review if ambiguous. Keep partial objects for recovery, never delete them automatically.
4. Get exact uploaded IDs and sizes. Verify every object's **content** using a matching trustworthy remote SHA-256, or download/read back the exact bytes and hash SHA-256 locally. Record revision/available metadata. A size-only or metadata-only result is not content verification. If content verification is unavailable, keep the checkpoint incomplete and explain why. Never claim that metadata proves a tested restore.
5. Write an agent-supplied receipt as below. Run `checkpoint_receipts.py completion` only when every required object is verified. This validates local bytes again and checks evidence consistency, but cannot independently contact Drive or prove the agent's reported result. Upload the completion record as a new binary object **last**, then record its exact remote ID in a `completed` local receipt and validate it. A completion record references the exact object IDs, sizes and hashes, not itself. If completion upload is uncertain, inspect before retrying. Report IDs/links from connector results, verification method/limitations, and restore instructions. Keep all earlier completed checkpoints.

## Arena agent: list / open / restore (remote operations)

1. Discover tools and schemas afresh. Check connection, folder access and shortcuts as above. List all pages of the actual destination; search for the documented completion-record naming convention. Download candidate completion records, run `checkpoint_receipts.py candidate --receipt RECORD` on each, and ignore partial uploads, malformed records, records for another folder and records without a completion record. Candidate checks do **not** prove object existence or content. Treat duplicates/ambiguous IDs as a manual recovery issue.
2. Show checkpoint UUIDs and any connector-supplied creation times/IDs to the user and let them select. No automatic latest convention is implemented. Download the selected record's exact manifest, inventory and ordered parts by recorded IDs to a local staging directory, using their original local names. Respect discovered download limits and check byte content. Never trust names or size alone. Obtain download data via supported connector mechanisms, not a hard-coded URL.
3. Run `checkpoint_receipts.py completion-check --receipt RECORD --checkpoint-dir DIRECTORY` to compare the downloaded bytes with the exact object hashes in the completion record, then run local `verify` and `restore`. Completion checks cannot authenticate a forged record or independently query Drive. If an object is missing or hashes mismatch, stop; leave partials for manual recovery. Explain any known gaps and limitations. Resume using the exact returned path with existing `--idea-dir` commands and the compatible framework. Restoration is not an approval.

## Receipt and record schemas / example

Schema strings are `arena-idea-checkpoint-v1/inventory`, `/transport`, `/receipt`, and `/completion` (all prefixed by `arena-idea-checkpoint-v1`). Exact fields and version enforcement are in the local utilities. Inventory holds ID, UTC time, idea name, workflow identity, framework commit/unknown, entries (`path`, `type`, and file `size`/`sha256`), exclusions, gaps and limitations. Transport holds `checkpoint_id`, inventory object (`name`, `size`, `sha256`) and ordered part objects of the same shape. No credentials or authorized URLs belong in any of these.

A receipt is a JSON object with `schema`, `checkpoint_id`, `destination_folder_id`, `state` (`partial`, `uncertain`, `verified`, or `completed`), `objects`, `limitations` (array of strings) and `completion_record_id` (null until uploaded). Each object has exactly `name`, `file_id`, `size`, `sha256`, `verification` (`remote_sha256`, `download_sha256`, `metadata_only`, or `uncertain`) and `revision` (string or null). IDs and hashes must come from actual connector results and local computed hashes; the following is schematic and must not be used as evidence:

```json
{
  "schema": "arena-idea-checkpoint-v1/receipt",
  "checkpoint_id": "00000000-0000-4000-8000-000000000000",
  "destination_folder_id": "EXAMPLE_FOLDER_ID",
  "state": "partial",
  "objects": [],
  "limitations": ["Example only; no transfer performed"],
  "completion_record_id": null
}
```

```sh
python3 framework/runtime/checkpoint_receipts.py validate --checkpoint-dir DIRECTORY --receipt RECEIPT.json
python3 framework/runtime/checkpoint_receipts.py completion --checkpoint-dir DIRECTORY --receipt VERIFIED_RECEIPT.json --output COMPLETION.json
python3 framework/runtime/checkpoint_receipts.py candidate --receipt COMPLETION.json
python3 framework/runtime/checkpoint_receipts.py completion-check --checkpoint-dir DIRECTORY --receipt COMPLETION.json
```

A `/completion` record contains `checkpoint_id`, `destination_folder_id`, exact object records, `limitations` and `evidence_source`. It can be created only from a `verified` receipt containing every required object and content-verification method. After upload, store the returned completion ID in the receipt and set `state` to `completed`; a partial/interrupted/uncertain receipt cannot become a completion record. These are **agent-supplied connector results**, not independent local Drive verification. Fake connector payloads suffice for unit tests but prove no live transfer.
