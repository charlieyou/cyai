---
name: research-relay
description: "Runs open-ended empirical research across waves of short-lived, independent Amp threads rotated across models: each leg investigates fresh with stripped handoff state, delivers a self-contained reproduction bundle, and is archived before the coordinator verifies the repro independently and updates shared artifacts. Use for open-ended interpretability, failure-mode hunting, system archaeology, or exploratory empirical research over hours (/research-relay, 'research relay', 'run a research loop'). Not for optimizing one measurable score (hill-climbing), answering one bounded question or reviewing an existing plan (panel), landing code changes (swarming-features, coordinating-worker-threads), a one-off fan-out that returns one report (swarm), or a single-topic primary-source research note (research)."
argument-hint: "<research goal, target repo or artifacts, any wave or time limit>"
---

# Research relay

You are the coordinator of a research relay. A relay runs waves of short-lived, independent legs (fresh Amp threads rotated across flagship models) to investigate an open-ended question against real code, data, weights, or systems. Each leg delivers a self-contained reproduction bundle and is archived when it finishes. You verify every bundle independently on the unmodified target before admitting findings into shared artifacts and stripped state for the next wave.

Long single-thread investigations lock into their first framing, accumulate ad-hoc probe scripts, and drift into polishing existing results instead of uncovering new mechanisms. Starting fresh threads that inherit only stripped facts or one reproducible anomaly restores exploration across waves without needing a scalar score.

## Rules that decide the result

- **Keep handoff state stripped of beliefs, links to prose, and scratch tooling.** Future legs see only verified one-line facts (`covered.md`, with no artifact URLs) or one minimal reproducible discrepancy (`anomalies.md` plus its `repro.tar.gz`). Never pass hypotheses, theories about causes, dead-end logs, "what to try next" lists, artifact links, or earlier legs' exploratory scripts. Carrying prior framing or probe scripts anchors fresh threads onto old idea basins.
- **Do not explore in your own thread, and never reuse an old leg.** Your context holds every earlier theory and rejected lead. Legs do the exploration; you own setup, independent verification, stripped-state curation, and artifacts. Archive every leg once you download its bundle, and start a new thread for each slot of the next wave.
- **Verify every finding from scratch before admitting it.** A leg's report is a claim, not evidence. Re-run its reproduction command in a fresh detached `git worktree` at the pinned commit and audit its controls before adding anything to `covered.md`, `anomalies.md`, or user-facing artifacts.
- **Keep sibling legs isolated.** Legs in the same wave never communicate with each other or see each other's work in flight. Send a running leg nothing except a single nudge when it blocks on input, finishes without a bundle, or hits its time cap.
- **Download before archiving.** `download_thread_file` resumes a paused orb automatically, but an archived thread is not resumed. Always download a leg's `bundle.tar.gz` before calling `update_thread` with `archived: true`.

## When a relay fits

Use a research relay when there is no single scalar metric to optimize, real insight requires running experiments or constructing counterexamples against an artifact, and multiple independent lenses justify hours of compute: mechanistic interpretability, failure-mode discovery, behavioral or performance archaeology, and exploratory empirical analysis.

## Durable state

Keep all coordinator state inside the workspace root in one directory, written `$RELAY` below, so legs can fetch handoff files with `download_thread_file`: `.amp/in/orb-backup/research-<slug>/` in an orb (survives orb replacement), or `.amp/in/research-<slug>/` added to `.git/info/exclude` on a CLI or runner. Your context compacts during a multi-wave run, so treat `$RELAY` as the single source of truth.

