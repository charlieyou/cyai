# Evidence behind the panel protocol

Compiled 2026-12-01. This file gives the finding behind each rule in `SKILL.md`, so that a change to the protocol can be weighed against the evidence.

Contents: limits of the evidence, where the protocol comes from, the evidence for each rule, when a panel is not worth running, sources.

## Limits of the evidence

- No study tests this exact setup: flagship models from three labs, each a tool-using agent, answering open-ended questions, with a coordinator that checks claims. The nearest studies are named under each rule.
- Most 2026 studies use multiple-choice, closed-book, or LLM-judged tasks. Several use small or open-weight models, and their effect sizes may not carry over to flagship models.
- Verification level: the abstracts of the sources marked ✓ were re-read while writing this file (for Kim, Scaling Agent Systems, the results section). The other sources were read by research subagents in the same session and their numbers were not re-checked.
- Re-check this file when the models change. Several findings concern how strongly models conform or prefer their own output, and these traits differ between model generations.

## Where the protocol comes from

The starting point is the design brief `docs/debate.md` in `charlieyou/cerberus` (April 2026), which shaped Cerberus's `ask` panel and `--debate` mode. Its conclusions: diversity of models matters more than the number of agents (Yang ✓), debate among similar agents does not raise expected accuracy over a vote (Choi "Debate or Vote" ✓), identity cues cause conformity and anonymising responses reduces it (Choi "Identity" ✓), sharing calibrated confidence helps (Zhu ✓), and the value is largest for judging tasks.

Research from April to December 2026 keeps part of that and changes the rest.

Kept from Cerberus:

- An independent first round with no view of other panelists.
- One model per lab.
- Removing model identity before anything is compared.
- Per-claim confidence.
- Use for judging, not for generating.

Changed:

- **Full peer broadcast became a challenge message that lists the open claims and their evidence, without authors or counts.** Shu ✓ found that anonymising the panel did not stop the collapse into unanimity, and that showing verdict labels alone reproduced 91.5% of it.
- **Two or three debate rounds became at most one challenge round.**
- **Confidence-weighted aggregation became confidence for choosing what to check.**
- **Assigned reasoning strategies were dropped.** With current models the differences between model families account for the gain, and persona prompts add little (Wu H., DEAR).
- **Agreement stopped counting as evidence, and the coordinator's own checks were added before any exchange.**
- **The coordinator now judges blind.**

## Evidence for each rule

### Agreement is not verification

- Nine frontier judges from seven labs carried about two independent votes, the best single judge matched or beat the whole panel, and unanimous verdicts were wrong 9.1% of the time (Kohli ✓).
- When two models are both wrong they give the same wrong answer 60% of the time on HELM against 33% by chance, and more accurate models have more correlated errors, across providers (Kim, Correlated Errors).
- On open-ended questions all of a set of models were wrong together on 5% to 13% of items (Chen).
- Polling several models gave no consistent gain over one sample on questions with no external check, at up to 25 times the cost (Denisov-Blanch).
- Ten reviewers unanimously endorsed a vulnerability that did not exist; one executed test refuted it. A unanimous rejection in the same study was later a real CVE (Agarwal).

### Record the round 1 split, and check before any exchange

- A 7-model panel judging code went from 39.5% to 95.2% unanimous after one round, while accuracy moved less than one point. 96.3% of changed verdicts followed the displayed majority. Before the exchange, two thirds of the panel's errors were on split votes; afterwards every error was unanimous. An execution check fixed errors before the exchange and none after it. Asking panelists to reconsider with no peer input reproduced 79.6% of the collapse (Shu ✓).

### No consensus goal, no authors, no counts

- Agents weigh a response by whose it is, and sycophancy toward peers is far more common than holding to their own answer; removing identity markers reduces both (Choi "Identity" ✓).
- A lone correct agent among five moved group accuracy from 5.6% to only 14.0%; two correct agents moved it to 61.2% (Hao).
- A correct minority was overridden in 13.5% of runs and rescued the answer in 5.8% (Pitre).
- Wrong peers raised harmful revisions by 47 points while correct peers raised helpful ones by 19, and instructions to think before changing reduced both kinds of revision alike (Qu). This is why the protocol withholds counts instead of asking panelists to resist them.
- One dissenter who argues correctly cut yielding to pressure by 54 to 73 points (Kumarappan), and discussion overturned a wrong majority only when agents voiced their dissent (Mansuri). This is why the challenge message tells panelists to keep positions they still believe.

