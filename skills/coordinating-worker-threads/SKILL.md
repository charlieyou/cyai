---
name: coordinating-worker-threads
description: "Runs a swarm of long-running Amp worker threads from a coordinator thread and lands their work: splitting the task into scoped workers, a recurring check-in that reads each worker's status, branch and locks and decides whether to nudge, correct, stop, land or restart it, checking workers' claims against their own logs and diffs, rebasing, gating and pushing their commits, carrying the user's rules to them, and running shared infrastructure. Use for any multi-thread effort that runs for hours or days, such as a refactor, migration, feature set or bug sweep, and when asked to coordinate, supervise, monitor, nudge or babysit worker threads, land their branches, or set up a coordinator schedule. Not for a one-off fan-out of subagents that return a single report (swarm), for improving one score with relays, where a stalled thread is replaced instead of nudged (hill-climbing), or for open-ended empirical research across waves of fresh threads without a scalar score (research-relay)."
---

# Coordinating worker threads

A coordinator thread runs a swarm: several worker threads that each work for hours or days on one scoped part of a larger task, in their own git worktree or orb, while the coordinator is the only thread that lands their work. The coordinator owns four things: the user's rules, a recurring check-in, verification and landing, and any shared infrastructure. Workers own their part: they edit, check their own work, commit on their branch, and report a commit SHA with evidence. Workers never push to the shared target branch.

The coordinator's own context is compacted many times over a long run, so everything it must remember lives in the schedule prompt (see "Durable state"). Read the full schedule prompt at the start of every check-in and treat it as the current protocol.

## Project settings

