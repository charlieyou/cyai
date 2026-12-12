---
name: panel
description: "Answers one hard question with a panel of three flagship models from different labs: each answers independently in its own Amp thread, then the coordinator checks their claims against evidence and writes one answer that keeps unresolved disagreement visible. Use only when the user asks for it by name: /panel, 'ask the panel', 'panel this'. It reviews results, a plan, a design or a diagnosis; it is not for implementation work, lookups, generating candidate artifacts to pick from (arena), or breaking a change with repros (interrogate)."
disable-model-invocation: true
---

# Panel

A panel is three panelists plus you, the coordinator. Each panelist is a flagship model from a different lab, running in its own Amp thread, and answers the same brief without seeing the others; these independent answers are round 1. You do not answer the question as a fourth panelist and you do not count votes. You compare the panelists' claims, check them against evidence, and write the answer.

The protocol follows the research in `reference/evidence.md`. Read that file when the user asks why a rule exists or wants to change the protocol.

## Rules that decide the result

- **Agreement is not verification.** Models from different labs make many of the same mistakes, so three agreeing answers are worth much less than three independent opinions and are sometimes all wrong. A claim is verified only when you have run or opened what shows it.
- **The round 1 split is the signal, so record it before anything else happens.** Panelists who see other answers, or who are only asked to reconsider, become nearly unanimous without becoming more accurate. Most panel errors sit on claims where round 1 was split.
- **Never ask panelists to agree, and never show them who holds a position or how many do.** Panelists change answers toward the majority they are shown, a lone correct panelist rarely converts the others, and a named author changes how an answer is judged.
- **Judge blind.** A model favours an answer it is told is its own and marks down one it is told is another's. Read the responses under random labels until your answer is written.
- **Choose and graft.** Pick the response that held up best and add what the others found. Do not average positions into a compromise.
- **At most one challenge round, and only evidence moves a claim.** Nearly all change happens in the first exchange, and a critique helps only when it comes with a check that was run or a source that can be opened.

## When a panel fits

Use a panel to judge something that already exists (results, a plan, a design, a diagnosis, a research direction, a choice between options) when being wrong is costly and no one model is known to be best at it. On average a panel about ties its best member. What it adds is the errors and points that only one model sees, and a list of which claims are uncertain. It costs at least three times one answer, and you wait for the slowest panelist.

A panel adds little when a command or a lookup settles the question, when the task is to build something step by step, or when one available model is clearly stronger than the rest at this kind of question. In those cases do the work yourself. When the user asked for a panel anyway, run it and say in one sentence why it may add little.

## Procedure

Keep all panel files in one directory, written `$PANEL` below: `.amp/in/orb-backup/panel-<topic>/` in an orb, any scratch directory elsewhere. The tools `download_thread_file` and `list_agent_modes` are in the `amp` module and are called through `code_exec`.

### 1. Write the brief

Write `$PANEL/brief.md`. Every panelist gets this text and nothing else, so it carries everything they need:

- The question in the user's words, what the answer will be used for, and the constraints the user set.
- Where the evidence is: paths, URLs, artifact URLs, commit SHAs, and which source is the truth when two disagree.
- The response instructions below, copied as written.

Leave out your own view of the answer, the hypothesis you favour, the names of the other models, and any goal of agreement. A brief that states your framing makes all three answers resemble it, and you lose the differences you are paying for.

Panelist orbs start from the project's default branch. They cannot see your working tree, unpushed commits, or files under `.amp/`. Pack anything else they need into one archive at `$PANEL/evidence.tar.gz`. In the brief, tell panelists to fetch it through `code_exec` with `download_thread_file` from the `amp` module, and give them the three values that call needs: your thread ID, the archive's path relative to your workspace root, and a destination under their own `.amp/in/orb-backup/`, where it survives until the challenge round. When the archive and their checkout hold different versions of the same file, say in the brief which one is under review.

Response instructions for the brief:

