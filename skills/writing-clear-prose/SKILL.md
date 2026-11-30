---
name: writing-clear-prose
description: "Writes and revises English prose so that human readers understand it on the first pass. Use when drafting or editing explanations, documentation, essays, emails, PR descriptions, design docs, or dense AI drafts for human readers, or when asked to make text easier to read or less AI-sounding. Fixes the dense constructions that LLMs overuse: inanimate subjects with animate verbs, noun stacks and nominalizations, ad-hoc denominal verbs, dropped `that` and other signposts, long gaps between subject and verb, rare words and shifting terms, and reflexive \"not X, but Y\" contrasts and stock phrases. Not for writing agent prompts or code-only edits."
---

# Writing Clear Prose

Write for a human reader who reads once, left to right, with limited working memory. Post-trained LLMs compress phrasing to save tokens, which produces grammatical English that still makes readers pause and re-read, especially in long technical and chat conversations. Compression can also make each word harder: in one study, the more an LLM shortened a text, the longer and rarer its words became, and the higher the predicted reading time per word. Keep the function words that prevent a misreading (rule 4), and get brevity by choosing fewer claims and cutting repetition and stock phrases instead.

## Patterns to Fix

Apply these eight rules when drafting or revising prose for human readers (adapted from Clark, Martin, & Mahowald, 2026, and related studies of reading and of LLM writing).

### 1. Pair inanimate subjects with literal verbs

Readers use animacy as a cue to parse clauses. When a function, file, policy, concept, or pronoun (`it`, `this`) takes a verb that normally needs a person, such as `swallows`, `bites`, `promises`, `forgets`, `hopes`, `misunderstands`, or `eats`, the reader has to stop and work out what the sentence means.

- Use a literal verb that fits a non-living subject (`returns`, `skips`, `states`, `omits`, `causes`, `fails when`), or make a person, team, or user the subject.
- Keep conventional technical uses, such as a function that `expects` or `accepts` a string, or a test that `checks` a value. Fix figurative uses, such as a docstring that `promises` or a bug that `bites`.
- Example — dense: "`is_file()` swallows that error and returns `False`, even though the docstring promises it won't."
- Example — clear: "`is_file()` handles that error by returning `False`, even though the docstring specifies that it raises an exception."
- Example — dense: "The time objection misunderstands how community service actually works."
- Example — clear: "Critics who raise the time objection misunderstand how community service actually works."

### 2. Spell out the relations hidden in noun stacks and nominalizations

A noun stack (`dotfile backup path handling`) and a nominalization (`validation of the configuration occurs`) both leave the reader to guess how the words relate: who does what, to what, and when. Instruction-tuned models use nominalizations at 1.5 to 2 times the human rate.

- Unpack any stack of three or more nouns, and any new two-noun compound whose meaning the reader must guess (`dictionary penalty`), with a verb, an `-ing` phrase, or a preposition (`for`, `in`, `during`, `about`). Prefer verbal phrasing (`validating user input during signup`) over `of` chains (`validation of input of users during signup`).
- Turn a nominalization back into a verb: "Validation of the configuration by the loader occurs during initialization" becomes "The loader validates the configuration during initialization." When the draft does not say who acts, use a passive instead: "The configuration is validated at startup."
- Keep established terms intact, even long ones: keep `database timeouts`, `failed login attempts`, and `unit test suite` rather than rewriting them as `timeouts from the database` or `failed attempts at login`. Keep fixed proper names too.
- Example — dense: "Fixed absolute dotfile backup path handling and split long error-message string literals."
- Example — clear: "Fixed how absolute paths are handled when backing up dotfiles, and split long string literals used for error messages."
- Example — dense: "Policy 1's class-time shutdown requirement directly addresses distraction."
- Example — clear: "Policy 1's requirement to shut down phones during class directly addresses distraction."

### 3. Replace ad-hoc denominal verbs with plain verbs

Turning a noun into a verb saves a word or two, but it forces the reader to resolve part-of-speech ambiguity. Common examples in AI text include `footnote it`, `calendar it`, `cushion price spikes`, `mask that inconsistency`, `mirror real-world challenges`, and `pool judgments`.

- Use a plain, unambiguous verb—or a short verb phrase—instead of converting a noun into a verb.
- Keep a noun-derived verb only when it is the standard action verb in that domain, such as `stage` in Git or `cache` in systems work.
- Example — dense: "Footnote that caveat, and calendar a review before the fallback masks the inconsistency."
- Example — clear: "Put that caveat in a footnote, and schedule a review before the fallback hides the inconsistency."
- Example — dense: "High inventory cushions price spikes, and pooling independent estimates mirrors real-world forecasting."
- Example — clear: "High inventory softens price spikes, and combining independent estimates resembles real-world forecasting."

