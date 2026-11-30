# Coordinator schedule prompt template

The schedule prompt is the effort's settings and the coordinator's memory. Fill in each section, and delete a section only when it does not apply. Write each decision as an instruction, with its date, time, and source, such as "(user, 2026-11-24 15:07 UTC)". Edit state in place and prune closed threads instead of appending override banners. Keep protocol steps short; `SKILL.md` and `reference/landing.md` hold the full rules.

```markdown
Check that the active <effort> worker threads are making real progress, and nudge or correct them if not. Load the coordinating-worker-threads skill.

Base branch: <main, or the branch this effort lands on>. Staging branch (if used): <origin/<effort>/staged, or "none">.

Autonomy & pushing (user, <date>): <push each landing / push batches of ... / push staging only; advance waves autonomously or ask between waves>.

Worker cleanup (standing user skill default, or user override <date>): archive finished workers/sub-coordinators and replaced still-running wedged threads with update_thread({ thread: <id>, archived: true }) (plus stop_running_turn: true when wedged) and delete finished workers' verified remote branches per reference/landing.md; leave already-stopped errored threads unarchived; omit remove_worktree.

CI webhooks: <supported / unavailable — check via gh run list --commit <sha>>.

Orb setup: <none, or provider, orb_size per role, git lfs pull, required PATH/build env vars>.

Tracker: <artifact URL, or "none">.

Threads:
- <role>: <thread ID> (<worktree path, or orb>, branch <branch>, model <model and effort>). Scope: <what it does>. May change: <paths>. Must not change: <paths>. Closing scope (user, <date time>): <when it stops and what happens then>.

Settled / excluded items (for multi-wave audits): <none, or IDs/decisions later reviewer waves must not re-report>.

Rented machines: <none, or the user's request with its date, provider, wait deadline and last provisioning result or machine ID, job script, where logs go, and "this request covers one machine only">.

Check-in (follow SKILL.md "The check-in"):
1. Call get_current_time() and wrap each active worker's get_thread_status in try/catch (check agentState/updatedAt and executorStartup.status). Check branches (<runner worktree log/status, or git ls-remote origin refs/heads/<branch>>), locks (`lslocks` on <lock paths>), and rented machines. Use read_thread before nudging idle or >25m tool_use workers.
2. Act per SKILL.md: progressing (no message); stalled/hung (concrete next step or subagent_stop); fabricated (quote real tool output; 3rd restarts); rule break (stop and undo) or narrow scope question (check overlap, approve/redirect, update May change); reported commit (verify raw tool outputs, chronology, diff, then land/integrate); errored/startup-failed/wedged (stop_running_turn archive if wedged, restart on <model> from verbatim message 1, switch saturated orb provider, update Threads); finished work (land or integrate onto pushed staging branch, confirm idle, notify dependents, delete clean remote branch, archive with update_thread, remove here, tell user). If all workers wait on the user or none remain, pause this schedule (enabled: false) and ask whether to clear (sub-coordinators clear automatically upon reporting completion).

Rules for workers (user, <date>): <never push target branch, never create CI subscriptions, scope only, ask before narrow out-of-scope edits, locks, never git stash on runners, avoid large blocking Task fan-outs on orbs, commit (+ push on orbs) and inspect SHA before calling send_thread_message in a later tool call, report only tool output, no weakened tests or tolerances>.

How workers check their work (user, <date>): <exact verified commands for tests, linters, reviews, measurements>.

Acceptance bar (user, <date>): <what a change must show to land, and what to reject even when nothing got worse>.

Landing (follow reference/landing.md): landing path <path>; gate <command> <under flock <lock>>; <hardware runner thread or extra suites and when to skip>; <mechanical repairs allowed>; known flaky tests: <names and rerun rule>. Self-check GATE_DONE rc=0 and gated SHA on disk, stop monitor, then run the fetch + merge-base --is-ancestor origin/<base> HEAD + push HEAD:<base> + ls-remote command from reference/landing.md. Queue: <queued commits>.

Other coordinators on this branch: <thread ID, held vs free paths, what to notify and when — never poll peers in the worker check-in loop>.

Then give a short update: one line per thread saying progressing, nudged, corrected, landed, or archived. Don't repeat a full report when nothing changed.
```