### Judge blind

- Judges gave "self"-labelled work higher scores and "other"-labelled work lower scores whatever its real source; with labels removed the preference disappeared (Chae ✓).
- In blind, order-swapped comparisons, frontier models picked their own answer 58% of the time where human voters picked it 34% (Arena team). Style can still give an author away, so blinding reduces this bias and does not remove it.
- A flagship model accepted its own wrong answers 60 to 67 points more often than other models' wrong answers (Zhang G.). About half of earlier self-preference findings do not survive a control for judge accuracy (Roytburg), and one study found none when a deterministic verifier decided correctness (Guey).
- Position: 21% to 41% of matched comparisons were decided by slot (Yagubyan). The labels are assigned in shuffled order, so reading in label order is a random order.
- Length and format: the longer summary won 74% of decided pairs, 57% under a length budget (Zarei); format preference was the largest judge bias measured (Soumik). This is why every panelist gets the same template and word limit.
- Tone: in pairwise comparison the assertive answer won nearly every tie, and in pointwise scoring it did not (Datta, small judge only). This is why the ledger rates claims one at a time first.

### Choose and graft

- With Opus, GPT-5.4 and Gemini 2.5 Pro, a diverse panel plus judge selection beat one Opus call in 81% of tasks. A vote scored 50%, and blending by a weaker model scored 18% (Maryanskyy ✓, LLM-judged; the gap narrows under independent judges).
- A council of three flagship models with a structured intermediate state tied its best member (70.98 against 70.52), beat direct fusion by 1.87 points, and kept only 51.1% of the points that exactly one candidate made (Wu S. ✓). This is the source of "about ties its best member" and of the pass over `single` claims.
- An aggregator that read full reasoning traces made 12 helpful and 5 harmful changes; one that read only final answers made 6 and 6 (Fadnavis).
- Three-model majority voting had a negative mean gain over the best model (Chen).
- A judge that ranks candidates, combined with agreement counts, beat a vote by up to 40 points when the correct answer was held by a minority (Ji).

### At most one challenge round, and only evidence moves a claim

- 90% to 95% of discussions converged after one round, and forcing six rounds multiplied cost without improving accuracy (Ji). Accuracy was flat from two rounds onward (Ferreira). Answers reached by one-round consensus were right 82% of the time, and by longer debates 46% (Pitre); harder questions also take longer, so this gap is not all caused by the extra rounds.
- With flagship models, the selected option was unchanged in over 90% of comparisons after debate (Qian).
- Text-only critique made outputs worse in all four models tested, by 1.6 to 15.5 points. Self-checking with the same tools did not help. A separate critic that executed code, with changes accepted only on that evidence, gained 5.3 points (Parmar ✓).
- A critic that yielded to a confident rebuttal produced the worst result in a code review study; requiring explicit disagreement improved it (Qiu).
- A reviewer from another model family found errors in 3 of 19 fixes that same-family reviewers had approved (Agarwal).

### Confidence chooses what to check

- Top models from each lab are usably calibrated on multiple choice (ffrench-Constant), and a numeric scale ranks answers better than verbal levels (Zhang, Linguistic and Internal Confidence).
- An overconfidence warning plus arguing both sides cut calibration error by 2 to 6 points on recent models (Hsiao). The brief's "strongest case against" line and the bet wording come from this.
- On hard questions with no external check, confidence did not separate right answers from wrong ones (Denisov-Blanch), and coding models were overconfident in every setting tested (Tuerlings).

### Three seats, one per lab, comparable in strength

- Two diverse agents matched sixteen identical ones (Yang ✓; the Cerberus brief notes that its experiments used 7B to 8B models).
- At matched quality, mixed-lab ensembles beat sampling one model by a small margin in 60 of 60 comparisons; when one model is clearly better, sampling it is the stronger choice (Chen; Li, Self-MoA).
- Enlarging the pool often lowered results below the best single model (Marjanović).
- With seven agents instead of three, a correct minority was suppressed more often and rescued less often (Pitre).
- Models from one lab share somewhat more errors than models from different labs: error correlation was 0.53 within a family against 0.46 across families (Chen), and agreement when both are wrong was 0.066 higher for models from the same company (Kim, Correlated Errors).

