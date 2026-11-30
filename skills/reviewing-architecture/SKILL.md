---
name: reviewing-architecture
description: "Runs a read-only, principal-engineer architecture review using parallel architectural lenses (boundaries, testability, complexity, cohesion, abstraction), deduplicating by root cause, ranking fixes by leverage, adversarially verifying and enriching each finding against code, and writing an ASD-STE100 Markdown report plus JSON sidecar for task breakdown. Use when asked for an architecture review, codebase design audit, structural refactor plan, or high-leverage technical debt review, including fast, smart, or max depth or delta comparisons against a prior review. Not for style or lint passes, PR diff code review, or general correctness bug hunts."
---

# Reviewing Architecture

Run a read-only, principal-engineer architecture review that fans out across distinct architectural lenses, deduplicates by root cause, verifies and enriches every finding against the actual code, and writes a Markdown review artifact plus a JSON sidecar formatted for downstream task breakdown (`/create-tasks`, `/bd-breakdown`).

## Inputs and Modes

Infer these parameters from the user's request and use the defaults for any that are omitted:

- `mode`: `fast`, `smart` (default), or `max`. `fast` runs 3 combined lenses; `smart` runs 5 separate lenses; `max` runs 5 separate lenses plus a bounded completeness-critic and gap-finder round.
- `scope`: directories or files to review. Default: the entire repository, starting from entry points and high-traffic modules.
- `focus`: optional free-text emphasis, such as "the API layer" or "session lifecycle". Default: none.
- `out`: Markdown artifact path. Default: `docs/architecture-review.md`. The JSON sidecar sits next to it with `.json` replacing `.md` (default: `docs/architecture-review.json`).
- `prior`: optional path to a previous review artifact (`.md` or `.json`). When set, findings are tagged `new` or `known` and the report adds a `## Since last review` delta section.

## Review Doctrine

Apply this doctrine across every phase and copy it into every subagent brief:

- **Focus**: high-leverage design improvements with maximum long-term payoff per hour invested. Prefer functional patterns (pure functions, explicit data flow, composition) unless the code clearly benefits from object-oriented design.
- **Not a bug hunt or lint pass**: flag correctness issues only when they block architectural change or reveal systemic design flaws.
- **Read-only inspection**: NEVER modify, create, or delete repository source files. Only write the final Markdown and JSON review artifacts in Phase 6.
- **Evidence-based and specific**: cite only code you actually inspected, anchored to concrete files, modules, and tight line ranges. Quote 3 lines or fewer. If evidence is partial, lower confidence and state what is missing.
- **Incremental fixes**: propose refactors that can land in steps; never propose "rewrite it all".
- **Out of scope (do not report)**: style or formatting, minor naming, missing docs (unless they block understanding), appropriately inlined single-use code, test-coverage gaps (unless they prove untestable design), performance micro-optimizations without measured impact, and dead-code or hygiene cleanup.
- **Severity**: `Critical` (architecture causes production risk or data-integrity issues; use sparingly), `High` (architectural debt blocking feature velocity or safe change), `Medium` (design friction slowing change without blocking), `Low` (limited-ROI improvement).
- **Category**: choose exactly one per finding naming the ROOT of the problem, not the symptom: `Boundaries`, `Testability`, `Complexity`, `Duplication`, `Cohesion`, `Abstraction`, or `Crosscutting` (use `Crosscutting` only for a systemic problem genuinely spanning several categories with no single home).
- **Type**: `task` (default for architectural refactors), `bug` (only when behavior is broken), or `chore` (structural cleanup).

### Artifact Language (ASD-STE100)

Write all generated artifact prose (method notes, finding descriptions, fixes, acceptance criteria, test plans, non-goals, agent notes, and summary) in ASD-STE100 Simplified Technical English:

- Use short, declarative sentences and active voice.
- Give one instruction or condition in each sentence.
- Use approved ASD-STE100 words when possible.
- Keep code identifiers, file paths, command names, API names, and exact quotations unchanged.
- If a necessary technical term is not approved terminology, define it at its first use.
- Check every prose field for compliance before rendering the final artifacts.

## Architectural Lenses

`smart` and `max` run all five lenses in parallel. `fast` combines them into three lenses (`boundaries`, `complexity-cohesion`, `testability-abstraction`).

