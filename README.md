# cyai

Skills, plugins and configuration for coding agents. `link-all.sh` installs them into the user's agent directories.

## Saved prompts

`prompts/` holds copies of prompts saved in Amp under Settings → Prompts. The file name is the name that runs the prompt. `link-all.sh` does not install them, so change both copies together.

## Skills that run several agents

Five skills start other agents. They differ in what those agents share, and each names its neighbors in its description.

- `swarm`: workers that each take a slice of one question, or race on the same brief, finish within the turn, and return one report. It is part of the pstack pack in the user skills repository and is not in this repository.
- `coordinating-worker-threads`: workers that each own separate paths of one task for hours or days, with a coordinator that nudges them and lands their commits.
- `swarming-features`: takes a feature from request to landed code. It plans and reviews, then loads `coordinating-worker-threads` to build.
- `hill-climbing`: threads that take turns on one solution to improve one score. It does not load `coordinating-worker-threads`, because it replaces a stalled thread where that skill nudges one.
- `research-relay`: waves of short-lived threads rotated across models for open-ended empirical research without a scalar score, passing only stripped facts or minimal reproducible anomalies between waves after independent clean-room verification.

## External references

The sources behind a skill are listed here, so that the skill files hold only instructions.

### driving-skydive

These sources shaped how the skill and its scripts are written.

