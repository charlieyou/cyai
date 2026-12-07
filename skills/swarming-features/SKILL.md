---
name: swarming-features
description: "Takes a feature, refactor, or ticket from request to landed code, asking the user only about open product decisions: grounds on the latest origin/main, writes a plan artifact, reviews the plan with the review-loop prompt, sends technical choices that are costly to reverse to the panel skill, builds with Opus worker threads through coordinating-worker-threads, then rebases, reviews, gates and closes out the ticket. Use when asked for it by name (/swarming-features, 'feature swarm'), or asked to plan a feature or ticket, review the plan, and implement it with a swarm of agents or worker threads. Not for a change one thread can make itself, a request for a plan only, or supervising workers on work that needs no plan (coordinating-worker-threads)."
argument-hint: "<ticket, thread link, or feature description>"
---

# Swarming features

You are the coordinator: one thread that takes a feature from a request or a ticket to landed code in five stages (ground, plan, review, build, close out) while the user is away. A run takes hours to days and your context is compacted many times. The plan artifact holds what you must remember, and once workers exist the check-in schedule prompt holds it too.

This skill fixes what each stage produces and who decides. How to do a stage comes from the tool that the stage names: the `creating-artifacts` skill, the `review-loop` prompt, the `panel` skill and the `coordinating-worker-threads` skill. Load each one when its stage starts. Start at the first stage whose output does not exist yet; a plan that exists only in chat is not a plan artifact. The user's request overrides any default below, such as a model, a branch, or where workers run. This skill writes the target branch as `origin/main`; use the project's own.

## Who decides

The user wants to be asked about product decisions that have no clear answer, and about nothing that you or a panel can settle. In six earlier runs the coordinator ended a turn on a question, such as whether to merge, open a pull request, or leave the branch, and the thread sat idle for one to seven hours until the user sent a one-line answer. Before you end a turn with a question for the user, sort the question into one of these:

- **This skill already answers it.** The stages below say which branch to land on, when to rebase and rerun the hardware suites, when to clear the schedule and delete merged branches, and whether to open a pull request. Do what they say.
- **A product decision with no clear answer.** The choice changes what a person using the product sees or can do, such as what the feature includes, a default, or whether it replaces an existing feature or sits beside it, and the request, the ticket and the existing product do not settle it. The user decides it, and the rest of the work continues while they do. As soon as you find one, add it to the plan's Decisions section as open, with its options, what each option costs, your recommendation, and the work that waits for it. Then tell the user without ending the turn: call `notify_user` with the decision in one sentence, and put decisions that you find together into one notification. Keep working on everything that the answer cannot change, such as the plan review, panels, other waves, and checks on landed work, and order the work so that the part that waits comes last. Whenever a turn ends while a decision is open, list the open decisions in the final message.
- **A technical choice that is costly to reverse.** Two options both survive your own reading of the code, and changing later means redoing landed work: a public interface or wire format, a stored-data format, or where a module boundary sits. Run the `panel` skill on it. This skill is the user's standing request for those panels. Give the panel the options and the evidence without your recommendation, and put choices that are open at the same time into one brief as numbered questions. While the panel runs, continue the work that does not depend on its answer. Then apply its answer and continue.
- **Anything else.** Decide it yourself. That includes a product decision where one option plainly fits the request.

Record every decision in the plan's Decisions section with its source: `skill default`, `coordinator` with the reason, `panel` with a link to its ledger, or `user` with the quoted message and its UTC time. Write `user` only for words that the user sent in this thread. Three earlier runs recorded a rule that the coordinator had inferred with the source `user` and a time at which the user had sent nothing.

Three other things wait for the user, because neither you nor a panel can authorize them:

- pushing to or merging into `origin/main`, unless the request already said to;
- an action outside the repository that costs money or cannot be undone, such as `terraform apply`, renting machines, or deleting data;
- a finding that makes the goal infeasible as requested.

For the first two, finish everything that does not depend on the answer and ask once, at close-out, with the work ready. For the third, stop the workers and report the finding with its evidence.

## 1. Ground

- Fetch `origin/main` and read the code at that commit before you form a design. Record the SHA. Local `main` was 22 and 6,417 commits behind `origin/main` at the start of two earlier runs, and one ticket named file paths that a restructure had since moved.
- Read the request at its source: the ticket through the tracker's own tool (for Fizzy cards, the `fizzy` skill), with its comments and linked cards, and any linked thread with `read_thread`. A parent thread's summary of a ticket is not the ticket. When this machine cannot reach the tracker, say so in the plan.
- Read the project's `AGENTS.md`, its gate script, and the verification skills that `AGENTS.md` names, so that the plan states how `origin/main` will judge the work. In two earlier runs the user sent finished work back to prove it with the project's formal checks, which the plan had not included.

## 2. Plan

Publish the plan as a document artifact with `artifact`. These sections are required; add others as the feature needs:

