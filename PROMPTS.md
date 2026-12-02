# Prompts for the YouTube team workflow

Use these prompts with a coding agent or Arena while it is working in this project folder. They are **natural-language requests**, not terminal commands or a new application interface. The agent interprets them, checks the actual workflow state and uses the existing helpers. Words such as “start,” “approve” or “authorize” apply only to the exact scope you name.

This is a supervised, single-person, single-instance POC. Use one agent/instance at a time. The video helper is a candidate, not hardened production software. Nothing in this document authorizes an action by itself: examples are templates until you actually send one.

## Path and placeholders

```text
channel/<channel-slug>
channel/<channel-slug>/video/<video-id>
```

- `<channel-slug>` is the stable folder slug for the channel idea, such as `city-gardening`. It is separate from the channel's display name.
- `<video-id>` identifies a specific video record, such as `video-01`. It is not the ID of a selected idea in the shortlist.
- A selected shortlist idea has its own **round ID** and **idea ID**, for example `round-0001` and `IDEA-001`. Video records retain this source lineage.
- These are logical prompt paths, not necessarily filesystem paths. Complete idea folders live under `ideas_root` in `framework/settings.json` (default: `ideas/`). If an idea is elsewhere, give its full path; do not assume a changed setting moved it.
- Replace angle-bracketed placeholders with your own values. IDs shown here are examples, not existing records. The agent should ask when an important value, target or decision is missing or ambiguous.

## Quick start and resume

### Start a new channel

```text
Start Channel
```

The agent should ask for the channel slug, display name and enough information about your goal to begin. You can provide them immediately:

```text
Start channel/<channel-slug>
Display name: <channel name>
Goal: <what this channel is about and who it is for>
Constraints: <optional constraints>
```

This explicitly requests a **new** channel idea. The agent should use the fresh-video initializer so the new idea has both parent and video workflow support, and should not overwrite or adopt an existing idea. It can prepare the first eligible brief and present it for your decision; it must not approve it for you. Starting a channel does not start ideation or authorize a video, script, production or publication.

### Resume a channel

```text
Resume channel/<channel-slug>
```

The agent checks the current parent workflow state, relevant history, pinned inputs and pending reviews, then tells you where work stopped and what can happen next. It may continue the eligible work you requested, but must stop at the next leader decision or separate authorization. It must not create a missing idea or silently switch to a different idea root.

### Start a video for a selected idea

```text
Start channel/<channel-slug>/video
```

The agent checks for a current approved shortlist selection. It asks which selection to use if needed and asks for a video ID/display name if missing. If the parent prerequisites or selection are unavailable, it explains the blocker instead of inventing a selection or bypassing the graph. If the existing channel was not initialized for video, it must not adopt or migrate it.

You can provide the exact values upfront:

```text
Start channel/<channel-slug>/video/<video-id>
Video name: <display name>
Source: <round-id> / <selected-idea-id>
```

Starting a video authorizes **exploration only**. It does not authorize script drafting, production, upload, scheduling or publication. The video format is selected and reviewed for that video, not assumed for every video.

### Resume a video

```text
Resume channel/<channel-slug>/video/<video-id>
```

The agent checks parent and video state, current source lineage, flags and pending checkpoints, then reports what is ready or blocked. If you omit `<video-id>`, it should ask when the target is unclear. If you say `Resume` or `Resume the same`, it may use the target from the current conversation only when unambiguous; in a new session, provide the path rather than assuming the previous session is available. Resume never means automatically approving flagged work or granting a new authorization.

## Check progress or history

```text
Status channel/<channel-slug>
Status channel/<channel-slug>/video/<video-id>
History channel/<channel-slug>
History channel/<channel-slug>/video/<video-id>
```

Ask for a concise summary, current blockers or the latest submitted artifact if useful. Video `status` and `history` can reconcile stale sources and persist `needs_review` flags; they should not be described as strictly read-only. If there are multiple videos and you ask to list them, the agent may inspect records read-only; it must not edit the database directly to change workflow state.

## Channel ideation and selection

```text
Start ideation for channel/<channel-slug>
```

Only start a round after you explicitly ask and the parent prerequisites are satisfied. The agent prepares the shortlist workbook for your review; it must not select ideas for you. Use an exact round and one or more exact IDs:

```text
Select <idea-id> from <round-id> for channel/<channel-slug>
Select <idea-id-1> and <idea-id-2> from <round-id> for channel/<channel-slug>
```

Selection permits further exploration only. You can instead request changes to, or reject, the current round. A spreadsheet edit alone is not a recorded decision.

## Review a specific checkpoint

```text
Approve <step or artifact> for channel/<channel-slug>
Approve <step or artifact> for channel/<channel-slug>/video/<video-id>
Request changes to <step or artifact> for channel/<channel-slug>/video/<video-id>: <feedback>
Reject <step or artifact> for channel/<channel-slug>/video/<video-id>: <reason>
```

The agent should show the exact current submission and record your explicit decision against its actual ID/version. If several items are awaiting review, it should ask which one you mean. A rejected item may pause progress. Channel naming and the three brand-copy items have separate decisions; approving one is not approval of the others unless you explicitly name them.

