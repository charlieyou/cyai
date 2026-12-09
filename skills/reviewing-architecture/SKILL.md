---
name: reviewing-architecture
description: "Runs a read-only architecture review aligned with A Philosophy of Software Design (deep modules, narrow interfaces, information hiding) and deslop-please. Use for codebase design audits, structural refactor plans, technical debt reviews (fast, smart, or max depth), or delta reviews against a prior report. Not for PR diff reviews, style or lint passes, single-bug hunts, or interactive HTML deepening (use improve-codebase-architecture)."
---

# Reviewing Architecture

Run a read-only architecture review grounded in John Ousterhout's *A Philosophy of Software Design* and aligned with `deslop-please`. Fan out across orthogonal lenses, deduplicate by root cause, adversarially verify every finding against code, callers, invariants, and linter rules, and write one structured Markdown report.

## Inputs and Modes

Infer omitted parameters from defaults:

- `mode`: `fast` (2 combined lenses), `smart` (default; 4 orthogonal lenses), or `max` (4 lenses plus one completeness-critic and gap-finder round).
- `scope`: directories, crates, or packages to review. Default: entire repository, weighted toward active churn and core data flows.
- `focus`: optional emphasis such as "the API layer" or "GPU planning". Default: none.
- `out`: Markdown report path. Default: `docs/architecture-review.md`.
- `prior`: optional path to a prior report (`.md`, or legacy `.json`). Tags findings `(new)` or `(known)` and adds `## Since last review`.

## Review Doctrine

Apply across every phase and include in every subagent brief:

- **Deep modules over small files**: complexity comes from dependencies and obscurity and shows up as `change-amplification` (one change edits many places), `cognitive-load` (too many parts or rules to hold in mind), or `unknown-unknowns` (unclear what must change or which invariant holds). Judge by these symptoms, NEVER by arbitrary line limits. Keep long cohesive modules (parsers, lookup tables, hot numeric/GPU kernels) together.
- **Better together vs. better apart**: keep code together when pieces share information, invariants, or control flow (avoid conjoined splits). Split only when each side hides distinct complexity behind a narrow interface.
- **Delete or consolidate before splitting**: run the deletion test first — if a legacy branch, unused export, or pass-through layer has no real callers or removes complexity when deleted, propose deleting it (`Type: chore`). Next check consolidation: merge shallow or temporally split modules leaking the same format or state into one deep module.
- **Design It Twice on major seams**: for every `Critical` or `High` boundary or interface redesign, compare at least one structurally distinct alternative (collapsing vs. extracting, pure functional core vs. port adapter) and record why the chosen fix wins on depth and locality.
- **Read-only inspection**: NEVER modify source files, install missing tools, or run mutating `deslop-please` flags (`--update-allow`, `--prune-allow`, `--write-ir`). Write only the final report in Phase 6.
- **Evidence, incrementality, clarity**: cite only inspected code with verified `path:start-end` ranges (quote <=3 lines); propose incremental steps, never full rewrites; write short active sentences with literal verbs and exact identifiers (do not expand standard acronyms like `API`, `DTO`, `SQL`, `FFI`).
- **Out of scope**: formatting, minor naming, missing docs (unless hiding an architectural invariant), single-use inlined code, flat wire/config DTO or CLI-derive field counts, raw single-item `deslop-please` lints with no broader root cause, unmeasured micro-optimizations, and test-coverage gaps unrelated to untestable design.
- **Severity**: `Critical` (active production risk, data corruption, or isolation failure; rare), `High` (systemic complexity blocking safe change), `Medium` (design friction slowing change), `Low` (real, bounded improvement).
- **Category** (single ROOT cause): `Boundaries`, `Depth`, `Encapsulation`, `Complexity`, `Duplication`, `Testability`, or `Crosscutting` (only when genuinely spanning categories).
- **Type**: `task` (refactor), `bug` (broken behavior), or `chore` (deletion or structural cleanup).

## `deslop-please` Alignment

Apply on every run, even where `deslop-please` is absent. Two variants exist: the Rust workspace linter (`charlieyou/deslop-please`: 33 lints, `deslop-please.toml`, ratcheting `<= N` ceilings, `--strict-allow`) and the multi-language tree-sitter IR linter (`deterministic-machines/deslop-please`: 7 core lints including `time-in-test`, no `deslop-please.toml` or `--strict-allow`).