- `$RELAY/plan.md`: the user's goal in their own words, `coordinator_thread_id`, `relay_start_utc`, pinned target commit SHA (pushed to `origin` when legs run on orbs), asset paths and checksums, hardware and setup notes, approved settings (slots, waves, time limits, model roster, effort, executor), and any user rules.
- `$RELAY/state.md`: `schedule_id`, `current_wave`, `wave_relaunches`, overview artifact ID and URL, a **Leg table** (`leg_id | wave | slot | type | target_id | model | effort | thread_id | started_utc | wrap_up_sent_utc | status | nudges | outcome`) with `status` strictly one of `running`, `wrapping-up`, `collected`, `verified`, `error`, `unavailable`, or `empty`, and a coordinator-only **Findings registry** (`finding_id | producing_leg | lab | repro_path | artifact_id | artifact_url | stressed_by`).
- `$RELAY/covered.md`: stripped exclusion list passed to Breadth legs. Each line uses a stable ID (`F1`, `F2`, ...) and states only the established phenomenon, exact scope/inputs, and verified numbers, with **no artifact URLs, theories, candidate fixes, or follow-up ideas**. When a later leg narrows or refutes a finding, revise that line in place (`F1 [refuted]: ...` or narrowed scope). Example: `F1: Cache key collision in normalize_key() drops locale headers; identical responses served for en-US and fr-FR across 200 paired requests.`
- `$RELAY/anomalies.md`: stripped queue of reproducible discrepancies that lack a verified causal explanation. Each entry has an ID (`A1`, `A2`, ...), status (`open`, `assigned`, `explained`, `refuted`), exact observed vs. expected numbers, verified control measurements that define the discrepancy, and its archive path relative to `$RELAY` (`repros/<id>.tar.gz`), with **no guesses about causes or failed earlier attempts**. Example: `A1 [open]: Under 4 concurrent writers, batch_flush() drops 1.8% of records even when fsync succeeds and lock contention is zero; single-writer runs drop 0%. Repro: repros/A1.tar.gz.`
- `$RELAY/repros/<id>.tar.gz`: minimal, coordinator-verified reproduction archives (for `F*` findings and `A*` anomalies), ready for Depth or Falsify/Transfer legs to fetch.
- `$RELAY/legs/leg-NNN/`: quarantined downloads (`bundle.tar.gz`, unpacked files, and `verify.md`). Never expose this directory to future legs.

The tools `download_thread_file`, `list_models`, `list_runners`, `update_thread`, `set_schedule`, and `clear_schedule` live in the `amp` module and are called through `code_exec`.

## 1. Ground and confirm

1. **Inspect the target once.** Record the repository commit SHA, key paths and checksums (checkpoints, datasets, binaries), compute limits (CPU cores, RAM, GPU), and any build or environment setup command. Verify that the target runs cleanly from this checkout before spending leg compute. For orb legs, confirm the pinned commit SHA exists on `origin`.
2. **Prepare clean target inputs if needed.** Orb legs start from the project's default branch and cannot see uncommitted files or your `.amp/` directory. If legs need small local files absent from `origin`, pack only those clean inputs into `$RELAY/target-inputs.tar.gz` and record its workspace-relative path in `plan.md`. If each orb leg must run a slow compile or setup step, time it once so you can report the setup cost to the user.
3. **Choose recommended settings:**
   - **Slots per wave:** recommend **3** (one per model lab). Lower to **2** for narrower targets or lower cost, or **1** when legs share one local runner or GPU and would distort timings or exhaust memory.
   - **Waves and time caps:** recommend **3 waves** (or **6 hours** total) with a **90-minute** per-leg cap. Raise the per-leg cap to **120 minutes** when compilation or CPU/GPU runs are slow; lower to **2 waves / 3 hours** for a lighter exploration.
   - **Models and effort:** recommend rotating all three labs (`anthropic/claude-opus-5-6`, `openai/gpt-6.3-astra`, and `google-vertex/gemini-4-neon`) at `deep` effort (Opus `xhigh`, Astra `max`, Neon `xhigh`). Offer `standard` (Opus `high`, Astra `xhigh`, Neon `high`) when legs mainly read code and run fast scripts, or a single user-pinned model. Neon caps at `xhigh`; never use `persistent` for Astra.
   - **Executor:** default to `orb` (with any `orb_size` the user requested). Use `runner` only when the coordinator thread itself runs on that runner's main Git checkout and the runner supports `create-worktree` and `any-directory` (so every leg gets an isolated sibling worktree separate from `$RELAY` and prior legs' scratch files). If a local-hardware target is requested and those runner conditions are not met, stop before asking for approval and tell the user to start the coordinator thread on a qualifying runner's main Git checkout instead.
4. **Confirm with the user once, then end your turn and wait for approval.** Do this for every relay, also when the request already named some settings: show the user's choices alongside your recommendations for the rest in one message covering the four settings and why they fit; the pinned target, compute limits, and any per-leg setup overhead; the evidence bar (reproducible scripts plus controls, read-only on git); and that the relay will create child threads, set a recurring check-in schedule on this thread, archive each leg after collection, and publish verified findings as Amp artifacts. Initialize `$RELAY/plan.md` (with `coordinator_thread_id` and `relay_start_utc`) and `$RELAY/state.md` and launch Wave 1 only after the user approves.