- **`boundaries` — Boundaries & dependency direction**: circular dependencies across layers or wrong-way dependencies; UI/API/CLI code reaching into persistence or infrastructure details; domain logic scattered across `utils/` or unrelated modules; configuration scattered across multiple locations; tight coupling to external services that makes core logic hard to test. To claim a boundary violation, you MUST identify BOTH sides of the boundary.
- **`testability` — Testability & change isolation**: hidden global state, time, randomness, or I/O buried in core logic; heavy constructors or framework setup required just to test logic; coupling that makes unit tests impossible without integration scaffolding; dependencies taken implicitly via globals or singletons instead of passed explicitly.
- **`complexity` — Complexity & duplication hotspots**: functions with complex branching or deep nesting (target cyclomatic complexity >= 15 or length >= 80 lines); copy-pasted logic across modules that should be shared; one-off helpers duplicated across files. Validate reachability: skip dead code and flag hotspots only on real execution paths.
- **`cohesion` — Size & cohesion**: files that mix I/O, business rules, and formatting (target: flag files > 500 LOC); god files or classes with too many responsibilities; classes that are only bags of functions (prefer a module of pure functions). For any oversized core-path file, either flag it or explicitly justify why it is cohesive enough to keep.
- **`abstraction` — Abstraction fitness**: over-abstracted layers adding indirection without value (YAGNI); under-abstracted logic where similar flows diverge unnecessarily; leaky abstractions forcing callers to know internal details.

## Pipeline

Subagents do not see this skill or your conversation. Include the Review Doctrine, Artifact Language rules, `scope`, optional `focus`, and the phase's instructions and required JSON fields in every subagent brief. If your environment has no subagent tool, execute each lens and verification pass sequentially with the same discipline.

### Phase 1: Map (Scout)

Run one read-only scout subagent to build the system map once so finders do not repeat discovery. Do not report findings in this phase.

- **Measure, do not estimate**: check which analysis tools are already installed (`command -v ...`) and run only what exists against `scope` (read-only commands only): `tokei` or `cloc` (fallback: `wc -l` over source files) for LOC per file; `lizard` (fallback: `rg` heuristics) for function length and cyclomatic complexity; `jscpd` for duplication; `grimp` (Python), `madge` (JS/TS), `cargo-modules` or `cargo tree` (Rust), or `go list` (Go) for dependency cycles. NEVER install missing tools; record missing tools under `assumptions`.
- Return a structured system map with five fields: `entryPoints` (mains, CLI commands, HTTP handlers, composition roots), `coreModules` (`[{name, path, responsibility}]`), `dataFlows` (`origin -> transport -> consumption`), `hotspots` (top ~5 files by measured LOC and top ~5 functions by measured complexity/length, calling out any file > 500 LOC or function > 80 lines with measured numbers and the tool used, or stating explicitly if estimated), and `assumptions`.

### Phase 2: Find (Parallel Lensed Finders)

Launch one read-only finder subagent per lens in parallel. Pass the system map, `scope`, `focus`, Review Doctrine, Artifact Language rules, and that lens's checklist. Tell each finder to explore directly if the scout map is incomplete for its lens.

Enforce this flagging bar in every finder brief:

- The issue meaningfully impacts maintainability, scalability, or systemic correctness, is discrete and actionable, and its fix provides leverage across multiple areas.
- Report one finding per distinct problem with tight line ranges (use multiple small anchors for cross-cutting issues). Put all file/line anchors in `files`, not in prose fields.
- Before marking `High` or `Critical`, confirm the code is reachable on a meaningful path and the coupling or duplication is not intentional.
- Returning an empty `findings` list is a strong claim asserting the finder inspected the relevant hotspots and core modules and found nothing high-leverage — never return empty to avoid work.
- Required fields per raw finding: `title`, `severity`, `category`, `type`, `files` (`[{path, lines}]`), `whatsWrong` (1 sentence), `whyItMatters` (1–2 sentences), `fix` (1–3 sentences, concrete), `confidence` (`0..1`), and `sourceLens` (the lens key).

### Phase 3: Merge

If Phase 2 produced 0 raw findings, skip deduplication; still run Phase 4 in `max` mode and still spot-check `prior` findings against the code when `prior` is set. If 0 findings remain after those checks, skip Phase 5 and go directly to Phase 6 to render the empty-findings artifact.

Otherwise, reconcile all raw findings together in one pass (brief read-only code checks allowed only to resolve conflicts):