- **Input, not echo**: read `deslop-please.toml` and `.deslop-please.allow` when present and run read-only checks if installed. Synthesize violation clusters or high-ceiling allowlist groups into holistic first-principles redesigns instead of echoing individual lints.
- **Honor settled policy**: treat `layers` (strictly downward: same-layer and upward deps fail), `[kernel]` hot-codegen paths, `opt-in` lints, and `consumers` (external callers) as ground truth. Reopen a `.deslop-please.allow` `# <reason>` or ADR (`docs/adr/`) only with concrete new evidence (bugs, drift, high churn, or retiring a whole cluster) and cite the entry.
- **Fix-safety invariant**: NEVER propose a fix that introduces or worsens any lint below. Check `deslop-please.toml` for repo overrides and opt-in relaxations.
- **Lint map (defaults; opt-in relaxations off unless set in `deslop-please.toml`)**:
  - *Graph*: `module-cycle` (sibling cycles); `tangle` (circular item refs across >1 module or >7 items in one module — moving `impl` blocks or lifting to a parent file does not break it); `high-fan-out` (>15 sibling/foreign modules) and `god-hub` (fan-in and fan-out >=10, folded under `fold-god-hub`); `layer-violation` (same-layer or upward crate dep); `unused-dep`.
  - *Encapsulation*: `field-leak` (outsiders mutating/borrowing/indexing/calling methods on fields of a stateful struct; value copies and plain-data reads pass; `plain-data`/`home-module` opt-in); `shared-mutable-bag` (non-guarding struct mutated from >=2 outside modules; `owned-locals`/`deserialized-records` opt-in); `shallow-module` (crate or parent with child modules exposing >7 working functions while hiding <= what it shows, with a list >7 — splitting a flat file into submodules activates it immediately); `scattered-impl` (inherent `impl`s in >=2 modules with >=1 outside home subtree, or >7 total modules incl. home); `feature-envy` (method using >=5 members of one foreign type, >2x own); `pass-through` (redundant public accessor, forwarder not hiding a private/narrower field or crossing `unsafe`, or unrestricted glob re-export of external/non-child/already-`pub` module; private-child `mod parts; pub use parts::*;` passes); `reexport-sprawl` (>15 `pub use`/`pub(...) use` declarations in one module plus restricted glob re-exports); opt-in `rename-getter` (zero-arg read-only getter adding no hiding, or any private-field getter under `all-private-fields`), `one-use-args` (single-caller param struct), `inner-split` (`run` calling single-caller private `run_inner`), `redundant-reexport` (`pub use` alias of an already-public crate path).
  - *Size (triage cues ONLY)*: `wide-type` (>15 working functions shown to outsiders, incl. same-module free functions taking that type as first param); `wide-module` (>15 exposed leaf free functions); `wide-struct` (>15 non-marker fields; `Serialize`/`Deserialize` exempt by default; `clap-derives`/`passive-records` opt-in); `wide-enum` (>25 variants; `clap-derives` opt-in); `long-function` (>150 code lines or >30 branches; `[kernel]` overrides `most-lines`, NOT 30 branches); `wide-signature` (>7 params; opt-in `single-call-site` spares non-`pub` functions with 1 non-recursive call site); `positional-trap` (>=2 `bool`s, >=4 consecutive params of one exact primitive type, or opt-in `same-type-run`); `wide-directory` (>15 entries; fork skips `mod.rs` and skips test-only entries only when production code shares the dir; upstream counts all entries); `long-file` (>2,000 total lines incl. comments/tests by default; `[kernel]` overrides `most-file-lines`; `skip-test-modules`/`skip-generated` opt-in in fork).
  - *Surface*: `unused-pub` (`pub` item in private crate with zero production AND zero test callers); `test-only-pub` (visibility widened solely for tests; check `[test-only-pub]` and `test-features`); `over-public` (wider than callers need); `single-impl-trait` (private-crate trait with 0–1 total workspace impls incl. `#[cfg(test)]`; exempts foreign-type extension traits and cross-crate seams implemented by a higher crate).
  - *Hygiene & determinism*: `string-error` (any non-test/non-trait/non-extern `Result<_, String>` by default; `boundary-only`/`application-crates` opt-in); `duplicate-code` (identical normalized bodies; opt-in `simd` exempts in-crate SIMD helpers); `duplicate-struct` (>=4 identical fields); `time-in-test` (upstream: tests calling wall or monotonic clocks like `Instant::now`/`time.monotonic`/`performance.now` or sleeps outside fake-clock scopes like `tokio::time::pause`, `vi.useFakeTimers`, `freezegun`, `testing/synctest`).