To revisit and review downstream work:

```text
Revisit <approved step> for channel/<channel-slug>
Revisit <approved step> for channel/<channel-slug>/video/<video-id>
Reaffirm <flagged step> for channel/<channel-slug>/video/<video-id>: <review note>
```

A revisit can flag dependent work `needs_review`; approvals and old versions remain in history. Reaffirm only after inspecting the exact flagged work and its current prerequisites. Parent-source and derived-source reviews are separate. The agent must not claim a blanket approval or force recovery by editing SQLite. For a rejected item, request an explicit resume/revision and identify the exact item; other unresolved rejections may keep the video paused.

## Separate video permissions

These requests are distinct. The agent must first check prerequisites and clarify the exact scope; approval at one gate does not imply another.

```text
Authorize script drafting for channel/<channel-slug>/video/<video-id>
Authorize production for channel/<channel-slug>/video/<video-id>: <specific tasks and resources>
Skip <optional component> for channel/<channel-slug>/video/<video-id>: <reason>
```

An approved outline is required before script authorization. Production authorization follows a separately approved production plan and the helper's supported task rules. Optional components can be skipped only when the current plan allows it and the reason is recorded. Fact, rights and accessibility reports and the final render and package remain separately reviewed.

## Human external actions

The helper **does not upload, schedule, publish, distribute or change an external platform**. You do those actions yourself, only after an exact, separate authorization. Do not put passwords, access tokens or other credentials in prompts, scope fields or evidence.

```text
Authorize <upload | schedule | publish> for channel/<channel-slug>/video/<video-id>
Performer: <person>
Platform/account: <account identifier, no credentials>
Settings: <exact settings>
Timing: <time or none>
```

The agent checks the approved package and the action scope and records the authorization. Before you act, ask:

```text
Check action <action-id> for channel/<channel-slug>/video/<video-id>
```

Afterward, report what actually happened; don't ask the agent to invent evidence:

```text
Record action <action-id> for channel/<channel-slug>/video/<video-id>
Outcome: <completed | failed | unverified>
Evidence or note: <your report, without credentials>
```

A human report is not independently verified platform evidence. An upload or schedule is not proof of publication. A check is point-in-time and cannot lock an external platform. For cancelling a reported schedule, authorizing distribution, or updating/retiring/deleting a published video, specify the exact action and ask the agent to use the corresponding separate authorization/check/report operations. A plan or lifecycle decision alone does not grant permission for an external action.

## Distribution, analysis and lifecycle

```text
Start distribution for channel/<channel-slug>/video/<video-id> as <cycle-id>
Skip distribution for channel/<channel-slug>/video/<video-id> as <cycle-id>: <reason>
Start analysis for channel/<channel-slug>/video/<video-id> as <cycle-id>
Start lifecycle review for channel/<channel-slug>/video/<video-id> as <cycle-id>
```

These cycles require a current recorded publication state and explicit initiation (or explicit skip where supported). Reports and plans require their own review. A distribution plan approval is not authorization to post. A lifecycle selection such as `repurpose`, `update` or `retire` is not by itself authorization to take the follow-up action.

For a derived video, explicitly request it from the exact approved `repurpose` lifecycle decision. The agent should inspect and bind the current source context and retain the original lineage. Starting a derived video permits exploration only.

## Starting a new session

Open this project folder in the new coding-agent or Arena session, then send a prompt from above. A useful first message is:

```text
Read AGENTS.md and PROMPTS.md, then resume channel/<channel-slug>/video/<video-id>.
```

If no channel exists yet, use `Start Channel` instead. The agent should read the current files and workflow state rather than rely on memory of a different session. If required dependencies, storage access or state are unavailable, it should explain the blocker and ask rather than claim an action succeeded. Cloud filesystem behavior and live SQLite synchronization are not validated; the settings path does not itself integrate with or back up a cloud provider.

## Agent execution rules

1. Read `AGENTS.md`, this file, `README.md`, `framework/settings.json`, and the relevant command reference in `framework/docs/`. Use the current persona and pinned graph/guidance for the task.
2. Treat these prompts as intent, not as permission to bypass the workflow. Check actual status and prerequisites before acting. Use `framework/runtime/video_candidate_cli.py` and `framework/runtime/workflow_helper.py` as appropriate; inspect their help and documented arguments when needed.
3. For a new video-enabled channel, use `video_candidate_cli.py fresh`. The parent helper's `start` alone does not add video support. Never adopt/migrate an old idea, overwrite a target, or create a real idea without an explicit start request.
4. For video operations, use actual returned selection, submission, decision and action IDs. Do not manufacture outcomes or equate a selected idea with permission to write a script, produce media or publish.
5. Request an explicit decision for each checkpoint and separate permission for script drafting, scoped production and each human external action. Show the exact submitted artifact for review. Stop on missing permissions, invalid state, failed integrity checks or ambiguous targets.
6. Creative work is performed by the agent within the appropriate persona; the helper only records and checks mechanics. Do not claim that local records authenticate users, prove rights or verify platform actions.
7. Respect the user-managed backup approach: remind at meaningful points, but do not automatically copy media or claim a backup was made. No cloud account access, creation or platform action is implied.
