# Isolated idea workflow test

**Date:** 28 November 2026  
**Result:** Passed, with limitations below.  
**Method:** An automated fictional end-to-end test ran the helper in separate Python subprocesses inside a fresh temporary copy of the framework. The test created and deleted its own idea directory and SQLite database. No real idea, account or publication was created; all leader decisions were simulated within the temporary test database.

## Checks completed

1. Started a fresh fictional `sky-notebook` idea from the approved graph and preserved approval record without a global database.
2. Confirmed approval without a submission was rejected; requested changes to the initial brief, submitted a revised version and approved it.
3. Stepped through three separately owned research files and the final strategy and brand direction. All content was synthetic test data, not actual research.
4. Verified name selection was required and recorded the simulated choice.
5. Verified the visual step did not activate until the short description, long description and mandatory tagline were individually approved.
6. Submitted simulated visual direction, logo, banner, and a final package containing the generated provenance manifest. Confirmed package approval paused at the unapproved ideation placeholder and ordinary resume was blocked.
7. Moved the idea directory, reopened it using `--idea-dir`, revisited an earlier step, and verified the package became `needs_review`.
8. Confirmed changed pinned graph and missing guidance blocked use. SQLite `PRAGMA integrity_check` returned `ok`.
9. Confirmed no shared `workflow/workflow.db` was created. The temporary files were removed at test exit.

## Other automated coverage

The full suite passed: **11 tests**, including separate checks of idea isolation, collisions, missing or invalid approval records, graph and guidance integrity, copy carry-forward, rejected outputs, revisit, manifest checks, and artifact-section parsing.

## Limitations and finding

- This was an independent **process and workspace**, not a separate AI conversation or independent reviewer. The test was authored and run by the same assistant that changed the framework.
- Simulated approvals are not human approvals. The exercise did not run personas, perform web research, assess real creative quality, create valid image designs, test a real channel, or authorize publication.
- The helper currently accepts arbitrary file bytes for `.png` logo/banner outputs; it enforces the configured filename and snapshot hash but does not validate that the content is a valid image. The test used placeholder bytes deliberately. Human review and separate image validation are still needed; consider adding basic image-format validation if desired.
- Passing tests do not prove correctness, security or tamper-proof history. The approval record and local databases are not authenticated.

## Re-run

From the team root:

```sh
python3 -m unittest discover -s workflow/tests -p 'test_independent_smoke.py' -v
python3 -m unittest discover -s workflow/tests -v
```