## Four Orthogonal Lenses

`smart` and `max` run all four in parallel; `fast` combines them into `depth-and-boundaries` and `complexity-and-testability`.

- **`depth-and-hiding` — Module depth, information hiding & consolidation**: shallow modules, pass-through methods/variables, multi-hop DTO re-lowering, barrel facades; semantic information leakage (shared wire/file/DB formats or protocols) and temporal decomposition; overexposure, special-general mixtures, conjoined splits; high-ceiling allowlist encapsulation clusters; dead or legacy subsystems to delete.
- **`boundaries-and-layers` — Layering, dependency direction & coupling**: wrong-way or same-layer deps violating `layers`; different-layer/same-abstraction violations; build/filesystem aliases bypassing package seams; UI/HTTP/CLI handlers running raw SQL or touching storage internals; infra/deploy code embedded in core servers; cross-package/cross-language cycles and tangles; hand-mirrored contracts across languages; god hubs. Name BOTH sides of every boundary violation.
- **`complexity-and-invariants` — Complexity pull-down, errors, state & duplication**: complexity pushed upward onto callers (locks, retries, leases, scrubbing, checkpoints, config defaults); errors and special cases not defined out of existence (stringly-typed boundary errors, sentinels, exception proliferation); implicit state machines (coupled `bool`/`Option`/timer/async handles mutated across sites); diverging semantic duplication across backends/stores; tangled active routines.
- **`testability-and-seams` — Testability, determinism & seam placement**: ambient globals (`process.env`, `std::env::var`, process-wide `OnceLock`/singletons), real clocks/sleeps, randomness, I/O, or concrete FFI/GPU builds inside core logic; tests guessing timing (`time-in-test`), mutating env, or resetting modules; test-only visibility (`test-only-pub`); hypothetical one-production-adapter mock traits where a pure functional core (inputs and timestamps in, values or effects out) or a seam at a true I/O boundary is deeper.

## Pipeline

Subagents start fresh and cannot see this skill. Put Doctrine, `deslop-please` rules and relevant mechanics, `scope`, `focus`, and required fields directly inside each brief (never write "see above"). Tell parallel subagents what sibling lenses own and forbid Phase 2 and Phase 5 subagents from spawning nested subagents. Without subagents, run each pass sequentially.

### Phase 1: Map (Scout)

Run one read-only scout once; report no findings.

- **Ground truth**: read `deslop-please.toml`, `.deslop-please.allow`, `AGENTS.md`, `INVARIANTS.md`, `GLOSSARY.md`, `docs/adr/`, `docs/formal/`, and verification scripts (`verification/`, `scripts/deslop*.sh`, `scripts/check_structure*`). Extract `layers`, `[kernel]`, `opt-in`, `consumers`, allowlist clusters, and settled rationales.
- **Installed read-only measurements** (`command -v ...`; log missing tools in `Assumptions`):
  - `deslop-please`: run `deslop-please --help` first to identify fork vs. upstream (and read any `scripts/deslop*.sh` before running it). Pass `--allow .deslop-please.allow` when an allowlist exists (bare `deslop-please` ignores it); scope only by crate/module name, never a directory path; NEVER pass `--update-allow`, `--prune-allow`, or `--write-ir`.
  - Git churn: check `git rev-parse --is-shallow-repository` (note shallow clones in `Assumptions`); run `git log --since="90 days ago" --name-only --pretty=format: -- <scope>` (or last 200 commits) for top churned files and co-changed pairs.
  - Triage cues: run installed `tokei`/`cloc`/`wc -l`, `lizard`, `jscpd`, `grimp`, `madge`, `cargo tree`, or `go list` and state exact metric and tool (`wc -l` counts total lines, not non-test LOC).