### 4. Keep `that` and other signposts where a reader could misparse

Under length pressure, LLMs tend to drop optional words such as `that`, `who`, and `so that`, while human writers keep them when the words that follow are hard to predict. A missing signpost causes a misreading in a few specific places, so restore it there and leave it optional elsewhere:

- Object relative clauses whose subject is a full noun phrase: write `behavior that the old code never reached`, not `behavior the old code never reached`. Readers look back far more often when `that` is missing. When the clause's subject is a pronoun (`the policy you are considering`), the clause is easy to read and `that` is optional.
- Clauses after verbs that usually take a direct object, such as `found`, `knew`, `saw`, `noticed`, `forgot`, or `showed`, when the next noun could be read as that object: write `The audit found that the keys were stored in plaintext`. After `said`, `think`, `believe`, or `hope`, or before `I`, `he`, `she`, `we`, or `they` (`I think they fixed it`), `that` is optional.
- Past participles after a noun that could perform the action, because readers take the participle for the main verb: write `The reviewer who was assigned by the bot approved it`, not `The reviewer assigned by the bot approved it`. The short form is safe when the noun could not perform the action (`the policy drafted by the committee`).
- Use `so that` when `so` alone could read as "therefore". Keep plain `to` when the purpose is already clear instead of forcing `in order to`. In dative and genitive phrases (`gave a gift to his wife` vs. `gave his wife a gift`, `the roof of the old house` vs. `the old house's roof`), put the shorter phrase first.
- In main clauses, prefer active voice when either participant could perform the action ("After failover, the replica replaced the primary"). Keep passives whose actor is obvious or unimportant ("Logs are rotated nightly").
- When an object relative clause sits inside an already complex sentence, rewrite it in direct active order, passive order, or two short clauses.
- Example — dense: "The remaining tests check behavior the old code never reached; the unclosed-tag error is the papercut people feel day-to-day."
- Example — clear: "The remaining tests check behavior that the old code never reached. The unclosed-tag error is the everyday annoyance that people run into most."
- Example — dense: "They knew the answer was wrong and spoke slowly so everyone could follow the policy the committee drafted."
- Example — clear: "They knew that the answer was wrong and spoke slowly so that everyone could follow the policy drafted by the committee."

### 5. Keep subjects close to their verbs, and move embedded clauses out

Human working memory fades across intervening words. A clause wedged between a subject and its verb costs readers more than a prepositional phrase of the same length, and in tests on legal contracts, these center-embedded clauses hurt recall more than rare words did.

- Place each main verb close to its subject, and keep each verb close to its object.
- Move a clause that sits between a subject and its verb into its own sentence. Move parenthetical lists, conditions, and secondary clauses to the end of the sentence or into a second sentence.
- Put what the reader already knows first, and put new or long material last.
- Example — dense: "The migration, which the deploy script runs before restarting workers when it detects a schema change, can lock the `users` table."
- Example — clear: "When the deploy script detects a schema change, it runs the migration before restarting workers. That migration can lock the `users` table."
- Example — dense: "All five expression shapes — attribute access, subscript, calls, nested calls, string literals — leave `current` on `NAME('b')`."
- Example — clear: "All five expression shapes leave `current` on `NAME('b')`: attribute access, subscript, calls, nested calls, and string literals."
- Example — dense: "Has the building had water, mold, structural, or insurance claims?"
- Example — clear: "Has the building had any claims for water damage, mold, or structural problems, or any other insurance claims?"

### 6. Use common words and conventional word pairs

Long and rare words take longer to read, and unfamiliar word pairs (`idempotent config reinstalls`, `a gear trap`, `reader-patience budget`) slow readers further. LLMs drift toward both, and toward a set of stock words that readers recognize as AI filler.

- Choose the common word when it says the same thing: `use`, not `utilize`; `help`, not `facilitate`; `then`, not `subsequently`.
- Treat stock words such as `delve`, `underscore`, `showcase`, `crucial`, `pivotal`, `robust`, `seamless`, `comprehensive`, `nuanced`, and `a sense of` as placeholders: replace each with the specific fact it stands for, or delete it. Keep them in their technical senses, such as `robust standard errors`.
- Express one new technical or abstract idea per clause, in ordinary and predictable phrasing. Favor conventional word pairings over coinages and telegraphic summaries.
- Example — dense: "The most substantive unfixed item is the existing xfailed lazy-intermediate `Lookup` behavior, alongside idempotent config reinstalls."
- Example — clear: "The biggest remaining issue is the lazy-intermediate `Lookup` behavior, which already has an `xfail` test. We also added tests to make sure that reinstalling the config is idempotent."
- Example — dense: "This PR delves into the caching layer, underscoring the crucial role of seamlessly invalidating a user's cached pages when that user's permissions change."
- Example — clear: "This PR clears a user's cached pages when that user's permissions change."