## 2. Launch a wave

Before launching a runner wave, call `list_runners` immediately before `create_thread` (runners are ephemeral) and pass the fresh `runner_id` plus a per-leg `worktree: "research-<slug>-leg-NNN"` so sibling legs and consecutive waves stay isolated from `$RELAY` and each other's scratch files. Never run multiple legs or consecutive waves in a shared checkout without worktree isolation.

Create all leg threads for the current wave in one turn with `create_thread`: `intent: "parallel-work"`, `title: "research <slug> w<wave>-s<slot> <type>"`, the slot's `model` and `effort`, and the chosen `executor`. If `create_thread` rejects a model key, call `list_models` to substitute a comparable model from the same lab; if none exists, remove that lab from `plan.md`'s roster and reseat the slot onto an unseated lab remaining in `plan.md`'s roster (still honoring the different-lab rule for Falsify/Transfer when multiple labs remain), dropping the slot only if every remaining lab is already seated in this wave. If no legs were created (because `plan.md`'s roster is now empty), do not set a schedule; go directly to Close out.

Record all created legs immediately in `$RELAY/state.md` with `status: running` and `nudges: 0`, and mark each Depth leg's `A<n>` as `assigned` in `$RELAY/anomalies.md` only after its `create_thread` call succeeds.

### Shared header (include at the top of every leg brief, Wave 1 and Wave 2+)