- **Path-coupled scripts**: list files/dirs (`verification/`, `docs/formal/`, `INVARIANTS.md`, `ops/`) that grep or parse literal source paths or symbol names.
- Return: entry points, core modules (`name`, `path`, `responsibility`), data flows, `deslop-please` baseline (variant, status, paths, active errors, allowlist count, top clusters, key policies), churn/co-change hotspots, structural triage cues, and assumptions.

### Phase 2: Find (Parallel Lensed Finders)

Launch parallel read-only finders (`4` in `smart`/`max`, `2` in `fast`) with the map, one lens checklist, sibling-lens boundaries, Doctrine, and `deslop-please` rules. Finders inspect directly where the map is incomplete.

- Every finding needs 1–3 Ousterhout symptoms backed by inspected code (plus churn/coupling when available), passes deletion/consolidation and `deslop-please` fix-safety checks, and pins one root cause to tight `path:start-end` anchors. Confirm `High`/`Critical` code is reachable and not a `[kernel]` or settled ADR/allowlist tradeoff. Never return empty to save work.
- Fields: `title`, `severity`, `category`, `type`, `symptoms`, `deslopLints`, `files`, `whatsWrong` (1–2 sentences), `whyItMatters` (1–2 sentences), `fix` (1–3 concrete sentences), `confidence` (`High`/`Medium`/`Low`), `sourceLens`.

### Phase 3: Merge

If Phase 2 returns 0 findings, skip deduplication; still run Phase 4 in `max` mode and spot-check `prior` when set. If 0 candidates remain, write the empty report in Phase 6.

1. Deduplicate by **root cause** (keep distinct roots in one file separate). Take prose from the best-evidenced member; union `files`, `sourceLenses`, `symptoms`, and `deslopLints`.
2. Raise confidence on multi-lens agreement; calibrate `severity`, pick one `category`, tighten `title`, and assign working IDs (`C1`, `C2`, ...) without round-number caps.
3. **Prior delta (`prior` set)**: tag `(known)` if the root appeared in `prior`, else `(new)`. Spot-check absent prior findings in code before marking resolved; retain still-present ones as `(known)` with `Source: prior`.

### Phase 4: Cover (`max` Mode Only)

1. Run one read-only completeness critic with the map and merged summaries (`id`, `title`, `category`, paths) to check high-churn areas, high-ceiling allowlist clusters, core flows, and missed consolidation/deletion opportunities; return <=3 gaps (`area`, `whySuspicious`, `suggestedLens`) or empty.
2. If gaps exist, run one targeted read-only gap-finder on ONLY those areas (`sourceLens: gaps`) and merge into Phase 3 candidates.

### Phase 5: Adversarial Verify, Deslop-Check & Enrich

Launch parallel read-only verifiers: 1 candidate per subagent for <=8 candidates, else batches of 2–3 so each can run repo-wide `rg`. Include Doctrine, `deslop-please` constraints inline, and Phase 1's path-coupled script locations.

Run six checks per candidate:

1. **Line verification**: inspect cited ranges directly; replace stale ranges with verified `path:start-end` anchors (tag `(approximate)` only if unpinnable).
2. **Adversarial refutation & deletion check**: treat candidates skeptically (0% refutation on a large set signals rubber-stamping). Refute (`isReal: false` + `refutationReason`) if: (a) wrong, unsupported, or speculative; (b) the split increases net complexity (conjoined splits, shallow wrappers, LOC-only splits); (c) it re-flags a settled ADR or `.deslop-please.allow` rationale without new evidence; or (d) it echoes one static `deslop-please` lint with no broader root. Overstated severity alone lowers severity instead of refuting. If `rg` proves dead/legacy code has no real callers, keep and reframe `Context`, `Fix`, `Type: chore`, and severity (`Medium`/`Low` unless actively harmful) to delete it.
3. **`deslop-please` Compatibility Gate**: check `deslop-please.toml` and `.deslop-please.allow` against the brief's lint rules. Redesign any non-compliant fix (barrels, shallow submodules, trivial getters/forwarders, same-layer deps, test-only visibility, hypothetical mock traits), or refute if no complexity-reducing fix exists.
4. **Caller & non-code blast-radius grep**: for every file move, split, visibility change, cache/global relocation, or signature change, run repo-wide `rg` (incl. `consumers`) for (a) ALL runtime callers, including remote, forwarded, or stateless paths without the primary state struct, and (b) ALL literal path/symbol refs in `verification/`, `scripts/`, `INVARIANTS.md`, `docs/formal/`, `ops/`, CI, and `deslop-please.toml`/`.deslop-please.allow`. Record matches in `Agent Notes` and `Test Plan`.
5. **Design It Twice (`Critical`/`High` seam redesigns)**: compare >=1 distinct alternative and summarize in `Alternatives considered` (1–2 sentences) why the chosen fix wins on depth, locality, and `deslop-please` compliance.
6. **Enrich survivors**: return updated `title`, `severity`, `category`, `type`, `files`, `Context`, `Fix` (2–4 sentences with exact symbols/targets), `Alternatives considered`, `Acceptance Criteria` (1–3 observable outcomes; no LOC/test-count proxies), `Test Plan` (1–2 concrete repo commands; no sleeps/retries), `Non-goals` (1–2 scope fences), and `Agent Notes`.

Drop refuted candidates, apply ALL verifier updates, and record `checked`, `kept`, `refuted`, `severityAdjusted` (`checked == kept + refuted`). When `prior` is set and a `(known)` candidate is refuted because it no longer exists, add its title to `Resolved from prior review`.

### Phase 6: Write and Verify Report

1. Sort survivors by descending severity (`Critical`, `High`, `Medium`, `Low`) and assign contiguous IDs (`F1`, `F2`, ...).
2. Build `Unlocks` edges over surviving `F*` IDs only (no self-edges, dangling IDs, or cycles) and `## Start here` with the 3–5 highest-leverage findings (by what each unblocks, retires in `.deslop-please.allow`, or de-risks on high-churn paths), one sentence each.
3. Write the Markdown report to `out` (create parent dirs; write in parts if long so nothing truncates).
4. Verify: run `rg '^### \[' <out>` (expect `kept` headings in non-increasing severity order, or 0 matches when `kept == 0`), confirm every `## Start here` and `**Unlocks**` ID appears in those headings, and confirm no source or temp files remain modified.

End with a 2–4 sentence summary naming the report path, severity counts, verification counts (`kept`/`refuted`), and top bottlenecks.

## Report Format

Omit `**deslop-please alignment**`, `**Unlocks**`, `**Alternatives considered**`, and `**Agent Notes**` when empty. With `prior`, place `## Since last review` (listing prior path, new/known counts, and `Resolved from prior review` titles) directly above `## Start here` (or above `## Findings` when `kept == 0`) and append ` (new)` or ` (known)` to each heading. When `kept == 0`, omit `## Start here` and write `### No High-Leverage Issues Found` under `## Findings`.