### 7. Use one name for each thing, and make references obvious

Readers take a new word to mean a new thing, so calling one concept a `job`, a `task`, and an `item` makes them wonder whether there are three. Revising a text to use consistent terms and explicit links between sentences improves how much readers remember.

- Pick one term for each concept and repeat it.
- Use `it` or `they` for the thing that the previous sentence was mainly about. Repeat the name, or write `this` plus a noun (`this timeout`), when the topic shifts or when two things could match the pronoun.
- Example — dense: "The worker pulls jobs from the queue. Each task is retried three times; failed items go to the dead-letter store."
- Example — clear: "The worker pulls jobs from the queue. Each job is retried three times, and failed jobs go to the dead-letter store."
- Example — dense: "The handler calls the client, which times out after five seconds. This is why the test hangs."
- Example — clear: "The handler calls the client, which times out after five seconds. This timeout is why the test hangs."

### 8. Drop reflexive contrasts and stock structures

LLMs attach a rejected alternative to claims that need none (`not X, but Y`, `X rather than Y`, `it's not just X, it's Y`), and some LLM revision passes add more of them. Readers find some of these contrasts annoying, especially when the rejected option is one that nobody holds. Lists of exactly three, hedges that only soften the tone, restated points, and upbeat closing summaries also read as filler.

- Keep a contrast only when the reader is likely to believe the rejected option: it was the old behavior, a common mistake, or an option that someone proposed. Otherwise, state the claim alone.
- List as many items as there are. Keep every hedge that marks a real uncertainty, and state its cause when the draft gives one; delete phrases such as `it's worth noting` or `importantly` that only soften or inflate the tone. End on the last fact or the remaining risk instead of a summary.
- Example — dense: "This isn't just a bug fix — it's a rethink of the retry loop: each attempt now waits twice as long as the one before."
- Example — clear: "This change makes each retry wait twice as long as the one before."
- Example — contrast worth keeping: "The test fails because it reads the system clock instead of the mocked clock."
- Example — dense: "Overall, the new queue is robust, scalable, and maintainable. It's worth noting that results may vary, since we only load-tested it up to 500 jobs per second."
- Example — clear: "We have load-tested the new queue only up to 500 jobs per second."

## Workflow

1. Draft for technical accuracy first, with only the claims the reader needs; when the reply must be short, cut claims here. Keep exact code symbols, API names, numbers, and domain terms intact.
2. Once the content is final, revise in a separate pass. Check each sentence against the eight patterns above by name. Asking whether the text "reads better" misses them: LLM judges favor longer text, human raters slightly prefer text full of stock words, and lowering a readability-formula score does not improve comprehension. In a multi-turn conversation, run this pass on every reply, because these patterns showed up more in multi-turn chat and coding than in single essays.
3. Fix each problem by restructuring the sentence, using a plain word, stating the specific fact, or deleting the phrase. Take every fact, actor, and condition from the draft or its context; when a fix would need one that you do not know, delete the phrase, keep the hedge, or use a passive without an actor. Add only the signposts and plain verbs that a fix needs, not filler, and do not replace a stock word or cliché with another one.
4. Compare the revision with the draft. Every claim, number, caveat, and limitation that the draft kept must survive with the same specificity, except the stock praise, summaries, and contrasts that rules 6 and 8 remove. The revision must add no new claims. Leave quoted text, error messages, and fixed proper names untouched.

## Common Excuses That Do Not Hold

- "Cutting `that` and stacking nouns makes the writing tighter and punchier." Saving one token shifts parsing work onto the reader. Remove unnecessary claims or repetition instead of removing syntactic cues.
- "The user asked for short answers." Choose fewer claims, and cut repetition and stock phrases. Dropping signposts or switching to rarer words saves a few words but makes each remaining word harder to read.
- "Verbs like `swallows`, `bites`, `promises`, or `masks` sound natural in technical writing." They violate animacy and part-of-speech cues on first pass and accumulate into dense jargon across multi-turn conversations.
- "Technical precision requires noun chains like `dotfile backup path handling`." You keep every technical detail when you use prepositions and short clauses, and you remove ambiguity about how the terms group together.
- "Repeating the same term sounds clumsy, so vary it." Readers take a new term to mean a new thing; repeating the term is how they know it is the same one.