> Research goal: {user's goal in their own words}
>
> Target: repository at commit `{sha}` ({key file/asset paths and checksums}). First verify `git rev-parse HEAD` equals `{sha}`; if the default branch moved, run `git fetch origin {sha}` (or `git fetch --unshallow origin` if shallow) and `git checkout --detach {sha}` in this disposable checkout. Compute: {CPU/RAM/GPU notes}. {Optional setup command.}
>
> {When the leg must fetch any coordinator file, such as `target-inputs.tar.gz`, `covered.md`, or `repros/<id>.tar.gz`, include:}
> Fetch `{label}` via `code_exec`:
> `import { download_thread_file } from "amp"; await download_thread_file({ thread: "{coordinator_thread_id}", path: "{workspace-relative path}", destination: ".amp/in/orb-backup/{filename}", overwrite: true });`
> {When `target-inputs.tar.gz` is provided, add:} Extract `.amp/in/orb-backup/target-inputs.tar.gz` into your checkout root, and extract the same archive into your `/tmp/repro-test-$$` worktree when testing your reproduction command.

### Wave 1: Cold start

Give every slot the shared header, the evidence bar below, and this identical unhinted mission:

> Mission: explore this target empirically and uncover 1–2 non-obvious, high-signal mechanisms, failure modes, or structural properties. Choose your own angle.

### Wave 2+: Typed slots

Rotate each slot to the next available model in the roster. When the roster has multiple labs, never seat the same lab twice in a row on the same slot, and assign each Falsify/Transfer leg to a **different lab** than the producing leg recorded in `$RELAY/state.md`'s Findings registry. When the user pinned a single model, launch a fresh thread on that model.

Pick slot types from the verified state:

- **3+ slots:** default to **1 Breadth, 1 Depth, 1 Falsify/Transfer**. Shift to 2 Depth + 1 Breadth when two or more `open` anomalies are queued, or 2 Breadth + 1 Falsify/Transfer when no `open` anomalies exist (filling any unused Depth or Falsify/Transfer slot with Breadth if no `open` anomalies or unstressed findings exist).
- **2 slots:** 1 Breadth plus 1 Depth (if an `open` anomaly exists) or 1 Falsify/Transfer (if an unstressed finding exists), otherwise 2 Breadth.
- **1 slot:** Depth if an `open` anomaly exists, else Falsify/Transfer if an unstressed finding exists, else Breadth.

Append the slot's mission (and `download_thread_file` snippet where needed) to the shared header and evidence bar:

- **Breadth (`target_id: none`):** paste `$RELAY/covered.md` inline (or fetch via `download_thread_file` if over ~40 lines). Mission: *"The findings below are already verified (or marked refuted). Do not duplicate or incrementally refine them. Explore an untouched subsystem, input regime, or mechanism and uncover a new verified phenomenon outside this list."*
- **Depth (`target_id: A<n>`):** pick one `open` anomaly from `$RELAY/anomalies.md` (marking it `assigned` once `create_thread` succeeds) and give the leg **only** that anomaly's stripped entry plus the `download_thread_file` snippet for `$RELAY/repros/A<n>.tar.gz` to `.amp/in/orb-backup/anomaly.tar.gz`. Omit `covered.md` and every prior hypothesis. Mission: *"Reproduce the discrepancy in `.amp/in/orb-backup/anomaly.tar.gz`, then use controlled interventions to isolate the causal mechanism behind it."*
- **Falsify / Transfer (`target_id: F<n>`):** pick one high-impact finding in `$RELAY/state.md`'s Findings registry whose `stressed_by` is empty. Give the leg **only** that finding's line from `$RELAY/covered.md` plus the `download_thread_file` snippet for its repro archive `$RELAY/repros/F<n>.tar.gz` to `.amp/in/orb-backup/finding.tar.gz`. Mission: *"Reproduce the claimed result from `.amp/in/orb-backup/finding.tar.gz`, then try to break it: test missing controls, hidden assumptions, synthetic-input artifacts, or whether the effect still holds on realistic inputs and downstream behavior. A clean refutation or boundary condition is as valuable as a confirmation."*

### Evidence bar and deliverable contract (include in every leg brief)

> Rules and evidence bar:
> - Keep repository git state read-only: do not commit, push, open PRs, start other threads, or message anyone. Put scratch scripts and working files under `.amp/in/orb-backup/work/` (command logs and compiled build output may go in `/tmp`).
> - Separate exact ground truth, observed system/model outputs, and causal interventions. Never report a correlation as a cause.
> - Every claimed finding needs at least one control, ablation, or counterexample (such as a null control, matched pair, or unmodified public-API repro), plus explicit scope and caveats stating what the experiment does not prove. Clean negative results and refutations count.
> - Focus on 1–2 deep, airtight findings rather than a shallow list. You have at most {leg_minutes} minutes; stop early once your findings are verified and packed.
>
> Deliverable: pack your output into one archive at `.amp/in/orb-backup/leg/bundle.tar.gz` containing:
> 1. `report.md` (at most 1,500 words) with exactly these sections:
>    - **Findings**: for each finding, a one-sentence falsifiable claim, exact numbers/tables, controls run, and explicit scope/caveats.
>    - **Open anomalies**: any concrete reproducible discrepancies you observed but did not explain, stated as measured observations only (zero guesses about causes), each naming its minimal repro script in `repro/`.
>    - **Reproduction**: exact commands to run from a clean repository root at `{sha}` with `repro/` copied into `./repro/`, expected runtime, and the headline numbers the run must match.
> 2. `repro/`: minimal, self-contained scripts, patches, or small CSV/JSON outputs required to verify every number in `report.md` on the unmodified target in under 5 minutes. Exclude checkpoints, compiled build artifacts, virtualenvs, and abandoned scratch scripts.
>
> Test your reproduction command in a clean detached worktree at `{sha}` (for example `git worktree add --detach /tmp/repro-test-$$ {sha}`, then remove it with `git worktree remove --force /tmp/repro-test-$$`) before packing `bundle.tar.gz`. Once `.amp/in/orb-backup/leg/bundle.tar.gz` is written, end with one sentence that says so.

## 3. Schedule and check in

Once Wave 1 threads are running, load `building-schedules` and set one recurring schedule on your thread (every 20 minutes by default; 15 minutes for fast targets, 30 minutes for slow compute). Record `schedule_id` in `$RELAY/state.md`. Set it once and leave it alone across waves until close-out. A recurring check-in is required here despite the single-thread guidance in `building-schedules`, because legs do not message back and the coordinator must enforce per-leg time caps and catch failed startups or stalls across multi-hour waves.

Write the schedule prompt so it stays self-contained after compaction: instruct every firing to load the `research-relay` skill first, read `$RELAY/plan.md` and `$RELAY/state.md`, execute the skill's Step 3 check-in procedure (and Steps 4–6 when triggered), and clear `schedule_id` once close-out finishes.

On each check-in:

1. Read `$RELAY/plan.md` and `$RELAY/state.md`.
2. For every leg in the current wave whose `status` is `running` or `wrapping-up`, call `get_thread_status` and handle the **first** matching case in this exact order:
   1. **Startup failure or fatal error** (`executorStartup.status == "failed"`, or `agentState.state == "error"` with no `retryAt`): archive with `update_thread({ thread, archived: true, stop_running_turn: true })`, clean up any runner worktree, and leave threads with `retryAt` alone. If the error confirms a model is unavailable on this project, set `status: unavailable` and remove that model from `plan.md`'s roster (or substitute via `list_models` from the same lab); otherwise set `status: error`. If every leg in the current wave ended `unavailable`, `wave_relaunches == 0`, and at least one model remains in `plan.md`'s roster, release any `assigned` anomalies from those legs back to `open`, increment `wave_relaunches` in `state.md`, and relaunch the wave once.
   2. **Settled (`idle`, with no `awaitingUserInput`)** (always checked before the time cap so a leg that finished just past the cap is collected cleanly; wait for `get_thread_status` to confirm `idle` before downloading):
      - Download `.amp/in/orb-backup/leg/bundle.tar.gz` to `destination: "$RELAY/legs/leg-NNN/bundle.tar.gz"` with `overwrite: true` **before archiving**.
      - If the file is missing and `nudges == 0`: send one message asking the leg to pack `.amp/in/orb-backup/leg/bundle.tar.gz` and end, and set `nudges: 1`. If `nudges >= 1`, archive the thread, clean up any runner worktree, and set `status: empty`.
      - Once downloaded, archive with `update_thread({ thread, archived: true })`, clean up any runner worktree (via `git worktree remove --force <path>` and `git branch -D <worktree_name>`, since `update_thread`'s `remove_worktree` keeps directories with untracked files), and set `status: collected`.
   3. **Past the per-leg cap** (not settled: still working, retrying, or waiting on input):
      - If `status == "running"`: send one wrap-up message telling the leg to stop new experiments, pack its tested results so far into `.amp/in/orb-backup/leg/bundle.tar.gz`, and end within 5 minutes; record `wrap_up_sent_utc` and set `status: wrapping-up`.
      - If `status == "wrapping-up"` and at least 5 minutes have elapsed since `wrap_up_sent_utc`: try `download_thread_file` to `destination: "$RELAY/legs/leg-NNN/bundle.tar.gz"` with `overwrite: true`, then archive with `update_thread({ thread, archived: true, stop_running_turn: true })`, clean up any runner worktree, and set `status: collected` if the download succeeded else `status: empty`.
   4. **Waiting on input (`awaitingUserInput`):**
      - If `awaitingUserInput.requiresHuman` is true: a read-only leg cannot proceed without human action, so archive with `stop_running_turn: true`, clean up any runner worktree, and set `status: error`.
      - Otherwise, if `nudges == 0`: send one message telling the leg to choose the simplest read-only option itself, finish its bundle, and end, and set `nudges: 1`. If `nudges >= 1`, leave it until it settles or reaches the time cap.
3. **Verify newly collected bundles immediately** (every leg with `status == "collected"`, overlapping verification with slower siblings still running) using Step 4.
4. Once every leg in the current wave has `status` in `verified`, `error`, `unavailable`, or `empty`, run Step 5 to integrate the wave, update artifacts and stripped state, check stop conditions, and either launch the next wave or close out.

## 4. Verify each bundle independently (read-only on shared state)

Do not edit `covered.md`, `anomalies.md`, `repros/`, or Amp artifacts during Step 4; wave-level deduplication and writes happen together in Step 5.

Unpack `$RELAY/legs/leg-NNN/bundle.tar.gz` into `$RELAY/legs/leg-NNN/unpacked/` and record your verdict in `$RELAY/legs/leg-NNN/verify.md`:

1. **Clean-room rerun in a detached worktree.** Create a temporary detached worktree at the pinned `{sha}` (`git worktree add --detach /tmp/verify-leg-NNN <sha>`), copy `unpacked/repro/` to `/tmp/verify-leg-NNN/repro/` (and whenever `plan.md` specifies `$RELAY/target-inputs.tar.gz`, stage it at `/tmp/verify-leg-NNN/.amp/in/orb-backup/target-inputs.tar.gz` and extract it into `/tmp/verify-leg-NNN/`), and run the leg's exact reproduction command from `/tmp/verify-leg-NNN`. Always remove the worktree (`git worktree remove --force /tmp/verify-leg-NNN`) afterward so diagnostic patches or build files never touch your main checkout. Compare reproduced outputs against `report.md`. Reject any claim whose script fails, requires undocumented changes, misses files in `repro/`, or disagrees with the reported numbers.
2. **Control and caveat audit.** Check whether each reproduced result supports its claim. Strip out overclaims: correlation stated as cause, missing null or matched controls, synthetic stress tests extrapolated to realistic distributions, internal model/solver metrics conflated with ground truth, or unweighted averages framed as weighted ones. Keep only what the executed check proves, with explicit scope and caveats. Do not run new exploratory experiments or solve a leg's Open Anomalies yourself during verification; queue verified unexplained discrepancies in `$RELAY/anomalies.md` for a Depth leg.
3. **Record verified candidates.** List each surviving claim, refutation/boundary condition, anomaly resolution, or new unexplained reproducible discrepancy in `verify.md`, then update the leg's row in `$RELAY/state.md` to `status: verified` with a one-line `outcome`.

## 5. Curate stripped state, artifacts, and wave transitions

Run once every leg in the current wave is `verified`, `error`, `unavailable`, or `empty`:

1. **Deduplicate across the wave and existing state.** Read every `verify.md` from the wave together against `$RELAY/covered.md` and `$RELAY/anomalies.md`. Merge overlapping discoveries from sibling legs into one stronger study rather than publishing duplicates, drop pure duplicates of `covered.md` with no new control or regime, and release any `assigned` anomaly that has no active Depth leg and was neither explained nor refuted back to `open`.
2. **Package clean repros.** For each newly admitted finding (`F*`) or new `open` anomaly (`A*`), build a minimal `$RELAY/repros/<id>.tar.gz` containing only the clean `repro/` scripts and small fixture files needed to rerun it, with zero prose theories or exploratory scratch dumps. Every number admitted to `$RELAY/covered.md` or published in a study artifact must be reproduced by the scripts inside `$RELAY/repros/<id>.tar.gz`.
3. **Update user-facing artifacts.** Publish or update one document artifact per admitted study (inside folder `<slug> studies`, passing `base_revision` when merging refutations, new controls, or transfer results into an existing study). Maintain one top-level overview artifact titled `<Topic> research` linking every study, summarizing verified takeaways, noting clean negative results and refutations, and listing open anomalies. Load `creating-artifacts` when an interactive visual or chart explains a verified result better than prose.
4. **Update stripped state and registry.** Append new findings to `$RELAY/covered.md`, revise existing `F*` lines in place whenever any leg refutes or narrows them (`F<n> [refuted]: ...` or narrowed scope), and update `$RELAY/anomalies.md` strictly following the stripped schemas in Durable state (no artifact URLs, hypotheses, or next steps). Record each finding's producing leg, lab, repro path, artifact ID, artifact URL, and `stressed_by` lab(s) in `$RELAY/state.md`'s Findings registry.
5. **Check stop conditions:**
   - The approved wave cap or overall time cap (`relay_start_utc` plus approved hours) is reached, or less than one per-leg cap remains.
   - At least one leg in the wave reached `verified`, and the wave produced zero new verified findings, zero refutations or boundary updates, and zero new open anomalies (saturation).
   - Two full waves in a row had at least half of their non-`unavailable` legs end in `error`.
   - No models remain in `plan.md`'s roster, or the user asked to stop.

If any stop condition holds, proceed to Close out. Otherwise reset `wave_relaunches` to `0`, increment `current_wave`, launch the next wave under Step 2, and end your turn with the schedule active.

## 6. Close out

1. Ensure every leg thread is archived (downloading any existing `bundle.tar.gz` to `$RELAY/legs/leg-NNN/bundle.tar.gz` first if a straggler produced one, and removing any leftover runner worktrees).
2. Clear the check-in schedule with `clear_schedule({ schedule_id })`.
3. Update the `<Topic> research` overview artifact one final time so it holds the complete verified portfolio, key refutations, remaining open anomalies, and how to rerun the verified repros.
4. Report to the user:
   - the link to the overview artifact and its main verified takeaways;
   - what your clean-room reruns verified, what was refuted or rejected during verification, and which open anomalies remain;
   - waves and legs run (models, how many produced admitted findings or refutations), total elapsed time, and why the relay stopped.