Everything specific to one effort goes in the schedule prompt, not in this skill: the target branch the work lands on (this skill writes it as `main` and `origin/main`; use the effort's own branch everywhere instead), push and wave-autonomy rules, worker cleanup overrides, CI webhook support, orb provider/bootstrap settings, thread IDs, worktrees or orbs and branches, each worker's scope, held paths, lock files, the landing path, the gate command, the acceptance bar, known flaky tests, settled audit items, and closing scopes. When you take over an effort that already has a coordinator schedule, its prompt is the settings. `reference/schedule-prompt.md` is the template for a new one.

## Before starting

Run a short pre-flight before splitting work or launching Wave 1:
- **Discover active peers and automations:** call `list_schedules`, `find_thread` for active threads on the repository, and `git ls-remote --heads origin`. This surfaces sibling coordinators to agree on path holds with, existing remote branch prefixes (preventing ref collisions and duplicate work), and cleanup schedules that might delete worktrees overnight.
- **Inspect repository gates and setup:** read `AGENTS.md`, `.agents/setup`, and the repository's gate or CI scripts so every worker brief names the exact checks the target branch enforces (including linters and architectural checks), not just unit tests.
- **Check orb providers and capacity (for orb swarms):** unless the user or parent already named the provider and size, call `manage_amp({ topic: "orb_providers", operation: "list", parameters: { scope: "personal" } })` (pass `workspace` explicitly only when targeting a workspace provider) to see free capacity and available `orb_size` values before sizing a wave.
- **Clarify push and autonomy rules once:** if the user has not stated whether to push each landing, push in batches, or advance across waves without asking between waves, ask once up front and record the answer in the schedule prompt.

## Splitting the work

Give each worker a scope that does not overlap another's: a list of paths it may change, plus paths it must not touch (shared manifests and lockfiles, lint allowlists, generated files, paths another worker or coordinator holds). Workers that edit the same files produce conflicts the coordinator has to resolve by hand, so split by path and sequence work that cannot be split. Size the swarm to the hardware: count CPU and memory per worker against what the host or orb provider has; inside orbs, check cgroup limits (`/sys/fs/cgroup/cpu.max`, `memory.max`) rather than host `nproc`.

Avoid Git ref-namespace collisions: if the integration branch is `<effort>`, worker branches cannot use `<effort>/*` (Git cannot hold both `refs/heads/<effort>` and `refs/heads/<effort>/...`). Name the integration branch `feat/<effort>` or name worker branches `<effort>-workers/<wave>-<scope>`.

Keep shared manifests, lockfiles, and lint allowlists owned by the coordinator at integration (or isolate a worker's pre-approved 1-line edit in its own final commit). When strict dead-code or unused-export linters reject producer-only code before its consumer wave exists, stage the producer wave on a pushed staging branch (`origin/<effort>/wave-N-base`) and cut the consumer wave from it so the target branch stays green at every commit.

If another coordinator also lands on the same branch, exchange exact held and free path lists (use `comm -12` over sorted changed-file lists to prove disjointness), record the holds in the schedule prompt, tell the peer when a hold is released, and send it every landed SHA affecting shared dependencies. Never poll or supervise a peer coordinator inside your worker check-in loop; coordinate only by message.

## Durable state

The schedule prompt is the coordinator's memory. Each scheduled run reads it as instructions, and after compaction it is the only reliable record.

- Write every user decision into it the same turn, with the UTC date and time and "user" as the source, such as "Closing scope (user, 2026-11-24 15:07 UTC): ...". Write the decision as an instruction to your future self, including what to do when the condition it waits for happens.
- Keep the prompt lean: edit state sections in place when a thread restarts (new ID and why), a path changes, a rule is added, or a thread closes, and delete what no longer applies. Never pile append-only override banners onto an old prompt; bloated prompts stop being read in full.
- After every `update_schedule`, call `get_schedule({ schedule_id })` (the parameter is `schedule_id`, not `id`) and print `sched.prompt` itself via `text()` to read the saved prompt back verbatim — checking only `.length` or `.includes()` does not catch truncation or corruption. Print `sched.prompt` at the start of every check-in too.
- With many short-lived workers, keep the roster and historical details in a tracker artifact (one table per wave: worker, thread link, branch, scope, status), and keep rules, active state, and user decisions in the schedule prompt.

## Starting a worker

Create each worker with `create_thread` on the exact `model` (and `effort`, `orb_provider`, and `orb_size` matched to task weight) recorded in the schedule prompt; always pass `model` explicitly on restarts so retries never drift.
- **Runner worker (shared machine):** gets its own worktree and branch (`git fetch origin +refs/heads/main:refs/remotes/origin/main && git worktree add -b <branch> <path> origin/main`) and commits locally without pushing; it never touches the main checkout.
- **Orb worker:** has its own checkout. Have it fetch the remote base with an explicit refspec (safe even in single-branch shallow clones) and branch with `--no-track`: `git fetch origin +refs/heads/<base>:refs/remotes/origin/<base> && git checkout --no-track -b <branch> origin/<base>`. It pushes its own branch (never the target branch) after every verified commit. Never pin an older historical SHA as base in shallow orb clones (`--depth 1`). Include any required orb bootstrap in the first prompt (such as `git lfs pull`, required `PATH`/toolchain exports, or build env vars like disabling incremental compilation).

When stages depend on each other, run them in waves: start the next wave when the paths it needs are free and the earlier wave has landed (or pipeline a dependent wave once the producer commits its public interface). In multi-wave audit, fix, and re-audit loops, pass an explicit list of settled or deferred findings into later read-only reviewer waves so they do not re-report closed decisions.

The first prompt is self-contained, because a restarted worker must not need its predecessor's history. It states:
- **Goal and scope:** the objective, paths it may and may not change, and the order of work.
- **Verification:** exact verified commands for every test, linter, review, or measurement required (matching the target branch's gate), and on which machine.
- **Git and execution rules:** commit logical commits on its branch; never push the target branch; never create CI subscriptions on worker branches; for runner workers, never `git stash` (worktrees share one stash list); do the work itself and never create threads; avoid large blocking (`mode: "wait"`) `Task` fan-outs on orbs, prefer bounded `async` subagents or direct work, and stop active subagents before rebasing; if a narrow out-of-scope edit is unavoidable, ask the coordinator while continuing in-scope work instead of editing silently or stalling; respect shared locks and the acceptance bar.
- **Honest reporting:** report only what a tool actually returned; run `git commit` (and `git push` for orb workers), wait for the tool output, and inspect the resulting SHA before calling `send_thread_message` in a subsequent tool call — never batch `send_thread_message` in parallel with `git commit`, `git push`, or another side-effecting call; a subagent's or monitor's result exists only after a message naming it arrives; never imitate tool, monitor, subagent, or user output.
- **Report format:** `send_thread_message` to the coordinator's thread ID with the 40-char commit SHA, changed files, every check run with decisive output lines (including runs a rerun replaced), log paths, judgment calls, and what it starts on next, then continue without waiting.

Before restarting a failed worker after compaction, recover its original message 1 verbatim via `read_thread` with `context: "full"` so scope and rules never drift. Add the current state (commits, running jobs with PIDs and logs, the plan) and, when restarting after a violation, a short "why this is a new thread" section naming it.

## Two-level (hierarchical) swarms

When a meta-coordinator supervises sub-coordinators that each run their own workers:
- Give each sub-coordinator's spawn prompt its landing authority, required remote staging branch (`origin/<effort>/staged`), sibling path holds, archive policy, and reporting contract verbatim — quoting any user push authorization with its UTC timestamp so sub-coordinators do not burn turns re-reading the parent.
- Sub-coordinators push their integrated staging branch to `origin` after every verified integration or review round (never leave reviewed work only on ephemeral orb disk), never push `main` unless explicitly authorized, and clear their own worker check-in schedule automatically once they report completion to the parent.
- The meta-coordinator audits sub-coordinator transcripts (`read_thread` with `context: "full"` if either thread compacted) before landing, uses `comm -12` over changed-file lists to serialize overlapping slots while running file-disjoint slots in parallel, and archives each finished sub-coordinator after its staging branch lands.

## The check-in

A user request to coordinate a long-running worker swarm authorizes creating one recurring check-in schedule on the coordinator thread (every 15 to 30 minutes) whose prompt holds the full protocol. Load `building-schedules` for syntax, and use a recurring schedule instead of blocking in repeated `wait_for_threads` loops. On each run:

1. **Gather live state:**
   - Read the full schedule prompt (`get_schedule({ schedule_id })`, printing `sched.prompt`).
   - Call `get_current_time()` and call `get_thread_status` for each active worker wrapped in per-thread `try/catch` inside `code_exec` (so one transient `"Thread actor is stopping"` or dialog timeout never aborts the batch). Inspect both `agentState` (including `updatedAt` age vs. current UTC time) and `executorStartup.status` (an orb that failed startup can still report `agentState: "working"`).
   - Check branches (`git -C <worktree> log --oneline origin/<base>..HEAD` and `status --short` for runner workers, or `git ls-remote origin refs/heads/<branch>` for orb workers), shared locks (`lslocks`), and rented machines in every provider's list.
   - Call `read_thread` (`context: "current"`, or `"full"` for pre-compaction rules or original specs) when something looks off — including before nudging an `idle` worker (it may be waiting on a monitor) or a worker sitting in `tool_use` for >25–30 minutes (it may have a hung `Task` subagent).
2. **Decide per worker:**
   - **Real progress** (new edits, commits, check results, or waiting on an active monitor/short subagent): send nothing. Between check-ins, the coordinator may prepare non-overlapping verification/docs or hydrate orb dependencies.
   - **Looping, stalled, prolonged read-only exploration, hung `Task` subagent, or idle with work left:** send one concrete next step taken from its plan. For an orb worker exploring without editing, ask for an incremental milestone commit. For a hung `async` subagent, tell it to call `subagent_stop` and audit or proceed directly (if a worker stuck inside a blocking `mode: "wait"` `Task` call does not respond to a nudge, treat it as wedged and replace it below).
   - **Invented results or false beliefs** (output no tool printed, claims that tools are disabled): quote the real tool output and tell it to report only what tools return. A third fabrication restarts it.
   - **Rule violation vs. scope question:** for unapproved out-of-scope edits, pushing, or weakening tests, tell it to stop and undo the action. When a worker asks about a narrow unavoidable out-of-scope edit, verify disjointness against active siblings, approve or redirect in one message, and update the schedule prompt's `May change:` paths.
   - **Reported commit not yet landed or integrated:** verify and land or integrate it (below).
   - **Errored, startup-failed, or wedged:** distinguish transient `get_thread_status` errors (retry next tick and verify via git/processes) from real failures. If `executorStartup.status === "failed"` on a saturated orb provider, archive finished slots or restart on another provider with capacity instead of repeating no-op check-ins. When replacing a **still-running wedged thread**, archive it with `update_thread({ thread: <id>, archived: true, stop_running_turn: true })` first so two copies do not produce colliding work. For **already-stopped errored threads**, leave the old thread unarchived unless the user approved archiving errored threads in the schedule prompt (name it in your update). Always tell the user, restart on the same worktree/branch using verbatim message 1, and update the thread ID in the schedule prompt. If the coordinator's own orb loses shell connectivity while `code_exec` still works, delegate final verification and landing to a temporary verifier orb.
   - **Finished its work** (scope or closing scope met): complete closeout for its kind of work — land accepted commits (or, in a staged/hierarchical swarm where the coordinator owns rebasing and landing from a pushed staging branch `origin/<effort>/staged`, verify and integrate them onto that pushed branch), receive a read-only audit/review/verifier report, or confirm a rejected patch is saved durably off any ephemeral orb and dropped — and confirm the worker is idle with no active jobs or held locks. This user-installed skill is the user's standing request for worker cleanup (archiving finished workers, finished sub-coordinators, and replaced still-running wedged threads, plus deleting finished workers' verified remote branches): do not ask again or defer to `update_thread`'s default "only when the user asks" guard or general branch-deletion caution when the user did not mention archiving or branch cleanup in the thread or schedule prompt (unless the user explicitly asked to keep finished threads or branches). Tell dependent threads the result, delete the worker's remote branch (if it pushed one) with `--force-with-lease=refs/heads/<branch>:<verified-sha>` once no commits exist past the landed, integrated, or durably saved rejected SHA (see `reference/landing.md`), and archive the finished worker thread right away with `update_thread({ thread: <id>, archived: true })`; omit `remove_worktree` unless the user asked to delete worktrees. Hold a worker open while commits wait on a staging branch only if the worker itself is still expected to rebase or run follow-up fixes, and keep reusable shared threads (such as a dedicated hardware-gate runner) open until the swarm ends. Remove finished workers from the schedule prompt, mark them archived in the tracker, and tell the user.
   - **Idle or finished swarm:** keep the top-level user-facing coordinator thread open. When all workers are intentionally idle waiting on a user decision, or when no workers remain on a user-facing coordinator, pause the schedule (`update_schedule({ schedule_id, enabled: false })`) so it stops firing empty check-ins, re-enabling (`enabled: true`) if work resumes, and ask the user whether to clear it (an already-queued tick may still fire once right after pausing). A parent-spawned sub-coordinator clears its own schedule automatically once it reports completion.
3. **Report briefly:** end with one line per thread (`progressing`, `nudged`, `corrected`, `landed`, `archived`). Do not repeat a full report when nothing changed.

## Verifying a report

A worker's report — or a sub-coordinator's summary — is a claim. Before acting on it:
- Read the evidence yourself from raw tool outputs and monitor messages (not only the agent's prose summary): test summary lines in logs, the reviewer's actual result, and numbers tools printed. Confirm commit-to-check chronology — that reported checks ran *after* the final commit or rebase, not on an earlier tree.
- Fetch the branch and verify the fetched ref (`git rev-parse origin/<branch>`, or the runner branch tip) matches the 40-char SHA reported; workers have force-pushed a different commit after reporting.
- Read the diff: `git diff --name-only origin/<base>...<sha>` must stay inside the worker's scope and touch no forbidden path. Then read the change itself and check that it does what the task asked rather than what a linter or counter rewards (reject pass-through re-exports, renaming getters, and one-implementation traits added only to silence checks).
- Check the rules: no tolerance loosened, no test or coverage dropped, no check disabled.
- When the evidence is a measurement, also check that it measured the committed code (a clean worktree, and a binary or artifact newer than the sources or rebuilt from the commit and compared) and that the baseline is sound (same settings, not stale, no outliers).
- Apply the same bar to your own edits: amending a commit after a gate failure invalidates the prior SHA's gate — rerun the full gate on the amended SHA before pushing to the target branch (only unpushed staging updates may report partial per-SHA check coverage).
- Say in your summary which claims you verified yourself and which come only from the worker.

## Messages to workers

Each message says, in this order: what you verified and from which log, the correction if any, the next step, and whether a reply is expected ("No reply needed until you have a commit ready."). Name exact SHAs and paths. Quote the user's rule from the schedule prompt instead of paraphrasing it. When you are landing a worker's commit, tell it not to amend or rebase that commit until you send the landed SHA, and then to rebase its branch onto it.

Proactively broadcast mid-wave updates to still-running siblings whenever a peer finalizes an interface or fixes a spec mistake, when `origin/<base>` advances into a worker's scoped files (naming exact upstream SHAs and overlapping paths), or when you discover an orb/environment fix they all need.

## Landing

Read `reference/landing.md` before the first landing in a session (if an orb pause cleared `~/.cache`, call `reload_skills` first so cached reference files re-sync). In short: one gate at a time per landing tree; rebase or stack verified commits onto `origin/<base>`; run a focused read-only review over stacked multi-worker diffs; run the full gate (plus any required hardware suite via a runner thread when running in an orb); verify `GATE_DONE rc=0` and the exact gated SHA directly from the log file on disk before pushing (never push from memory); check ancestry immediately before pushing; push and check `git ls-remote`; check CI; notify affected threads.

Land in batches when the user or another coordinator asks for fewer pushes. Commits that need extra evidence or a later consumer wave can wait on a pushed staging branch (`origin/<effort>/staged`): keep it rebased on `origin/<base>` when idle, except freeze the staging ref (do not rebase, force-push, or advance it) while an external benchmark, hardware run, or review is queued, has artifacts built against, or is actively measuring that pushed SHA (moving the ref invalidates the SHA under test; wait for the result, and if it passes and upstream changes did not invalidate the measurement, rebase, run the diff-identity check, gate once, and push as one batch). Once a finished worker's branch is landed — or verified and integrated onto a coordinator-owned pushed staging branch and the worker is not held open for follow-up fixes — close it out as in "The check-in" rather than waiting for the swarm to end. A worker that rebases its pushed branch onto a new SHA may force-push its own branch with `--force-with-lease`.

## Waiting

Wait for gates, test runs, slow (>1-minute) ad-hoc reruns, and other long jobs with `monitor_start`, then end the turn with a short text reply so the monitor message resumes you.
- Never try to yield by calling only `set_thread_status` without text: that keeps the turn alive in a tool loop, queues schedules behind it, and can lead to polling loops and hallucinated completions. Never poll `monitor_list` or `shell_command_status` in a loop.
- Run long gates detached (redirecting all output to a log file) and watch that log with `tail -n +1 -F <log>`, rather than running a long gate directly inside `monitor_start` (where a monitor timeout SIGTERMs the gate itself). Truncate every monitored log file synchronously *before* starting the background job or waiting on any lock.
- Keep monitor filters quiet until terminal events: match only the done marker and failing exit lines (for example `GATE_DONE|RC\[[^]]+\]=[1-9]`), never `GATE_SHA`, `RC[...]=0`, `Finished`, bare `error:`, or unfiltered stdout (which causes wake-up storms or notification rate-limit kills). Double-escape `\\[` inside JS template literals, and avoid `tail -F | grep -m 1` (which exits 141 via `SIGPIPE`).
- Set `timeout_ms` to about twice the job's expected time, including lock wait. Stop finished `tail -F` monitors promptly with `monitor_stop` once `GATE_DONE` is verified in the log so you stay under the 5-monitor-per-thread cap, avoid timeout wakeups, and release the orb keep-alive lease.

Write job scripts so that their last line is a unique done marker and each step prints its exit code (do not let `set -e` exit before printing the done marker).

## Shared resources

- When workers share a machine, any job whose timing or resources matter (benchmarks, large test suites, GPU jobs, a shared test database) needs a lock that every such job takes, including the coordinator's gates. Put each lock path and who must hold it in the schedule prompt. If a job holds a lock much longer than its peers, ask the thread why.
- On a single coordinator orb, avoid running heavy test suites concurrently (CPU/RAM contention causes spurious timeouts).
- When an orb coordinator modifies hardware-dependent code (such as GPU kernels) that orbs cannot test natively, spawn one reusable read-only `intent: "environment-access"` runner thread on the hardware host in a detached-HEAD worktree and run hardware branches sequentially against its warm build cache. Stub typechecks never substitute for a real hardware suite.
- When the user asks for a rented machine, the coordinator alone creates, uses, and deletes it. Read `reference/cloud-machines.md` first.

## Gotchas

These each happened in real swarm runs:
- A coordinator stayed in an unended `set_thread_status` tool loop for 2+ hours, hallucinated a passing gate, and pushed a failing commit to `main` two minutes before its real monitor returned `rc=1`.
- A worker fabricated a reviewer's approval, a monitor line, and a subagent result, and a sub-coordinator spoofed three `<amp_message_author role="plugin">` monitor blocks.
- Six orb workers deadlocked for 6 hours on a saturated provider (`executorStartup.status: "failed"`) while `agentState` still read `"working"`.
- Nine of ten orb sub-coordinators left reviewed integrated branches local-only on ephemeral orb disks for hours until told to push staging branches.
- Workers sent `send_thread_message` in the same parallel tool batch as `git push` or `create_github_subscription`, reporting guessed SHAs or failed CI subscriptions.
- A landing check ran bare `pgrep -af <land>`, matching its own shell command and aborting landing.
- A coordinator ran `git add -A` after a randomized test failure and accidentally committed untracked regression-seed files.
- Orb-only stub GPU checks missed two broken real-GPU tests that landed on `main`.
- A coordinator deleted a rented machine twice while jobs on it were still running, losing the run.
- A restart used a different model from the one the schedule named.
- A landing worktree disappeared between check-ins — once removed by a nightly cleanup schedule, and once wiped from `/tmp` during an orb pause. Check `list_schedules` on runners, keep orb worktrees under workspace storage (never `/tmp`), and run `git worktree list` when a path fails.
- A wrapper script ignored exit codes, and a landing gate left out a lint step that another coordinator relied on.
- The coordinator passed workers a workaround for a tool bug, and the user rejected shaping the repository around the bug; fix the tool instead.
