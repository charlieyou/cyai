Question every single abstraction in this codebase and ruthlessly cut production lines and branches by 2-4x. End with extreme simplicity: strictly typed code, discriminated unions, one representation of each fact, and one implementation of each algorithm. If I name a path or subsystem with this prompt, that is the scope; otherwise it is the whole repo.

Start from raw material, not from the README, architecture docs, or an earlier summary: the source itself; the artifacts that actually ship and what is reachable in them from their real entry points; every consumer, including other repos; the build variants, feature flags, and stored or wire formats in use; `git log` and `git blame` on each abstraction, so you know what it was for before you remove it; and production logs, metrics, or data where you have read access. Treat "no caller found" as evidence, not proof: inlining, conditional builds, runtime dispatch, reflection, and generated code all hide real use, and linked code may still never run.

Measure first. Pick or write one counter (`scc`, `tokei`, `lizard`, or a short script over the syntax tree) that reports production lines and branches per module, with tests, generated code, and vendored code separate. Record the baseline commit and use the same counter for every number you report. Rank modules by size, branches, and churn, run a clone detector, and work from the largest possible cut down.

Before editing a module, record what proves its behavior: outputs of the old code on real or recorded inputs, plus benchmarks for hot paths. Text that reaches users, models, logs that something parses, or storage is behavior too. If nothing covers the module, write characterization tests through its public interface first.

For each abstraction, name the callers that need it today and the complexity that would reappear in them if it were deleted. If the answer is none or little, delete it. Look for cuts in this order:
1. Features, options, formats, and compatibility paths that nobody uses.
2. Parallel copies of one algorithm, such as per-platform, per-type, or per-size variants.
3. Several representations of one fact, and the conversions between them.
4. Interfaces with one implementation, pass-through layers, wrappers, and settings no caller sets.
5. Impossible states: replace flag and optional-field combinations with discriminated unions, parse once at the boundary, and delete the checks this makes redundant inside.
6. Branches that a better data structure, a table, or a simpler rule removes.
Tidying individual functions comes last, because it barely moves the numbers.

Turn on the strictest compiler or type-checker settings each language here offers, then look up the current lint rules aimed at AI-written code for those languages. Read the rules, trial them on this repo, and adopt the ones that catch real problems here: escape hatches from the type system, non-exhaustive matches, needless fallbacks and defensive checks, swallowed errors, dead code, and excess complexity. Skip rules that are mostly false positives or conflict with the repo's own guidance, and say which. Wire the adopted rules into the project's normal check command and CI. Never let autofix change behavior or tests unreviewed. This step guards the result; it does not count as the simplification.

Some cuts are my decision: dropping a feature someone may use, breaking a public API, or abandoning a stored format. Collect them early into one list with the evidence of use, the lines and branches each would save, and your recommendation. Ask me once, and keep working on everything that does not depend on the answer.

Work in small batches that each leave the repo working. If the scope splits into independent parts, run them in parallel with separate file ownership, and give shared helpers one owner so that workers do not each invent their own. Run the combined checks early, not only at the end.

The result is right when evidence other than your opinion or mine says so: old and new code give identical output on the same recorded inputs and seeds; deliberate mutations of the rewritten code make the tests fail; benchmarks on hot paths are no slower beyond noise; every known consumer builds and passes its own tests against the new code; and the counter shows the drop from the baseline commit. When you delete an old copy that served as the check on another, replace it with an independent one. Do not count packed lines, code moved elsewhere, or deleted tests of behavior you kept.

2-4x is the target, not permission to break things or to inflate the numbers. If a module cannot reach it without dropping features, say so and name what the remaining lines pay for.

Report: production lines and branches before and after, per module and in total; the abstractions you removed and the ones you kept, with the reason for each large one you kept; every behavior or performance change; the decisions waiting for me; and anything you could not verify.
