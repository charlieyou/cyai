---
name: hill-climbing
description: "Improves one measurable score over hours with relays: short-lived agent threads that each start from the best verified solution with no other context, are stopped once a referee finds them tuning a single design, and hand only that solution to the next thread. Runs one relay or a swarm of relays, and a script scores every candidate in a clean checkout. Use when asked to hill climb, run a relay or an autoresearch loop, or keep optimizing a benchmark, cycle count, latency, size, or accuracy number against a budget (/hill-climbing, 'climb this'). Not for a single performance fix, work with no command that prints a score, building a feature (swarming-features), workers that land separate parts of one task (coordinating-worker-threads), or a one-off fan-out that returns one report (swarm)."
argument-hint: "<what to optimize, the command that scores it, the budget>"
---

# Hill climbing

You are the coordinator of a climb. A climb improves one score with relays. A relay is a chain of legs, and a leg is one agent thread that starts from the best verified solution, works until you stop it, and is then archived. The next leg is a new thread. It inherits the submission files of the best solution and nothing else.

An agent finds nearly all of its structural ideas early in a run and then tunes parameters around one design, and telling it to step back does not change that. A new agent that receives only the clean solution finds new structure, and one that also receives the old agent's tuning scripts does not. So a climb never asks a leg to behave differently: it stops the leg and starts another. `scripts/climb.py` carries out the rules that must not depend on anyone's judgment: scoring, promoting a new best, the text of each leg's first prompt, and the stop conditions.

## Rules that decide the result

- **A leg receives only the prompt that `leg-start` prints, unchanged.** Add no hints, no description of earlier attempts, and no theory about the bottleneck. A stretch target in that prompt is a number with no advice, on purpose.
- **Nothing passes from one leg to the next except the best branch.** Write no handoff notes, and do not read a leg's transcript to tell the next leg what was tried. That branch is the base commit plus one commit that changes only the submission files, so scratch scripts and sweep tooling are left behind.
- **Send a running leg nothing, with one exception:** the fixed text that `idle` prints. Never send advice, another leg's result, or a next step. A leg that is stuck is reset, not helped.
- **A new leg is always a new thread.** Do not climb in your own thread, and do not continue an old leg after ending it. Your context does not reset, which is the one property a leg needs. This holds for a single relay too: its legs run one at a time, each in its own thread.
- **You do not decide that a leg has plateaued.** The referee question does, through `verdict`. Small recent gains and a long running time are not reasons to reset.
- **Only a score from `climb.py` counts.** A score that a leg reports is a claim. The script scores every commit that a leg delivers, in a new checkout of the base commit that takes only the submission files from the leg's branch, so a leg's change to the evaluator or to any other file is discarded.
- **The evaluator, the submission files, and the base commit are fixed at `init`.** When one of them is wrong, close the climb and start another.
- **Do not load `coordinating-worker-threads` for a climb.** Its check-in sends a stalled worker a concrete next step, and a climb must not.

## When a climb fits

A climb needs one command that prints the score in minutes or less, a score that moves with partial progress, and a submission that fits in a few files. It suits problems with local optima, such as kernel or scheduler optimization, a size or latency benchmark, or a solver's objective.

Say so and do not start a climb when a valid solution takes hours to produce or the setup is expensive, because every leg starts from a clean checkout and discards its workspace. A single known fix is not a climb either: make the change directly.

## Commands

`<skill-dir>` is the directory of this SKILL.md. Run the script from the repository being optimized, and give `--state` on every call:

```bash
python3 <skill-dir>/scripts/climb.py --state <state-dir> <command>
```

The examples below shorten this to `climb`. In an orb the state directory is `.amp/in/orb-backup/climb-<slug>/`, which survives a replaced orb. Elsewhere use any directory that git does not track. `climb init --help` lists every option.

## 1. Set up

1. **Find or write the evaluator.** It is one command, run from the repository root, that exits 0 only for a valid solution and prints the score on standard output as `SCORE=<number>`, as a JSON object on one line with a `score` field, or as a bare number on its last line. It must exit non-zero for an incorrect solution, because legs optimize whatever it rewards. When the repository has no such command, write one, commit it on the base branch, and tell the user what it measures.
2. **Choose the submission.** These are the fewest files a leg needs to change, and each one is a `--keep` path. Each must be a single file: `init` refuses a directory, because a leg's scratch files inside it would pass to the next leg.
3. **Choose the limits.** Use the user's budget as `--budget-usd`. `init` then also sets a limit on the number of legs and prints it. When the user gave no budget, pass `--max-legs` as five times the number of relays. Pass `--target` when they named a score to reach. Pass `--bound` whenever the score has a limit, such as 1 or 100 for a rate, or a proven minimum: stretch targets are computed from it, and without it a target can ask for a score that cannot exist.
4. **Choose the number of relays.** Cost is U-shaped in the number of relays: more relays cost more on an easy target and less on a hard one, because a wider swarm draws more early designs and polishes the best of them. Use `--workers 1` by default. Use 4 when the user asks for a swarm, when the budget is above about $350, or when a climb with one relay ended as stalled. Use more than 4 only when the user asks. The $350 figure comes from one benchmark and a small sample, so say that when you report the choice.
5. **Let the script rotate workers.** Each relay cycles through Claude Opus 5.6, GPT-6.3 Astra and Gemini 4 Neon. The first three relays start on different models, then each advances independently. Workers build and measure the project, so the default is the panel's `deep` level: Opus `xhigh`, Astra `max`, Neon `xhigh`. Pass `--level standard` when requested: Opus `high`, Astra `xhigh`, Neon `high`. If the user specifies a model or effort, omit `--level`: `--model` pins all legs to one model, and `--effort` overrides the effort. Neon caps `max` at `xhigh`. Never use `persistent` for Astra.
6. **Run `init`:**

   ```bash
   climb init --slug <slug> --keep <file> --eval '<command>' --min --unit <unit> \
     --workers 1 --budget-usd <dollars> '<the task in one sentence>'
   ```

   Use `--max` when higher is better, `--setup '<command>'` when a new checkout needs dependencies installed before the evaluator runs, `--hint-first-leg` when the base is already optimized, and `--local` when legs run as worktrees of this checkout and push nothing. `init` scores the base commit several times and publishes it as `climb/<slug>/best-0000`. Act on its warnings before starting legs: a score that varies between runs needs `--samples`, and an evaluation slower than five minutes is a reason to tell the user what the climb will cost in waiting.