- Anthropic, [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices). Fragile steps go in scripts that handle their own errors, and the description says what the skill does and when to use it.
- OpenAI, [Build skills](https://developers.openai.com/codex/build-skills) and [Rethinking skills and prompts for GPT-6 Astra](https://developers.openai.com/blog/rethinking-skills-and-prompts-for-gpt-6-astra). The description is short and front-loads its trigger, and deterministic shell work goes in `scripts/`.

### hill-climbing

These sources shaped the skill and its script.

- Dan Robinson and Josu San Martin, [Swarm Scaling Laws](https://www.paradigm.xyz/writing/swarm-scaling-laws), Paradigm, and its [Appendix A](https://assets.ctfassets.net/vb2n37v5ldjn/17R604Slh0EQ3tAzam60Cc/4a535bbbb0e1d5fdaca81ee509733718/swarm-scaling-laws-appendix-a.pdf). Legs are short-lived and hand on only the best solution, relays share nothing else with each other, and cost is U-shaped in the number of relays. The post found that a skill of heuristics changed nothing and that a harness did, so the rules are in `scripts/climb.py` and the skill text covers only what the coordinator does.
- Paradigm, [nanoclimb](https://github.com/paradigmxyz/nanoclimb) at `bd6ecb1`, licensed MIT or Apache-2.0. The leg prompt, the continuation message, the two-condition referee question with its certainty bar of 80, the three sizes of stretch target and how they tighten as waves stall, the unhinted first leg, and the stall count are adapted from its `runner.rs`, `referee.rs` and `plan.rs`.

The MIT notice for the text adapted from nanoclimb is in `skills/hill-climbing/LICENSE-nanoclimb`.

The script differs from nanoclimb where Amp does, and in some choices of its own:

- A leg is an Amp thread in its own orb, so a new thread stands in for wiping the workspace and the agent's home directory. That orb is a clone of the repository, so unlike a nanoclimb worker a leg can read the repository's git history, its guidance files, and the other `climb/` branches on the remote.
- The referee runs on a timer and not on context use, because a coordinator cannot read a thread's context size.
- A leg delivers by pushing commits, and the script scores every commit it finds at each check-in. A nanoclimb worker asks for an official score and gets it back. A leg here gets nothing back, because the coordinator sends a running leg nothing.
- A stretch target comes from a formula and not from a model call, so the script makes no model calls. A score with a limit needs `--bound` for that reason.
- A climb is limited by hours, for the whole climb and for each leg, and not by dollars or a number of legs. It also stops after four waves in a row with no new best, which nanoclimb leaves to the budget.
- The coordinator recommends the relays, both time limits and the models from the type of task, and starts only after the user confirms them. `init` has no defaults for the relays and the time limits for that reason.
- The relays are a range that usually starts at 3, where nanoclimb defaults to 1. One relay is cheapest on an easy target, but a climb here is limited by time, and more relays reach a score sooner. The post tested 1, 4, 8, 16 and 32 relays on one benchmark, so 2 and 3 are estimates from its fitted cost law, which puts the cheapest number near 2 where one and four relays cost the same.
- A candidate is scored in a new checkout with its own temporary directory, which is deleted afterwards. The evaluator still runs the candidate's code as the coordinator's user, without a sandbox.

### research-relay

This skill adapts the relay and multi-model mechanisms that survive without a scalar metric, in Markdown only with no harness script.

- Dan Robinson and Josu San Martin, [Swarm Scaling Laws](https://www.paradigm.xyz/writing/swarm-scaling-laws), Paradigm, and [nanoclimb](https://github.com/paradigmxyz/nanoclimb): short-lived threads archived after each leg, zero cross-talk among sibling legs, and stripping beliefs and scratch scripts from handoffs to break single-session lock-in.
- The `panel` skill in this repository: three-lab model rotation (`claude-opus-5-6`, `gpt-6.3-astra`, `gemini-4-neon`), `deep`/`standard` effort tiers, bundle exchange with `download_thread_file`, and coordinator-owned independent verification of every claim before admission.

### setting-up-learning-teams

These sources changed what the skill says.

- Hatchery, [The bitter lesson for agent memory](https://hatchery.build/blog/the-bitter-lesson-for-agent-memory). Workers look up how earlier tasks like theirs went, and memory keeps short pointers to the threads, which remain the evidence.
- Spencer Sunwoo Hong and Sagar Chethan Kumar, [Make no mistakes: Autonomous companies in the wild](https://arxiv.org/abs/2612.11474), arXiv:2612.11474. The team records what the work is for, the daily review suspects the team's own output first, each change says how long its result needs to show, and a request that is not a decision says what is blocked, what was tried and the one action needed.
- Anthropic, [The political economy of multi-agent governance](https://www.anthropic.com/research/multi-agent-governance). A lesson lapses when no task meets it, each review proposes rules to retire and counts the rules in force, workers take evidence and not conclusions from earlier tasks, and memory says who may use a shared limit for what.
- Lance Martin, [Unhobbling agent harnesses](https://claude.dev/blog/unhobbling-agent-harnesses/), claude.dev. One independent check per result and no repeat of a check that passed, a limit on retries, a worker's brief that says by when the result is needed and how much effort it is worth, work divided by what each part needs to know, and fixes that give an agent what it lacked instead of another rule.
- The Startup Ideas Podcast with Kenshi Arasaki, [Build an Agent-First Company With a Tiny Team](https://x.com/startupideaspod/status/2130769114465714573), the written guide to [the episode Greg Isenberg posted](https://x.com/gregisenberg/status/2130819494444679182). The inputs name which source is the truth where two disagree, work that fits a team the owner already has goes to that team, and what every agent reads on every task stays short.
- Joe Shirey and Amanda Fitch, [Designing Better Loops: How to Build Reliable Guardrails for Multi-Agent Coding](https://cloud.google.com/blog/topics/developers-practitioners/designing-better-loops-how-to-build-reliable-guardrails-for-multi-agent-coding), Google Cloud. A check that the worker wrote for its own result does not count, and a reviewer is asked what is wrong with the result and runs on a model from another lab than the worker's where the team has one.
- A new check is relied on only after it has failed on a result known to be wrong, and the worker does not write or change it: LangChain, [How we rebuilt LangSmith Chat into a persistent agent](https://www.langchain.com/blog/how-we-rebuilt-langsmith-chat-into-a-persistent-agent); Lydia Hallie, [Rethinking Claude Code best practices](https://claude.dev/blog/rethinking-claude-code-best-practices/), claude.dev.
- A lesson is tested on a past case before the owner sees it: LangChain, [Better Harness: A Recipe for Harness Hill-Climbing with Evals](https://www.langchain.com/blog/better-harness-a-recipe-for-harness-hill-climbing-with-evals); OpenAI, [Build an Agent Improvement Loop with Traces, Evals, and Codex](https://developers.openai.com/cookbook/examples/agents_sdk/agent_improvement_loop); Komodor, [Self-Improving Agents: A Practical Guide to Continuous Learning](https://komodor.com/blog/self-improving-agents-practical-guide-to-continuous-learning/); Amp, [How Thorsten Ball Uses Amp](https://ampcode.com/docs/using-amp/thorsten).
- Upkeep keeps the evidence and never rewords or summarizes: [Useful Memories Become Faulty When Continuously Updated by LLMs](https://arxiv.org/html/2605.12978); OpenClaw, [Dreaming](https://docs.openclaw.ai/concepts/dreaming); Anthropic, [The components of agent memory](https://anthropic.com/engineering/components-of-agent-memory); Reddit, [self-improve skill and lessons-learned.md audit](https://www.reddit.com/r/ClaudeAI/comments/1x8a2m2/selfimprove_skill_lessons_learnedmd/).
- An agent other than the Dreamer checks the Dreamer's upkeep: Jason Croucher, [Part 2 of Dreaming AI: The dream worked, so I built a brain](https://medium.com/@jason.croucher/part-2-of-dreaming-ai-the-dream-worked-so-i-built-a-brain-9a80b9fca217); Letta, [Memory & dreaming](https://docs.letta.com/configuration/memory).

The skill itself points to the [Amp documentation](https://ampcode.com/docs).

These setups and studies were read as prior art and compared with the design. None of them changed the skill by itself.

Coordinator with workers:

- Steve Yegge, [Welcome to Gas Town](https://yegge.ai/essays/welcome-to-gas-town) and [Gas Town: from clown show to v1.0](https://steve-yegge.medium.com/gas-town-from-clown-show-to-v1-0-c239d9a407ec)
- DoltHub, [Multi-Agent Persistence](https://www.dolthub.com/blog/2026-03-13-multi-agent-persistence/) and [A Day in Gas Town](https://www.dolthub.com/blog/2026-01-15-a-day-in-gas-town)
- heise online, [Full Control: Gas Town Orchestrates Ten or More Coding Agents](https://www.heise.de/en/background/Full-Control-Gas-Town-Orchestrates-Ten-or-More-Coding-Agents-11178824.html)
- Ultrathink, [We Let 10 AI Agents Run Our Startup for 90 Days](https://ultrathink.art/blog/ten-ai-agents-ran-our-startup)
- Anthropic, [How an Anthropic Japan BDR runs his day with a fleet of Claude agents](https://claude.com/resources/articles/how-an-anthropic-japan-business-development-representative-runs-his-day)
- Anthropic, [Project Vend: Phase two](https://www.anthropic.com/research/project-vend-2)
- Latent Space, [Reality: The Final Eval](https://latent.space/p/andon), an interview with Andon Labs
- Anthropic, [How we built our multi-agent research system](https://www.anthropic.com/engineering/built-multi-agent-research-system/)
- Anthropic, [Harness design for long-running apps](https://www.anthropic.com/engineering/harness-design-long-running-apps)
- Domu, [Our learnings creating our first AI colleague in Slack](https://domu.ai/blog/learnings-ai-first-colleague)
- Kris Racette, [Operating a 10-agent business as a one-person company](https://medium.com/%40krisracette/operating-a-10-agent-business-as-a-one-person-company-4fc3441342bc)

Lessons written after each task:

- Every, [Compound Engineering](https://every.to/guides/compound-engineering)
- Geoffrey Huntley, [Ralph Wiggum as a "software engineer"](https://ghuntley.com/ralph)
- Lance Martin, [Claude Diary](http://rlancemartin.github.io/2025/12/01/claude_diary)

Background review of transcripts:

- Anthropic, [Dreams](https://platform.claude.com/docs/en/managed-agents/dreams) in the Claude Platform docs
- OpenClaw, [Memory architecture](https://docs.openclaw.ai/concepts/memory-architecture)
- Letta, [Introducing Context Repositories: Git-based Memory for Coding Agents](https://www.letta.com/blog/context-repositories)
- Aaron Fulkerson, [The Half of Dreaming We Were Missing](https://aaronfulkerson.com/2026/05/13/what-the-dream-found)
- SOTAAZ, [We Ran Anthropic's Memory "Dreaming" on Our Own Claude Code Notes](https://sotaaz.com/post/agent-memory-dreaming-en)
- Nick Meinhold, [My AI Dreams While I Sleep](https://dev.to/nickmeinhold/my-ai-dreams-while-i-sleep-27cj)
- The New Stack, [article on Anthropic's agent memory dreaming](https://thenewstack.io/anthropic-agent-memory-dreaming/)
- Reddit, [Would you let Claude rewrite its own memory while you sleep?](https://www.reddit.com/r/ClaudeCode/comments/1y63cz3/would_you_let_claude_rewrite_its_own_memory_while/)

Memory that is checked or approved when used:

- GitHub, [Building an agentic memory system for GitHub Copilot](https://github.blog/ai-and-ml/github-copilot/building-an-agentic-memory-system-for-github-copilot) and [About GitHub Copilot Memory](https://docs.github.com/en/copilot/concepts/agents/copilot-memory)
- LangChain, [How we built Agent Builder's memory system](https://www.langchain.com/blog/how-we-built-agent-builders-memory-system)
- HRBR, [Does Cursor have memory? What happened to Cursor Memories](https://gethrbr.com/blog/cursor-memories)
- [The Memory Trap: Language Agents Overgeneralize from Benign Interactions](https://arxiv.org/html/2611.07554)
- Hacker News, [discussion of "The bitter lesson for agent memory"](https://news.ycombinator.com/item?id=50779419)