### Two effort levels, set by the slowest seat

- In nine panels run from 3 to 10 December 2026 with Fable and Astra at `high` and Neon at `xhigh`, round 1 took a median of about 16 minutes for Fable, 9 for Astra and 22 for Neon. Neon took 2.1 to 4.4 times Astra's time in every panel and was the slowest seat in eight of the nine, at 1.2 to 2.8 times Fable's time, with 59 minutes on the longest. These times come from the panelists' own threads, measured from thread creation to the end of their first turn.
- Published effort sweeps collected on 12 December 2026 (vendor charts and third-party write-ups, mostly single runs on 20 to 70 tasks, not checked against primary sources) show Fable's gains above `high` as uneven: about +4 points on one FrontierCode run at 2.1 times the cost, −1.5 on another, −0.6 on CursorBench, and a tie on the Artificial Analysis index. Fable at `xhigh` took about 1.8 times as long as at `high`, which would put it near 28 minutes against Neon's 22. Astra gained about 1 to 5 points from `high` to `xhigh` at about 1.3 times the cost, and `max` added little more on most charts.
- The levels first ran Neon at `xhigh` in `deep` and `high` in `standard`, with Fable one step below Neon so that it would not become the slowest seat and Astra one step above it to use time already spent waiting.
- Claude Opus 5.6 then took seat 1 from Fable, and every seat moved up one effort step where the model allows it: Opus to `xhigh` in `deep` and `high` in `standard`, Neon to `xhigh` in both, since `xhigh` is its highest effort, and Astra to `max` in both. Astra's step above `max` is `persistent`, which can work for up to 24 hours, longer than the one hour the coordinator waits for a seat. Opus 5.6 has the same five effort levels as Opus 5.5, but Anthropic says a level does not mean the same amount of thinking on each model. Neither level has been timed with Opus 5.6.
- `standard` now runs every seat one step below `deep`: Opus at `high`, Astra at `xhigh`, Neon at `high`.

## When a panel is not worth running

- Sequential, tool-heavy implementation work: every multi-agent variant scored below a single agent on SWE-bench Verified, by 2.1% to 14.9% on a 20-instance subset, and by 39% to 70% on sequential planning (Kim, Scaling Agent Systems ✓).
- Reasoning at an equal token budget: one strong model matched or beat multi-agent designs (Tran).
- Any question where one model is clearly ahead, or where the plan is to trust the agreement without checking it.

## Sources

Cerberus design brief (April 2026):