```markdown
<!-- review-type: architecture-review -->

## Method
- Scope: crates/ | Focus: none
- Entry points: crates/server/src/main.rs
- Core modules: server, domain, store
- Primary data flows:
  - HTTP request -> server handlers -> domain pricing -> store
- `deslop-please` baseline: Rust workspace linter, status `ran`, 0 active errors, 14 allowlist entries (`deslop-please.toml`, `.deslop-please.allow`)
  - Cluster: `field-leak domain::OrderState::*` (4 entries, ceiling sum 27); `opt-in`: `redundant-reexport`, `rename-getter`
- Git churn hotspots:
  - `crates/server/src/handlers.rs` (34 commits in 90d; 19 co-changes with `crates/store/src/lib.rs`)
- Structural triage cues:
  - `crates/server/src/handlers.rs` (2180 total lines per `wc -l`)
- Lenses (mode smart): Module depth, information hiding & consolidation; Layering, dependency direction & coupling; Complexity pull-down, errors, state & duplication; Testability, determinism & seam placement
- Verification: 5 checked, 2 kept, 3 refuted, 1 severity-adjusted
- Assumptions:
  - `lizard` not installed; `verification/check_routes.py` greps `crates/server/src/handlers.rs`

## Start here
1. **F1: HTTP handlers mutate OrderState fields and run raw SQL**: Pulls pricing and SQL behind narrow seams, retiring the `OrderState` `field-leak` cluster and unblocking F2.

## Findings

### [High] F1: HTTP handlers mutate OrderState fields and run raw SQL

**Primary files**: `crates/server/src/handlers.rs:210-345`, `crates/server/src/handlers.rs:410-590`
**Category**: Boundaries | **Type**: task | **Confidence**: High
**Complexity symptoms**: change-amplification, unknown-unknowns
**deslop-please alignment**: `field-leak`, `high-fan-out`
**Source**: boundaries-and-layers, depth-and-hiding
**Unlocks**: F2
**Context**:
- Handlers mix decoding, discount rules, direct `OrderState` writes, and raw SQL, coupling pricing edits to `crates/store/src/lib.rs` (19 co-changes) and blocking unit tests without HTTP and Postgres.

**Fix**: Move `calculate_total` (`handlers.rs:210-345`) into pure `crates/domain/src/pricing.rs`, move `OrderState` mutations onto `OrderState` methods, and move SQL (`handlers.rs:410-590`) into `crates/store/src/orders.rs`. Update callers directly with no `pub use` re-exports.

**Alternatives considered**: A single-backend `OrderRepository` trait adds a hypothetical seam; keeping `pricing` pure and calling concrete `Store` directly gives full unit testability without indirection.

**Non-goals**:
- Do not change HTTP routes or response schemas.

**Acceptance Criteria**:
- `crates/domain/src/pricing.rs` has zero HTTP/DB imports; `handlers.rs` has zero raw SQL or `OrderState` field writes.
- `deslop-please --allow .deslop-please.allow --strict-allow` passes after pruning retired `OrderState` entries.

**Test Plan**:
- Run `cargo test --workspace`, `deslop-please --allow .deslop-please.allow --strict-allow`, and `python3 verification/check_routes.py`.

**Agent Notes**: `handlers.rs:488` reads `TAX_RATE` inline (F2); `verification/check_routes.py` greps `handlers.rs` for `.route(`.

### [Medium] F2: Pricing handlers read TAX_RATE from process environment inline

**Primary files**: `crates/server/src/handlers.rs:480-510`
**Category**: Testability | **Type**: task | **Confidence**: High
**Complexity symptoms**: unknown-unknowns
**Source**: testability-and-seams
**Context**:
- Handlers call `std::env::var("TAX_RATE")` inline instead of receiving startup config, forcing tests to serialize around global env mutations.

**Fix**: Parse `TAX_RATE` into startup `Config` in `crates/server/src/main.rs` and pass `tax_rate` explicitly to `pricing::calculate_total`.

**Non-goals**:
- Do not redesign config loading or CLI flags.

**Acceptance Criteria**:
- `crates/domain/src/pricing.rs` and `crates/server/src/handlers.rs` contain zero `std::env::var` calls.

**Test Plan**:
- Run `cargo test -p domain -p server` concurrently with no env-var locks.
```

## Gotchas (Excuses That Fail Review)

- **"This file is 700 LOC" / "Keep a re-export barrel"**: triggers `shallow-module`, `redundant-reexport`, `reexport-sprawl`, and `wide-directory`. Keep cohesive code together, or carve 2–3 deep submodules and update callers directly.
- **"Add `items()`/`items_mut()` getters or wrap fields on a container"**: `items_mut()` still triggers `field-leak`, trivial read-only getters trigger `rename-getter`, and unhidden forwarders trigger `pass-through`. Move domain operations onto the owner or pass the narrow capability directly.
- **"Add a trait to mock this internal helper"**: a one-production-adapter trait is a hypothetical seam (and triggers `single-impl-trait` with 0–1 total impls, or `test-only-pub` if visibility widens). Extract pure decision/transition functions taking explicit inputs and timestamps.
- **"Bundle parameters into `RunArgs`" / "Split into `run_inner`"**: triggers `one-use-args` and `inner-split`. Keep single-call-site private parameters flat unless fixing a `positional-trap` or reusable domain concept.