1. **Deduplicate by root cause, not file overlap**: merge findings describing the same root problem across lenses or wording (for example, "duplicated retry logic in `http.js`/`queue.js`" + "copy-pasted backoff across `http.js` and `queue.js`"), and keep distinct roots in the same file separate (for example, "`server.js` mixes I/O and business rules" [`Cohesion`] vs "`server.js` routing reaches into the DB layer" [`Boundaries`]). Take prose from the best-evidenced, tightest-anchored member and take the union of unique `files` anchors across merged members.
2. **Aggregate evidence**: raise `confidence` when multiple lenses independently surface the same issue, and record every contributing lens in `sourceLenses`. Calibrate `severity`, pick one root `category`, and rewrite `title` if needed to name the root cause.
3. **Assign stable IDs without capping**: assign `F1`, `F2`, ... in descending severity order (`Critical` first). NEVER cap or truncate the list — keep every distinct root cause that survives deduplication.
4. **Leverage edges (`unlocks`)**: list IDs of other findings that become substantially easier or only possible after this finding is fixed (for example, splitting a god file unlocks boundary and testability fixes inside it). Leave empty when no real dependency exists; do not invent edges.
5. **Start here (`startHere`)**: pick the 3–5 findings a principal engineer would fix first, ordered by leverage (what each unlocks and how much future change it de-risks), not raw severity alone. A `Medium` god-file split that unlocks four other fixes beats an isolated `High`. Give one sentence per item naming what it unblocks.
6. **Prior review delta (only when `prior` is set)**: read the prior artifact (prefer its `.json` sidecar if present, else the `.md` file). Set `priorStatus` to `"known"` if the same root cause appears in the prior artifact regardless of wording, or `"new"` otherwise. For prior findings absent from current raw findings, spot-check the cited code before adding their titles to `resolvedFromPrior` — if the root cause still exists in the code, keep it as a `"known"` finding instead of declaring it resolved.

### Phase 4: Cover (`max` Mode Only)

Run one bounded completeness pass in `max` mode:

1. Launch a read-only completeness critic subagent with the system map and merged finding summaries (`id`, `title`, `category`, file paths). Have it check hotspots with no findings, core modules on main data flows absent from all findings, and conspicuously empty doctrine categories. The critic glances at each candidate area first and returns at most 3 gaps (`[{area, whySuspicious, suggestedLens}]`), or an empty list if coverage is complete.
2. If gaps are returned, launch one targeted read-only gap-finder subagent investigating ONLY those areas under the same flagging bar (clean areas return nothing). Tag any resulting findings with `sourceLens: "gaps"` and re-merge them into the Phase 3 list, updating `unlocks`, `startHere`, and `resolvedFromPrior` if needed.

### Phase 5: Verify and Enrich (Parallel Adversarial Verifiers)

Launch read-only verifier subagents in parallel to check every merged finding against the cited files and line ranges, and to enrich survivors. Use one finding per subagent when there are 8 or fewer findings; for larger sets, batch 2–4 findings per subagent so every cited range is still inspected closely.

Each verifier has two jobs:

1. **Verify** three angles directly against the cited code: correctness (does the code match the claim?), severity (is the level justified?), and reproducibility (is there a concrete scenario where this causes harm, or is it purely speculative?). Set `isReal: false` ONLY if the finding is incorrect, unsupported, wrong location, or purely speculative. An overstated severity level is NOT grounds to refute — keep `isReal: true` and set `calibratedSeverity`. Set `lineRefsAccurate: false` if any cited range is off and put the corrected location in `agentNotes`.
2. **Enrich** every real finding (`isReal: true`) using real symbols, files, and test commands from the code just read:
   - `refinedFix`: 2–4 sentences sharpening the fix; if the proposed fix misses a caller, hidden coupling, or duplicate copy, state what works instead.
   - `acceptanceCriteria`: 1–3 checkable, observable outcomes true after the fix lands (for example, "`api/router.ts` no longer imports `db/pool.ts`" or "`parse_order` takes a config struct and all call sites are updated"). Avoid gameable proxy metrics such as LOC limits or test counts.
   - `testPlan`: 1–2 bullets naming concrete commands or tests to run or write, referencing the repository's actual test setup.
   - `nonGoals`: 1–2 bullets fencing off adjacent work that must not be pulled into this fix.
   - `agentNotes`: gotchas for an implementing agent (hidden couplings, ordering constraints, corrected line refs), or `null` if none.

Drop refuted findings and apply `calibratedSeverity` from each verdict. When `prior` is set and a `priorStatus: "known"` finding is refuted because the underlying issue no longer exists in code, add its title to `resolvedFromPrior`.

### Phase 6: Write and Summarize

Always generate both the Markdown report and JSON sidecar with `scripts/render_review.py` instead of writing them by hand. The script validates fields and enums, prunes refuted IDs from `startHere` and `unlocks`, sorts findings by severity, verifies Markdown and JSON finding counts match, and creates parent directories.

Run `python3 <skill-dir>/scripts/render_review.py --help` if you need the full input JSON schema. Pipe the assembled JSON payload on stdin (or pass `--input <path>`):

```bash
python3 <skill-dir>/scripts/render_review.py --out docs/architecture-review.md <<'EOF'
{ ... }
EOF
```

Use `--validate-only` to check the payload before writing. If you wrote a temporary payload file, remove it after rendering succeeds.

End with a 2–4 sentence strategic summary in ASD-STE100 Simplified Technical English naming the artifact paths, severity counts, and the main architectural patterns, bottlenecks, or risks.