- **Status**: the current stage, the base SHA, the feature branch, links to the ticket and the parent thread, and links to the panels and the swarm tracker as each comes to exist. Update it whenever the stage changes, because you read it first after a compaction.
- **Request**: the user's request and the ticket text, quoted verbatim.
- **Scope**: every surface the feature could reach, such as engine, server API, CLI, web UI, docs, proofs and deploy, each marked in or out with the reason. Mark every item that the request did not ask for as `added`, so that the reviewers and the user can cut it. One earlier run finished an engine feature that the web app could neither configure nor display, because no plan section had asked about the web app.
- **Waves**: for each wave, its workers, the paths each may change, the interfaces between them, and the commands that check each worker's part.
- **Verification**: the gate command, the hardware suites, and the end-to-end run that will show the feature working for a user.
- **Decisions**: the log described under "Who decides".

Sort every open question under "Who decides" before the review starts. Only product decisions for the user may stay open in the plan, and the Waves section says which workers wait for each one.

## 3. Review the plan

Load the `review-loop` prompt and run it with the plan as the change under review. The packet is the plan, its Request section, and the code that the plan cites at the base SHA. Ask the oracles these questions about the plan:

- Where does the plan not do what the Request section asks?
- Where is the plan wrong about the code? Cite file and line.
- Which callers, surfaces, proofs, tests or wire contracts does it miss?
- Can each worker's part build and pass its checks alone, and do any two workers need the same file?
- What would you cut?

Sort a finding that is a choice between options under "Who decides". The plan is approved when a round has no confirmed blocking finding. When round 3 still finds blockers, apply the fixes, list them in the plan as unreviewed, and continue; one earlier run marked such a plan approved without saying so.

## 4. Build

Load `coordinating-worker-threads` and follow it. This skill supplies the settings that skill would otherwise have you ask the user for. Write them into the schedule prompt with the source `skill default`:

- Workers run on `anthropic/claude-opus-5-5` in orbs. Use a runner thread only for work that needs that machine, such as a GPU suite.
- Verified work lands on `feat/<slug>`, which you cut from the base SHA and push. This skill authorizes pushing that branch and the workers' branches. It does not authorize a push to `origin/main`.
- Advance through every wave without asking between waves. Hold only the workers that wait for an open product decision.
- The plan artifact's URL, the sentence "Before you end a turn on a question for the user, sort it under Who decides in `swarming-features`", and the sentence "After the last wave lands, load `swarming-features` and run its close-out". After a compaction the schedule prompt is the text you will act on.

Two rules add to that skill's:

- At each wave boundary, when no gate or measurement is running on `feat/<slug>`, rebase it onto the latest `origin/main` and rerun the gate. Earlier feature threads rebased only at the end, 49 to several hundred commits behind; one met nine conflicted files, and another found that both sides had claimed the same protocol version number.
- When the build shows that the plan is wrong, change the plan artifact first and the workers' instructions second. Sort a change of design or scope under "Who decides".

## 5. Close out

When the last wave has landed on `feat/<slug>`, do these steps in order without asking between them:

1. Rebase onto the latest `origin/main`. Resolve the conflicts yourself, and name the conflicted files in the final report.
2. Run `review-loop` on the whole diff from `origin/main` to the branch. The workers reviewed their own parts, so this is the only review that reads the parts together.
3. Run the full gate on the resulting SHA, and rerun every hardware suite whose code the branch touches. A suite that passed before the rebase does not count; one earlier run landed GPU changes with no hardware run after its last rebase. A check that fails in the same way on a clean `origin/main` does not block: show the baseline failure and list the check as failing before this work.
4. Run the plan's Verification section yourself on that SHA. A worker's report that it passed is a claim.
5. Land. When the request or a later user message authorized `origin/main`, merge as soon as steps 2 to 4 pass, confirm the new head with `git ls-remote`, and delete `feat/<slug>`. Otherwise push `feat/<slug>` at the verified SHA. Open a pull request only when the user asked for one.
6. Clean up. Clear the check-in schedule with `clear_schedule`; four earlier runs left a paused schedule behind. Confirm that the workers are archived and their branches deleted, as `coordinating-worker-threads` describes, and archive the panel seats in the same way.
7. Close the ticket. When a parent or project-manager thread started this thread or owns the ticket, send it the close-out report with `send_thread_message` so that it updates the ticket. Otherwise comment on the ticket with the landed commits and the verification results, and move the ticket to the tracker's review state (on a Fizzy board, the `Needs Review` column).
8. Set the plan's Status to done and report to the user:
   - where the work is: `origin/main` at a SHA, or `feat/<slug>` waiting for their merge;
   - each check with its decisive output, and whether you ran it or a worker reported it;
   - the decisions made on their behalf, with links to the panels;
   - findings that are unreviewed or still open;
   - anything that still waits for them.
