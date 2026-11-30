# Landing a worker's commit

The coordinator lands every worker commit; workers never push to the shared target branch. On a shared runner or local checkout, use a separate git worktree for landing so gates never disturb a worker's tree or the user's main checkout. On orbs, place any persistent landing worktree as a sibling under workspace storage (such as `/home/user/workspace/repo-land`, never `/tmp`, which orb pauses wipe, and never nested inside `<repo>/.amp/in/`); keep reusable gate scripts and logs under `.amp/in/`. A dedicated orb coordinator supervising other orbs can integrate directly on a staging branch in its own orb checkout without creating a second worktree. The target branch (written below as `main`), landing path, gate command, and acceptance bar live in the schedule prompt.

## Before the gate

1. Verify the report as in SKILL.md ("Verifying a report") and check it against the acceptance bar. A change that does not clear the bar is not landed even when nothing got worse; tell the worker to save the patch and drop it.
2. Check that the landing tree is free: no gate process running in it (check its pidfile, `flock -n <lock> true`, or `lslocks` — never bare `pgrep -af <land>`, which matches your own bash command, and never `pkill -f`, which can kill your own shell; stop a hung gate by exact PID), and `git -C <land> status` shows no rebase or merge in progress. Only one gate runs in a landing tree at a time; record the queue in the schedule prompt and start the next commit when the monitor reports the current gate done. Never run parallel `git` commands in the same worktree (`.git/index.lock` races).
3. Fetch, check overlap, and rebase or stack in the landing tree:

   ```bash
   # Always fetch the base branch with an explicit refspec (safe in single-branch shallow clones)
   git -C <land> fetch -q origin +refs/heads/main:refs/remotes/origin/main
   # Orb workers only: fetch the worker's pushed branch and verify the fetched ref matches
   git -C <land> fetch -q origin +refs/heads/<branch>:refs/remotes/origin/<branch>
   git -C <land> rev-parse origin/<branch>     # orb worker: must equal <reported-sha>
   # Runner workers only (commits stay local in the worktree, not pushed to origin):
   git -C <worktree> rev-parse <branch>        # runner worker: must equal <reported-sha>

   LAND_FILES=$(mktemp)
   git -C <land> diff --name-only origin/main...<reported-sha> > "$LAND_FILES"
   git -C <land> checkout -q --detach <reported-sha>
   git -C <land> rebase origin/main
   xargs -d '\n' -a "$LAND_FILES" git -C <land> diff <reported-sha> HEAD --
   rm -f "$LAND_FILES"
   ```

   If rebasing in a shallow orb clone fails on missing history, run `git -C <land> fetch --unshallow origin +refs/heads/main:refs/remotes/origin/main` first. Hydrate LFS fixtures (`git -C <land> lfs pull`) and required toolchain setup (such as `.agents/setup` / `PATH`, or running from the directory holding a toolchain file like `rust-toolchain.toml`) before running gates in a fresh orb or worktree.

   `$LAND_FILES` lists every file the worker changed since leaving `origin/main`. If it is empty, the commit is already in `origin/main`; stop and tell the worker it has landed. The `xargs ... git diff` command must print nothing, which proves the rebase did not alter the files the worker changed and checked. If it prints a diff, the worker's evidence no longer describes this tree; ask the worker to rebase and rerun affected checks (or re-verify and gate the rebased tree yourself if the worker already closed).

   If a rebase hits a conflict on an active worker, run `git -C <land> rebase --abort` and tell the worker to rebase onto `origin/main` and report the new SHA. When conflicts span finished workers or sibling landings and you resolve them yourself, create a local backup branch first (`git -C <land> branch backup/pre-rebase-<sha>`), never run `git add -A` (stage explicit files so untracked test artifacts never slip in), and run a read-only review plus the full gate on the resolved tree.

   To stack several workers' commits together, run `comm -12` over their sorted changed-file lists first to confirm zero overlap, cherry-pick each worker's range onto the previous one, and run the diff-identity check for each worker against its own reported SHA. When reorganizing or squashing commits, autosquash against the explicit merge-base SHA (not symbolic `origin/main`, because runner worktrees share remote refs that another thread's `git fetch` can move) and verify tree identity before and after with `SNAP=$(git -C <land> write-tree)` and `git -C <land> diff --stat "$SNAP" HEAD`. After stacking interacting workers, run a focused read-only review over the combined diff to catch cross-worker seams before gating.

## Running the gate

Run long gates detached with all output in a log named for this landing, and monitor the log with `monitor_start` as SKILL.md ("Waiting") describes. Truncate every monitored log synchronously *before* launching the background job (do not combine `: > <log> && { ... } &` on one line, because bash backgrounds the truncation too and races with `monitor_start`):

```bash
mkdir -p "$(dirname <log>)" && : > <log> || exit 1
{ flock <lock> bash <gate-script> <land>; echo "GATE_DONE rc=$?"; } </dev/null >> <log> 2>&1 &
echo $! > <pidfile>
```

When running parallel checks inside one gate, isolate build directories (such as per-step `CARGO_TARGET_DIR`) and set build stability env vars as needed (such as `CARGO_INCREMENTAL=0` across branch switches, or `TMPDIR=/dev/shm` if orb ext4 fsync stalls concurrent SQLite tests).

The gate must run every check `main` is held to, including lint steps that CI or another coordinator enforces. When the change touches a component with its own hardware suite and the coordinator runs in an orb without that hardware, use a dedicated hardware-gate runner thread as in SKILL.md ("Shared resources"). The schedule prompt says when a suite can be skipped.

When the monitor fires, read the summary lines directly from `<log>` on disk (test counts, `RC[...]` per step, `GATE_DONE rc=0`), check that the log's first line names the exact SHA you gated, confirm the gate process exited, and stop the monitor with `monitor_stop`. Do not trust a wrapper's exit code alone. If you edit or amend a commit after a gate failure, the prior SHA's gate is invalid: rerun the full gate on the amended SHA before pushing to the target branch.

## When a test fails

- A failure in a test not on the known-flaky list blocks the landing. Never dismiss it as an "untouched package or module" or clear a failed full gate with a single targeted rerun. Tell the worker the test, the log path, and the failing lines.
- For randomized or property-test failures, you can replay any generated seed or regression artifact (such as `proptest-regressions/`) in a throwaway detached worktree at `origin/main` to check whether it reproduces on unchanged base. Always remove untracked test-generated regression files before committing or switching branches.
- A test on the known-flaky list follows the user's written rule in the schedule prompt. If the schedule prompt has no rule for it, do not land: ask the user, and propose a rule such as "rerun it alone 25 times in the landing worktree after the other jobs finish, and land only if all 25 pass". Use the test runner's exact-name filter with retries off. Count a pass only if the runner exits zero and its output confirms that the test ran and passed.
- If the reruns do not meet the rule, take it to the user with numbers instead of landing. A useful comparison: alternate blocks of solo runs on `origin/main` and on the candidate, and report the pass rate of each. Ask whether to land and whether to start a fix; a fix never loosens tolerances, drops coverage, or adds tests that only pass by construction. Write the user's answer and its scope into the schedule prompt ("covered this commit only").
- A failure in a mechanical check that the coordinator may repair, such as re-keying a lint allowlist, follows the repair rule in the schedule prompt. Commit the repair as a separate commit and push both together.

## Pushing

Distinguish two kinds of pushes:
- **Staging branches (`origin/<effort>/staged`):** push after every verified integration or review round (essential on orbs so reviewed work is durable off ephemeral disk), unless the staging ref is frozen for an evaluation. Use `git -C <land> push origin HEAD:refs/heads/<effort>/staged` on first push, and `--force-with-lease` (passing `--force-with-lease=refs/heads/<effort>/staged:<expected-sha>` in single-branch clones where bare `--force-with-lease` rejects with `stale info`) when re-pushing after rebasing the staging branch. Freeze the staging ref (do not rebase, force-push, or advance it) while an external benchmark, hardware run, or review is queued, has artifacts built against, or is actively measuring its current SHA; wait for the result first.
- **The target branch (`main` or shared feature branch):** push only as the schedule prompt allows (each landing, batches, or ask first). If the schedule prompt does not say, ask the user once and record the answer. Never push ungated commits directly onto the target branch, and never amend a commit SHA already sent to workers.

Before pushing the target branch, run a **self-check**: inspect `<log>` on disk inside the push-prep check to verify `GATE_DONE rc=0`, exact gated SHA, and step summaries, and confirm no gate process is still running (check `monitor_list` only for monitor crashes or `delivery_error` — a healthy `tail -F` monitor reports `status: "running"` until stopped via `monitor_stop`). Never push from memory.

Immediately before every target-branch push, in the same command (replace `main` with the effort's target branch; for a new remote feature branch, push `HEAD:refs/heads/<branch>`, and for a local-only feature branch, check ancestry against that local branch rather than `origin/main`):

```bash
git -C <land> fetch -q origin +refs/heads/main:refs/remotes/origin/main && git -C <land> merge-base --is-ancestor origin/main HEAD && git -C <land> push origin HEAD:main && git -C <land> ls-remote origin refs/heads/main
```

If the ancestor check fails, `origin/main` moved after the rebase (git would also refuse the push; the check makes the next step explicit). Rebase again, then compare: `git -C <land> diff <gated-sha> HEAD --stat`.
- If the only differences are new upstream files that the gated change does not build against, import, or test (for example a UI file in a backend change), push without gating again, and say so in your summary.
- Otherwise gate again.

Never force-push `main`.

## After the push

1. Check CI: if the schedule prompt does not already mark CI webhooks unavailable for this repo and the pushed branch runs CI, call `create_github_subscription` (`filter_kind: 'ci'`) inside a `try/catch`. If the repo does not send Amp `workflow_run` webhooks, record `"CI webhooks: unavailable; check via gh run list --commit <sha>"` in the schedule prompt instead of retrying on every push. If CI fails because of the landed change, fix it or revert it before landing anything else.
2. Ensure the gate's monitor is stopped (`monitor_stop`) if still running.
3. If the worker still has work in its scope, tell it the landed SHA and that it should rebase its branch onto it. If this landing — or integrating onto a coordinator-owned pushed staging branch — finished the worker's scope, do not message it to rebase: if the worker is idle with no active jobs or held locks, delete its remote branch (if it pushed one) and archive it right away per SKILL.md ("The check-in", under the skill's standing user cleanup request). Delete the remote branch atomically against the verified SHA you landed or integrated with `git -C <land> push --force-with-lease=refs/heads/<branch>:<verified-sha> origin :refs/heads/<branch>` (works in single-branch clones with no extra fetch). Only if that push rejects with `stale info` or `<verified-sha>` is unknown after compaction: fetch both refs with explicit refspecs (`git -C <land> fetch -q origin +refs/heads/<target-or-staged>:refs/remotes/origin/<target-or-staged> +refs/heads/<branch>:refs/remotes/origin/<branch>`), read `<current-sha>` (`git -C <land> rev-parse origin/<branch>`), confirm both `git -C <land> cherry origin/<target-or-staged> origin/<branch>` prints no `+` lines and `git -C <land> rev-list --merges origin/<target-or-staged>..origin/<branch>` is empty (do not rely on `git log origin/main..origin/<branch>`, which stays non-empty after a rebase because the rebased commit has a new SHA), and then delete with `--force-with-lease=refs/heads/<branch>:<current-sha>`. If the worker is still finishing its turn, leave it unmessaged and close it out once idle on the next check-in. Tell every other thread that lands on the same branch or depends on the changed code (other workers, other coordinators) the new SHA and whether they must rebase.
4. Update the schedule prompt or tracker: remove the commit from the queue, remove or mark archived any finished worker, and record anything the user decided during the landing. Before closing out a multi-phase feature effort, run real end-to-end examples (and inspect rendered UI via `view_media` for UI work) to confirm the delivered workflow works outside unit tests.