## Render Payload Example

```json
{
  "mode": "smart",
  "artifact": "docs/architecture-review.md",
  "scope": "src/",
  "focus": null,
  "prior": null,
  "map": {
    "entryPoints": ["src/index.ts"],
    "coreModules": [{"name": "server", "path": "src/server.ts", "responsibility": "HTTP routing and handlers"}],
    "dataFlows": ["HTTP request -> router -> domain -> store"],
    "hotspots": [{"path": "src/server.ts", "loc": 680, "kind": "file", "note": "680 LOC, per wc -l"}],
    "assumptions": ["lizard not installed; function lengths checked with rg"]
  },
  "startHere": [{"id": "F1", "why": "Splits src/server.ts, which unblocks boundary cleanup in F2."}],
  "resolvedFromPrior": [],
  "findings": [
    {
      "id": "F1",
      "title": "src/server.ts mixes HTTP transport, domain rules, and SQL queries",
      "severity": "High",
      "category": "Cohesion",
      "type": "task",
      "files": [{"path": "src/server.ts", "lines": "1-680"}],
      "whatsWrong": "src/server.ts combines route parsing, pricing rules, and raw SQL queries in one 680-line module.",
      "whyItMatters": "Changes to pricing rules require loading the HTTP server and database pool. This slows unit tests and raises regression risk.",
      "fix": "Extract pure pricing functions into src/pricing.ts and SQL access into src/store.ts.",
      "refinedFix": "Move calculateTotal and discount rules (lines 210-345) into a pure src/pricing.ts module, and move query builders (lines 410-590) into src/store.ts. Keep src/server.ts limited to request decoding, calling pricing, and writing responses.",
      "sourceLenses": ["cohesion", "boundaries"],
      "confidence": 0.9,
      "unlocks": ["F2"],
      "priorStatus": null,
      "lineRefsAccurate": true,
      "acceptanceCriteria": [
        "src/pricing.ts has zero imports from HTTP or database modules.",
        "src/server.ts delegates all SQL queries to src/store.ts."
      ],
      "testPlan": ["Run `npm test` and add pure unit tests for src/pricing.ts without starting the server."],
      "nonGoals": ["Do not change HTTP route paths or response payload schemas."],
      "agentNotes": "Route handler at line 488 reads process.env.TAX_RATE directly; pass tax rate as a parameter."
    },
    {
      "id": "F2",
      "title": "Route handlers read process.env directly during request pricing",
      "severity": "Medium",
      "category": "Testability",
      "type": "task",
      "files": [{"path": "src/server.ts", "lines": "480-510"}],
      "whatsWrong": "Request handlers read process.env.TAX_RATE inline instead of receiving configuration at startup.",
      "whyItMatters": "Tests must mutate global environment variables and cannot run pricing cases in parallel.",
      "fix": "Load configuration once in src/index.ts and inject it into the pricing module.",
      "refinedFix": "Parse TAX_RATE in src/index.ts into an immutable Config object and pass taxRate explicitly to calculateTotal.",
      "sourceLenses": ["testability"],
      "confidence": 0.85,
      "unlocks": [],
      "priorStatus": null,
      "lineRefsAccurate": true,
      "acceptanceCriteria": ["src/pricing.ts and request handlers contain zero process.env reads."],
      "testPlan": ["Run `npm test` with parallel test execution enabled."],
      "nonGoals": ["Do not redesign the configuration file format."],
      "agentNotes": null
    }
  ]
}
```

## Gotchas

- **Hand-writing Markdown and JSON drops findings**: large finding lists truncate or drift between `.md` and `.json`. Always write both via `scripts/render_review.py`.
- **Truncating to round numbers**: stopping at 20 or 25 findings hides valid architectural debt. Keep every distinct root cause that survives merge and verification.
- **Merging by file overlap**: two findings in the same file often have different root causes (such as `Cohesion` vs `Boundaries`). Merge only when the root cause is the same.
- **Refuting for overstated severity**: a real issue rated one tier too high stays `isReal: true` with a lower `calibratedSeverity`.
- **Declaring prior findings resolved without checking code**: finders can miss an existing issue. Spot-check the cited files before adding any item to `resolvedFromPrior`.
- **Skipping measurement tools or installing packages**: run whatever is already on `PATH` (`tokei`, `cloc`, `wc -l`, `lizard`, `jscpd`, `grimp`, `madge`, `cargo-modules`, `go list`) and log missing tools in `assumptions`. Never install tools during a read-only review.
- **Omitting doctrine or ASD-STE100 from subagent briefs**: subagents start without this skill, so briefings that leave out the doctrine or language rules produce style nits and non-compliant prose.