- Yang et al., Understanding Agent Scaling in LLM-Based Multi-Agent Systems via Diversity, [arXiv:2602.03794](https://arxiv.org/abs/2602.03794) ✓
- Choi et al., Debate or Vote, [arXiv:2508.17536](https://arxiv.org/abs/2508.17536) ✓
- Choi et al., When Identity Skews Debate: Anonymization for Bias-Reduced Multi-Agent Reasoning, [arXiv:2510.07517](https://arxiv.org/abs/2510.07517) ✓ (cited in Cerberus under its earlier title)
- Zhu et al., Demystifying Multi-Agent Debate: The Role of Confidence and Diversity, [arXiv:2601.19921](https://arxiv.org/abs/2601.19921) ✓

Deliberation and exchange, 2026:

- Shu, Unanimity Without Persuasion, [arXiv:2609.26145](https://arxiv.org/abs/2609.26145) ✓
- Parmar et al., When Helping Hurts and How to Fix It, [arXiv:2606.02866](https://arxiv.org/abs/2606.02866) ✓
- Hao, Not All Flips Are Conformity, [arXiv:2606.00820](https://arxiv.org/abs/2606.00820)
- Pitre et al., Understanding Communication Failures in Multi-Agent LLM Systems, [arXiv:2610.32060](https://arxiv.org/abs/2610.32060)
- Qu, Easier to Mislead Than to Correct, [arXiv:2606.01637](https://arxiv.org/abs/2606.01637)
- Kumarappan, Not Just RLHF, [arXiv:2605.12991](https://arxiv.org/abs/2605.12991)
- Mansuri, Multi-agent discussion gains less when dissent is withheld, [arXiv:2609.38324](https://arxiv.org/abs/2609.38324)
- Qian, What Does Multi-Agent Debate Actually Change?, [arXiv:2609.08016](https://arxiv.org/abs/2609.08016)
- Ferreira, Beyond Symmetric Agents, [arXiv:2609.35875](https://arxiv.org/abs/2609.35875)
- Ji, Candidate supply and answer selection shape the value of LLM judging, [arXiv:2608.25937](https://arxiv.org/abs/2608.25937)
- Wu H., DEAR / Group Perspective Matters, [arXiv:2608.03648](https://arxiv.org/abs/2608.03648)
- Tran, Single-Agent LLMs Outperform Multi-Agent Systems Under Equal Thinking Token Budgets, [arXiv:2604.02460](https://arxiv.org/abs/2604.02460)
- Agarwal, Refute-or-Promote, [arXiv:2604.19049](https://arxiv.org/abs/2604.19049)
- Qiu, Adversarial Review, [arXiv:2608.18167](https://arxiv.org/abs/2608.18167)

Combining answers:

- Maryanskyy et al., When Agents Disagree: The Selection Bottleneck, [arXiv:2603.20324](https://arxiv.org/abs/2603.20324) ✓
- Wu S. et al., An Inspectable LLM Council, [arXiv:2604.02923](https://arxiv.org/abs/2604.02923) ✓ (use v6 or later; earlier versions report results that were withdrawn)
- Fadnavis, Beyond Consensus: Trace-Level Synthesis in Mixture of Agents, [arXiv:2605.29116](https://arxiv.org/abs/2605.29116)
- Chen, When Does Combining Language Models Help?, [arXiv:2606.27288](https://arxiv.org/abs/2606.27288)
- Li et al., Rethinking Mixture-of-Agents (Self-MoA), [arXiv:2502.00674](https://arxiv.org/abs/2502.00674)
- Marjanović, Mo' Models, Mo' Problems, [arXiv:2609.17306](https://arxiv.org/abs/2609.17306)
- Kim et al., Towards a Science of Scaling Agent Systems, [arXiv:2512.08296](https://arxiv.org/abs/2512.08296) ✓

Correlated errors:

- Kohli, Nine Judges, Two Effective Votes, [arXiv:2605.29800](https://arxiv.org/abs/2605.29800) ✓
- Kim et al., Correlated Errors in Large Language Models, [arXiv:2506.07962](https://arxiv.org/abs/2506.07962)
- Denisov-Blanch, Consensus is Not Verification, [arXiv:2603.06612](https://arxiv.org/abs/2603.06612)

Judge bias and confidence:

- Chae et al., Self- and Other-Labels Induce Bidirectional Bias in LLM Judges, [arXiv:2608.18091](https://arxiv.org/abs/2608.18091) ✓
- Arena team, Do LLM Judges Favor Themselves?, [arena.ai/blog/llm-judge-self-preference](https://arena.ai/blog/llm-judge-self-preference)
- Zhang G., Can We Trust LLM Judges, [arXiv:2609.12002](https://arxiv.org/abs/2609.12002)
- Roytburg, Are LLM Evaluators Really Narcissists?, [PMLR v306](https://proceedings.mlr.press/v306/roytburg26a.html)
- Guey, Self-Preference Is Weak or Absent in Verifiable Instruction-Following Revision, [arXiv:2606.20093](https://arxiv.org/abs/2606.20093)
- Yagubyan, [GroundLM 2026](https://aclanthology.org/2026.groundlm-1.64.pdf)
- Zarei, Disentangling and Mitigating Biases in LLM-as-a-Judge Evaluation of Summaries, [arXiv:2611.37292](https://arxiv.org/abs/2611.37292)
- Soumik, Judging the Judges, [arXiv:2604.23178](https://arxiv.org/abs/2604.23178)
- Datta, [ACL SRW 2026](https://aclanthology.org/2026.acl-srw.33.pdf)
- ffrench-Constant, ConfidenceBench, [arXiv:2607.20526](https://arxiv.org/abs/2607.20526)
- Zhang, When Linguistic and Internal Confidence Diverge, [arXiv:2608.28382](https://arxiv.org/abs/2608.28382)
- Hsiao, Rethinking Verbalized Confidence for LLM-as-a-Judge, [arXiv:2609.10996](https://arxiv.org/abs/2609.10996)
- Tuerlings, Verbalized Uncertainty in Coding LLMs, [UncertaiNLP 2026](https://aclanthology.org/2026.uncertainlp-main.21/)
