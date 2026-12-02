# Video workflow: fresh ideas and lean media — leader-directed scope

**Status:** Scope change directed by the leader; implementation is in progress.  
**Context:** Supersedes the earlier proposed adoption and full media-copy approach for future implementation. Historical proposals and approval receipts remain unchanged as a record of what was previously reviewed.

## Leader direction

1. **Drop adoption into an existing idea's SQLite database.** Support the new workflow for freshly created ideas instead. A fresh idea still needs its own SQLite database and the channel and video workflow records initialized from the beginning. Existing v0.5.0 ideas, including the fictional astronomy test, are not migrated or modified.
2. **Use a leaner media approach.** For now, advise the leader to take backups at appropriate points rather than automatically making duplicate media snapshots. Preserve exact version identity using a recorded idea-relative path, byte size and cryptographic hash for each reviewed media file; check it before treating the recorded approval as applicable. The helper does not create a backup or upload files elsewhere.

This interpretation avoids claiming a durable media snapshot when only the working file and a hash exist. A later user clarification can change it.

## What this means for media

- A media approval references the exact file bytes reviewed, via a recorded hash, size and path. A later change at that path must be detected and must block reuse of the old approval; the leader reviews a new version or restores the original from their backup.
- A hash verifies matching bytes; **it cannot restore a missing or overwritten file**. If the file is missing, altered or inaccessible, the helper must report that the approved media cannot be verified and must not claim it still has the reviewed file.
- **Remind the leader to back up** the full idea package at meaningful points: after final media/package approval, before replacing or deleting reviewed files, before major revisits or reorganization, and before/after a human publishing action as appropriate. The leader chooses the destination and performs the backup. The reminder does not establish that a backup exists or was tested.
- Arena workspace persistence is best-effort and subject to practical size limits; substantial media may exceed it. The leader should arrange appropriate durable storage and verify their backup. No cloud, external disk, account integration or automatic transfer is assumed.
- This applies to media files. Existing versioned Markdown/Excel artifacts and their review history continue under the previously approved workflow rules; no existing snapshots are deleted.

## Fresh workflow boundary

The new channel and video graphs, schema initialization and narrow helper still require implementation and testing. A new idea must be initialized with the appropriate approved graph/guidance and one idea-local database; simply using the existing v0.5.0 `start` command does not make video stages available. Preserve the leader's separate permissions for script drafting, production, human-performed publication and follow-up actions. No AI runner, external integration or UI is required.

The earlier compatibility preview and fixture-only prototypes remain historical development work, not supported adoption tooling. No automatic creation of a new idea, video, backup or publication is authorized by this scope change.