A request to run a climb authorizes pushing `climb/<slug>/...` branches, archiving leg threads, and one check-in schedule on your thread. It does not authorize pushing or merging to any other branch.

## 2. Start legs

For each slot that `climb status` lists after `start legs in slots`:

1. Run `climb leg-start --slot <n>`. It prints the leg number, a title, the executor, the model, the effort, and the first prompt.
2. Call `create_thread` with that prompt unchanged, this leg's printed `title` and `model`, the printed `effort` unless it is `default`, and `intent: "parallel-work"`. For `executor: orb`, pass `executor: "orb"`. For `executor: runner`, pass `executor: "runner"`, the `runner_id` of the runner whose checkout holds the climb, and the printed worktree name as `worktree`.
3. In your next tool call, run `climb leg-thread --leg <n> --thread <thread ID>`.

If Amp rejects a model key before creating a thread, run `climb leg-end --leg <n> --reason unavailable` and follow `climb status`. This skips the model in all relays for the rest of the climb. Never substitute a model by hand: the script records the assignment before the thread starts.

## 3. Check in

Once the first legs are running, load `building-schedules` and set one recurring schedule on your thread, every 15 minutes. Its prompt names this skill, the repository, and the full `climb.py --state` command, says to run the check-in below, and says that the schedule ends once `climb close` has run. Set it once: later check-ins start legs and leave the schedule alone. Your context is compacted during a long climb, and the state directory holds everything you need afterwards, so read `climb status` first after a compaction.

On each run:

1. Run `climb check`. It scores the commits that running legs delivered, promotes each new best, reads each leg's cost, and prints one line per running leg that ends with an action.
2. For each leg, call `get_thread_status` on its thread, then go through these steps in order. Stop at the first step that ends the leg.
   1. Its line says `no thread recorded`: do what the line says, then go on to the next leg. `find_thread` with the query `parent:<your thread ID>` lists the threads you created, with their titles.
   2. The thread failed to start because Amp confirms the project cannot use the model, with no `retryAt`: end the leg with `--reason unavailable` even if it has reached its time cap. A rejected launch does not count as an attempt.
   3. Its line says `end it with --reason <reason>`: end the leg with that reason. Otherwise, if the thread is in `error` with no `retryAt` or `executorStartup.status` is `failed`, end the leg with `--reason error`. An orb that failed to start can still report that it is working. A thread with a `retryAt` retries by itself, so leave it.
   4. Its line says `ask the referee`: run `climb referee --leg <n>`, pass the question it prints to `read_thread` on the leg's thread with `context: "current"`, then pass the `VERDICT:` line of the answer to `climb verdict --leg <n> --line '<line>'`. When `verdict` prints `end it with --reason plateau`, end the leg. When it prints `leave it running`, or the answer has no `VERDICT:` line, go on to step 5.
   5. The thread is idle, or `awaitingUserInput` shows that it is waiting on a question: run `climb idle --leg <n>`. It prints either the fixed text to send with `send_thread_message`, or `end it with --reason idle`.
   6. Otherwise the leg is working. Leave it.
3. To end a leg, first archive its thread with `update_thread({ thread, archived: true, stop_running_turn: true })`, then run `climb leg-end --leg <n> --reason <plateau|cap|idle|error|unavailable|stop>`. Keep this order: `leg-end` scores the leg's commits a last time and deletes its branch, so a thread that is still running would lose work. With `--local` it also removes the leg's worktree and every file in it, so that the next leg cannot read them.
4. Run `climb status`, and start a leg in each slot it lists after `start legs in slots`, by the three steps of "Start legs".
5. When the output has a `stop:` line, close out.

A running leg is not told about a new best. Legs that start later begin from it.

The budget counts the legs: for each, the Amp cost plus the list-price estimate of inference that a provider bills directly, as `amp threads usage` reports them. It does not count your own thread or the referee questions. Threads on a subscription connection report no cost. `check` warns when that happens, and the climb is then limited by the leg limit and by the time cap on each leg, so tell the user that the dollar budget is not being enforced. When `check` cannot read a cost that you know from elsewhere, record it with `climb spend --leg <n> --usd <dollars>`.

## 4. Close out

1. End every leg that is still running, with `--reason stop`.
2. Run `climb close`. It deletes the superseded best branches and prints the result.
3. Clear the check-in schedule with `clear_schedule`.
4. Report to the user: the score against the baseline, the result branch (the base commit plus one commit that changes only the submission files), the model and effort of the winning leg if any, the legs run and how many found a new best, the cost of the legs, and why the climb stopped. Say which of these `climb.py` measured and which you did not verify, such as behavior that the evaluator does not check. Leave merging the branch to the user.