> This task is read-only: do not edit repository files, commit, push, or create threads. Check things yourself. Run the code and read the raw data and sources, not only their summaries.
>
> Write your response to `.amp/in/orb-backup/panel/round-1.md`, in at most 1,200 words, with exactly these three sections. Do not name yourself, your model, or its maker in the file.
>
> **Answer.** Your answer or recommendation in a few sentences. Take a position. When the question asks what to change or do, list each change you propose, with the numbers of the claims it rests on.
>
> **Claims.** The claims your answer depends on, numbered, most important first. For each one give:
> - the claim, as one sentence that is either true or false;
> - basis: `ran` with the command and the output that decides it, `read` with the file and lines or the URL and a short quote, or `inferred` with the reasoning;
> - the strongest case against the claim, in one sentence;
> - the probability that the claim is true, from 0 to 1. Models usually state this too high, so give the number you would bet on.
>
> **Not checked.** What you assumed or could not check, and what would settle each point.
>
> When the file is written, end with one sentence that says so.

Change the word limit when the question needs more room, and keep it the same for every panelist, because a longer answer wins comparisons for its length.

### 2. Seat the panel

Create the three threads with `create_thread` in one turn. Give each the brief as its whole prompt, identical for all three, with intent `independent-review`, the seat's effort from the level you chose below, and the title "Panel seat N: topic". Use the orb size the user named. When they named none, pass `a1.tiny` when the evidence is documents and data that panelists only read, and leave the orb size out when they must build or run the project.

Seats when the user names no models:

- seat-1: `anthropic/claude-fable-5-2`
- seat-2: `openai/gpt-6.3-astra`
- seat-3: `google-vertex/gemini-4-neon`

Choose one level for the whole panel; when the user names a level or an effort, use theirs. The panel waits for its slowest seat, and Gemini 4 Neon has been the slowest, so each level sets Neon's effort, runs Fable one step lower so that it finishes before Neon, and runs Astra, the fastest seat, one step higher:

- `deep`: Fable at `high`, Astra at `max`, Neon at `xhigh`. Use it when panelists must build, run, or measure the project to check claims, or when the answer turns on a long chain of evidence, such as a proof, a concurrency argument, or numerical results. Round 1 can take up to an hour.
- `standard`: Fable at `medium`, Astra at `xhigh`, Neon at `high`. Use it for everything else, such as reviewing a document, a plan, or a design that panelists mainly read.

A model seated in place of one of these runs at the effort of the seat it replaces, or at the highest effort it supports below that.

Keep one seat per lab and keep the seats comparable in strength: a weaker model added to fill a seat can lower the result, and two models from one lab share more of their errors. When `create_thread` rejects a model key, or a thread ends in state `error` because its model is unavailable, call `list_agent_modes` and seat another model of comparable strength from the same lab, with the same brief. When that lab has none, run two seats. With one lab available, tell the user a panel is not possible.

Panelists must be threads on other models. A `Task` subagent runs on your own model and adds no second opinion.

Write the level, and each seat's model, effort, and thread ID, to `$PANEL/roster.md`, then wait with `wait_for_threads` on all three, calling it again when it times out. Stop waiting for a seat one hour after you created its thread. A seat that has not settled by then is missing.

### 3. Collect and blind

Download each seat's `.amp/in/orb-backup/panel/round-1.md` with `download_thread_file`, to the absolute path of `$PANEL/seats/<seat>/round-1.md`. Do not open the downloaded files. When a settled seat has no file, send it one message that asks it to write its response to that path, wait once more, and try the download again. A seat that still has no file is missing.

Blind the files before you read anything. Run one shell command of your own, once, that draws a random order, copies the files in that order to `$PANEL/blind/round-1/A.md`, `B.md` and `C.md`, and writes `$PANEL/key.txt` with one line per seat: the label, a space, the seat name. The command creates the directory, prints nothing, and you do not choose the order. Confirm the result by listing `$PANEL/blind/round-1/` only. When the listing does not show one file per response, delete `blind/` and `key.txt` and run the command again. After that, never rerun it, because the ledger refers to these labels. Then read the blind files in full, including the reasoning and evidence under each claim.

Until `$PANEL/answer.md` exists, do not open `key.txt`, do not open or list `seats/`, and do not read the panelist threads. `read_thread` would also give you a summary in place of the exact text. When a response names its model despite the brief, disregard the name.

Continue with two responses when one seat is missing, and report the missing seat. With one response there is no panel: answer from it as a single opinion and say so.

### 4. Build the ledger

Write `$PANEL/ledger.md` with one entry for each numbered claim in the responses, merging the same claim across responses:

- the claim;
- which labels hold it and which contradict it, with each one's basis and probability;
- status: `agreed`, `contested`, or `single` when one response makes it and the others say nothing about it.

Add one entry for each proposed change, with the claims it rests on and the labels that propose or oppose it.

Rate each claim on its own evidence before you compare whole responses. Compared side by side, the more assertive and better formatted answer tends to win. These round 1 entries are the record of what the panelists thought independently; add to them later, and never overwrite them.

When you held a view before the panel ran, add it to the ledger as `coordinator` and hold it to the same standard as the others.

### 5. Check the claims yourself

Before any panelist sees anything from another, check every claim in the ledger, and record the command or source and the result:

- `contested`, `single`, and claims that every holder only inferred: run or read whatever decides them.
- `agreed` on a `ran` or `read` basis: run the command or open the source that one holder cited, against the version under review. Three panelists can run the same check against the wrong version and agree.

Use the stated probabilities to choose what to check first, starting with low and conflicting ones. Do not use them as weights: on hard questions stated confidence does not reliably separate true claims from false ones.

### 6. Run one challenge round, when the answer still depends on it

Run this round only when a claim that would change the answer is still unsettled after your own checks. Run it once.

Send the same message with `send_thread_message` to every seat that answered round 1. It lists the unsettled claims, each stated neutrally with the evidence offered for it and against it, in an order that does not group them by response:

> Other analysts answered the same brief independently. Below are claims from those responses that are not yet settled. Some are yours. The list does not say who made a claim or how many did.
>
> Test each claim against the evidence yourself: run the code, read the source, or redo the calculation. Give each a verdict of `holds`, `fails`, or `could not check`, with what you ran or read and what it showed. An argument that sounds right is not a check; give `could not check` when you could not test the claim. Keep any position you still believe. Nobody needs you to agree, only to report what you found.
>
> 1. (The claim.) For: (the evidence offered.) Against: (the evidence offered, or "none offered".)
> 2. (The next claim, in the same form.)
>
> Write the result to `.amp/in/orb-backup/panel/round-2.md`: one section per claim with the verdict and its evidence, then a section "Answer now" with your answer after these checks and what changed, if anything. Do not name yourself, your model, or its maker in the file. When the file is written, end with one sentence that says so.

Wait as in step 2, for at most one hour after you sent the message, then download each `round-2.md` to `$PANEL/seats/<seat>/round-2.md`. Copy the files to `$PANEL/blind/round-2/` under the labels the seats already have, with a shell command that reads `key.txt` and prints nothing, and read the blind copies.

A verdict changes a ledger entry only after you have run its command or opened its source yourself. A panelist who changed position without new evidence has conformed: record the change and leave the claim's status as it was. Agreement after this round is not evidence, because the panelists have now seen each other's claims.

### 7. Decide and report

Write the answer to `$PANEL/answer.md` before you open `key.txt`:

1. Pick the base: the response whose claims held up best under the checks. When the checks do not separate the responses, pick the one with the largest share of its claims on a `ran` or `read` basis.
2. Write the answer from the base.
3. Go through every `single` claim from the other responses. Include it when a check verified it, drop it with the reason when a check refuted it, and list it as unverified otherwise. Combined answers have kept only about half of what a single panelist found.
4. For each `contested` claim that no check settled, give both positions and what would settle it. Do not choose by count.
5. Recommend a proposed change when the claims it rests on were verified and no response opposes it or proposes something incompatible. Drop a proposal that rests on a refuted claim. List every other proposal as open, with each position.

Then open `key.txt` and report to the user:

- **Answer**: the answer or recommendation, with the proposed changes you recommend.
- **Verified**: the claims it rests on, each with the check you ran.
- **Split**: where round 1 disagreed, and for each point how it was settled or that it is still open.
- **Unverified**: claims the answer uses that you could not check, and open proposals.
- **Panel**: the level, each seat's model and effort with a link to its thread, any seat that was missing, whether the challenge round ran, and a link to the ledger.

When the user asked for the models to discuss or reach consensus, say in one sentence that the panelists did not exchange full answers, because that makes them agree without making them more accurate, and that this report is the consensus: what survived checking, and what is still disputed.

When the user asked you to act on the answer, apply the recommended changes and continue. For an open proposal, take the option that is easier to reverse, name that choice in the report, and continue.
