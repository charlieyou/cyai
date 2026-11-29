# TLA+ Modeling and Verification with `everystate`

Use TLA+ and [`everystate`](https://github.com/mattzcarey/everystate) (a zero-Java, TLC-compatible model checker written in Rust) when a state machine involves async interleavings, retries, timeouts, leases, or failover that ordinary unit tests rarely reach. Model checking verifies every reachable interleaving of the *design* up to finite bounds; `everystate conform` verifies that recorded runs of the *real Rust code* follow that verified model.

## Contents

- [When to Use TLA+ and `everystate`](#when-to-use-tla-and-everystate)
- [Installing and Running `everystate`](#installing-and-running-everystate)
- [Writing a TLA+ Model from Rust Code](#writing-a-tla-model-from-rust-code)
- [Worked Example: Reconnecting Session (`Session.tla`)](#worked-example-reconnecting-session-sessiontla)
- [Checking Real Rust Code Against the Model (`everystate conform`)](#checking-real-rust-code-against-the-model-everystate-conform)
- [`.cfg` Quick Reference and Modeling Pitfalls](#cfg-quick-reference-and-modeling-pitfalls)

## When to Use TLA+ and `everystate`

- Reach for TLA+ + `everystate` when the risk comes from **event ordering and concurrency**: stale async completions, reconnect loops, lease/heartbeat expiration, failover, distributed coordination, or deadlocks across tasks.
- Use `proptest` or `kani` instead when the risk is **input data or arithmetic correctness** inside a single pure function.
- Pair model checking with `everystate conform`: a passing model check proves properties of the spec at its bounds, while `everystate conform` checks that traces logged by your real Rust implementation match the behaviors that the spec permits.

## Installing and Running `everystate`

Install a native binary (no Java required) or invoke via `npx`:

```sh
cargo install everystate              # from crates.io (Rust)
brew install mattzcarey/tap/everystate
npm install -g everystate             # prebuilt binary (or run `npx everystate ...`)
```

Core commands:

```sh
everystate Spec.tla                                    # exhaustive check (reads Spec.cfg next to it)
everystate -config SpecBroken.cfg Spec.tla             # check an alternate configuration
everystate -workers auto Spec.tla                      # multi-core exhaustive search (identical results)
everystate -json Spec.tla                              # single JSON object on stdout (status, counts, trace)
everystate -simulate num=10000 -depth 100 -seed 1 Spec.tla  # seeded random simulation for huge state spaces
everystate pcal Spec.tla                               # translate PlusCal algorithm (pcal.trans-compatible)
everystate pcal --check Spec.tla                       # verify PlusCal translation checksums without checking
everystate -dump dot,actionlabels graph.dot Spec.tla   # export reachable state graph as Graphviz DOT
everystate conform -trace run.jsonl Spec.tla           # verify recorded execution log against the spec
```

Exit codes (model checking and `conform`):

- `0`: model passed every check, or recorded trace conforms to the spec
- `10`: an `ASSUME` failed
- `11`: deadlock (a reachable state has no enabled `Next` step)
- `12`: safety `INVARIANT` violated (during model checking, or by a `conform` trace that the spec itself allows)
- `13`: temporal liveness `PROPERTY` violated
- `20`: `conform` trace does not conform (first unmatched observation is reported)
- `21` / `22`: `conform` trace unreadable or malformed / candidate state limit exceeded (no verdict)
- `150` / `151`: `.tla` spec or `.cfg` file failed to parse

Practical bounds: `everystate` stores states in memory (so keep exhaustive models under a few million distinct states, or switch to `-simulate`). Standard and community TLA+ modules are built in; TLAPS proof checking and Java module overrides are not supported.

## Writing a TLA+ Model from Rust Code

1. **State the promise in one sentence.** Pick a user-visible guarantee drawn directly from the code: a safety invariant ("a `Connected` session never holds a stale attempt's socket", "two workers never hold the same lease") or a liveness property ("`Connecting` never hangs forever once a dial task is in flight").
2. **Model indivisible steps and the async environment.** Add one variable per piece of state that affects the promise—both the Rust `State` fields and the asynchronous shell environment (in-flight spawned tasks, channel buffers, pending timers, dropped or reordered messages). Keep step granularity honest: one TLA+ action must be one indivisible step in Rust. Split any read-before-`.await` and write-after-`.await` into two separate actions unless a single lock or transaction covers both without an `.await` in between. Comment every action with the Rust function or `transition` arm that it models.
3. **Bound the model in `.cfg`.** Keep constants tiny (`MaxAttempts = 3`, 2–3 workers, 2–3 retries). Nearly all concurrency and lifecycle bugs show up at small bounds while keeping exhaustive checking under a second.
4. **Add `TypeOK`, safety `INVARIANT`s, and fair `PROPERTY` checks.** Write `TypeOK` first so that missing `UNCHANGED` clauses or bad expressions fail immediately. Add `CHECK_DEADLOCK FALSE` when reaching a bounded terminal state (such as `attempt = MaxAttempts`) is legitimate. For liveness (`<>` or `~>`), add weak fairness `WF_vars(...)` (or strong fairness `SF_vars(...)`) in `Spec` for the actions that must make progress.
5. **Prove that the check can fail.** A passing model check that has never failed proves nothing. Create a second `.cfg` (for example `SessionBroken.cfg` with `CheckAttemptId = FALSE`, or a mutation that drops a guard or splits a lock) and confirm that `everystate` exits `12` with the exact bug trace you expect.
6. **Retell counterexamples in Rust terms and replay them as tests.** On a violation, inspect the shortest `trace` (from text output or `-json`), narrate it in the codebase's own function names, and check the real code to decide whether the trace is a genuine bug or an over-permissive model. Never weaken an invariant or hide a real interleaving to make a check pass. Translate every confirmed counterexample directly into a pure `Iterator::fold` unit test against `transition`.
7. **Record bounds and assumptions.** Report what passed, at which constants, under which fairness assumptions, and what the model omits. When committing a spec beside the crate (for example in `specs/`), note the exact `everystate` command, which Rust files and functions each action models, the bounds, and the commit where the model was last confirmed against the code.

## Worked Example: Reconnecting Session (`Session.tla`)

This spec models the exact reconnecting-session machine from `SKILL.md` (`Idle`, `Connecting`, `Connected`, `BackingOff`), including spawned Tokio tasks whose completions can still arrive on `mpsc` after `DisconnectRequested` calls `AbortHandle::abort()`.

`Session.tla`:

```tla
---- MODULE Session ----
\* Models the reconnecting session state machine and its async Tokio shell.
\* Promise: a Connected session never holds a socket from a stale attempt,
\* and Connecting never hangs forever once a dial task is in flight.
EXTENDS Naturals

CONSTANTS
  CheckAttemptId,  \* TRUE: drop completions whose attempt /= current attempt
  MaxAttempts      \* finite bound on monotonic AttemptId

VARIABLES
  phase,             \* "Idle" | "Connecting" | "Connected" | "BackingOff"
  attempt,           \* monotonic AttemptId, retained across Idle
  connectedAttempt,  \* AttemptId owning the live socket (0 when not Connected)
  inFlightOpen,      \* set of AttemptIds with a queued SocketOpened/SocketFailed
  inFlightBackoff    \* set of AttemptIds with a queued BackoffElapsed

vars == <<phase, attempt, connectedAttempt, inFlightOpen, inFlightBackoff>>

Init ==
  /\ phase = "Idle"
  /\ attempt = 0
  /\ connectedAttempt = 0
  /\ inFlightOpen = {}
  /\ inFlightBackoff = {}

\* transition(Idle, ConnectRequested) + shell Effect::OpenSocket
ConnectRequested ==
  /\ phase = "Idle"
  /\ attempt < MaxAttempts
  /\ attempt' = attempt + 1
  /\ phase' = "Connecting"
  /\ inFlightOpen' = inFlightOpen \cup {attempt + 1}
  /\ UNCHANGED <<connectedAttempt, inFlightBackoff>>

\* transition(state, SocketOpened { attempt: id })
SocketOpened(id) ==
  /\ id \in inFlightOpen
  /\ inFlightOpen' = inFlightOpen \ {id}
  /\ IF phase = "Connecting" /\ (~CheckAttemptId \/ id = attempt)
     THEN /\ phase' = "Connected"
          /\ connectedAttempt' = id
     ELSE UNCHANGED <<phase, connectedAttempt>>
  /\ UNCHANGED <<attempt, inFlightBackoff>>

\* transition(state, SocketFailed { attempt: id }) + shell Effect::StartBackoff
SocketFailed(id) ==
  /\ id \in inFlightOpen
  /\ inFlightOpen' = inFlightOpen \ {id}
  /\ IF phase = "Connecting" /\ (~CheckAttemptId \/ id = attempt)
     THEN /\ phase' = "BackingOff"
          /\ inFlightBackoff' = inFlightBackoff \cup {attempt}
     ELSE UNCHANGED <<phase, inFlightBackoff>>
  /\ UNCHANGED <<attempt, connectedAttempt>>

\* transition(Connected, SocketClosed { attempt: id }) + shell Effect::StartBackoff
SocketClosed ==
  /\ phase = "Connected"
  /\ phase' = "BackingOff"
  /\ connectedAttempt' = 0
  /\ inFlightBackoff' = inFlightBackoff \cup {attempt}
  /\ UNCHANGED <<attempt, inFlightOpen>>

\* transition(state, BackoffElapsed { attempt: id }) + shell Effect::OpenSocket
BackoffElapsed(id) ==
  /\ id \in inFlightBackoff
  /\ inFlightBackoff' = inFlightBackoff \ {id}
  /\ IF phase = "BackingOff" /\ attempt < MaxAttempts /\ (~CheckAttemptId \/ id = attempt)
     THEN /\ attempt' = attempt + 1
          /\ phase' = "Connecting"
          /\ inFlightOpen' = inFlightOpen \cup {attempt + 1}
     ELSE UNCHANGED <<phase, attempt, inFlightOpen>>
  /\ UNCHANGED connectedAttempt

\* transition(state, DisconnectRequested)
\* In-flight completions may still arrive on mpsc before AbortHandle::abort takes effect.
DisconnectRequested ==
  /\ phase \in {"Connecting", "Connected", "BackingOff"}
  /\ phase' = "Idle"
  /\ connectedAttempt' = 0
  /\ UNCHANGED <<attempt, inFlightOpen, inFlightBackoff>>

Next ==
  \/ ConnectRequested
  \/ SocketClosed
  \/ DisconnectRequested
  \/ \E id \in 1..MaxAttempts : SocketOpened(id) \/ SocketFailed(id) \/ BackoffElapsed(id)

Spec ==
  /\ Init
  /\ [][Next]_vars
  /\ WF_vars(\E id \in 1..MaxAttempts : SocketOpened(id) \/ SocketFailed(id))

TypeOK ==
  /\ phase \in {"Idle", "Connecting", "Connected", "BackingOff"}
  /\ attempt \in 0..MaxAttempts
  /\ connectedAttempt \in 0..MaxAttempts
  /\ inFlightOpen \subseteq 1..MaxAttempts
  /\ inFlightBackoff \subseteq 1..MaxAttempts

NoStaleConnection ==
  phase = "Connected" => connectedAttempt = attempt

EventuallyLeavesConnecting ==
  (phase = "Connecting") ~> (phase /= "Connecting")
====
```

`Session.cfg` (passes: 88 distinct states, exit `0`, checks both `NoStaleConnection` and `EventuallyLeavesConnecting`):

```
SPECIFICATION Spec
CONSTANTS
  CheckAttemptId = TRUE
  MaxAttempts = 3
INVARIANTS TypeOK NoStaleConnection
PROPERTY EventuallyLeavesConnecting
CHECK_DEADLOCK FALSE
```

`SessionBroken.cfg` (proves the check catches a missing attempt-ID guard: exits `12` at depth 5):

```
SPECIFICATION Spec
CONSTANTS
  CheckAttemptId = FALSE
  MaxAttempts = 3
INVARIANTS TypeOK NoStaleConnection
CHECK_DEADLOCK FALSE
```

Run both configurations:

```sh
everystate Session.tla                                    # exit 0: 88 distinct states, no errors
everystate -config SessionBroken.cfg Session.tla          # exit 12: NoStaleConnection violated
everystate -json -config SessionBroken.cfg Session.tla    # JSON trace for scripted replay
```

The broken run reports the shortest 5-state counterexample (`ConnectRequested` -> `DisconnectRequested` -> `ConnectRequested` -> `SocketOpened(1)` while `attempt = 2`), which maps directly onto `stale_completion_after_cancel_and_reconnect_is_dropped` in `SKILL.md`:

```json
{
  "status": "invariant",
  "name": "NoStaleConnection",
  "depth": 5,
  "trace": [
    {"action": null, "state": {"phase": "\"Idle\"", "attempt": "0", "connectedAttempt": "0"}},
    {"action": "ConnectRequested", "state": {"phase": "\"Connecting\"", "attempt": "1", "connectedAttempt": "0"}},
    {"action": "DisconnectRequested", "state": {"phase": "\"Idle\"", "attempt": "1", "connectedAttempt": "0"}},
    {"action": "ConnectRequested", "state": {"phase": "\"Connecting\"", "attempt": "2", "connectedAttempt": "0"}},
    {"action": "SocketOpened", "state": {"phase": "\"Connected\"", "attempt": "2", "connectedAttempt": "1"}}
  ]
}
```

## Checking Real Rust Code Against the Model (`everystate conform`)

A passing model check proves the spec; `everystate conform` checks that your actual Rust implementation behaves like the spec on recorded runs.

### Emit JSONL from the centralized `step` wrapper

Emit one JSON line for the initial state (no `action` key) and one JSON line per event using the spec's action names, parameter values, and observable variables. Omit internal shell variables (such as `inFlightOpen` or `inFlightBackoff`) that the pure core does not track—any omitted variable stays unconstrained in `conform`:

```rust
fn format_observation(event: Option<&Event>, state: &State) -> String {
    let (attempt, connected_attempt) = match state {
        State::Idle { last_attempt } => (last_attempt.0, 0),
        State::Connecting { attempt, .. } | State::BackingOff { attempt, .. } => (attempt.0, 0),
        State::Connected { attempt, .. } => (attempt.0, attempt.0),
    };
    let state_json = format!(
        r#"{{"phase":"{}","attempt":{},"connectedAttempt":{}}}"#,
        state.name(),
        attempt,
        connected_attempt
    );
    match event {
        None => format!(r#"{{"state":{state_json}}}"#),
        Some(ev) => {
            let (action, param) = match ev {
                Event::ConnectRequested { .. } => ("ConnectRequested", None),
                Event::SocketOpened { attempt, .. } => ("SocketOpened", Some(attempt.0)),
                Event::SocketFailed { attempt, .. } => ("SocketFailed", Some(attempt.0)),
                Event::SocketClosed { .. } => ("SocketClosed", None),
                Event::BackoffElapsed { attempt, .. } => ("BackoffElapsed", Some(attempt.0)),
                Event::DisconnectRequested => ("DisconnectRequested", None),
            };
            match param {
                Some(id) => format!(
                    r#"{{"action":"{action}","params":[{id}],"state":{state_json}}}"#
                ),
                None => format!(r#"{{"action":"{action}","state":{state_json}}}"#),
            }
        }
    }
}
```

### Trace format and JSON-to-TLA+ value rules

Each line in the JSONL trace (or element in a JSON array) is an object whose keys are all optional; extra fields such as `ts` or `msg` are ignored so observations can live in structured logs:

- `action`: spec action name (omit to allow any action).
- `params`: arguments for a parameterized action such as `\E id \in 1..MaxAttempts : SocketOpened(id)`, either positional (`[1]`) or by parameter name (`{"id": 1}`).
- `state`: partial or full map of spec variable values *after* the step. The first line describes the initial state; if the first line includes `action`, the initial state is treated as unlogged.

Values are matched against the TLA+ type produced by the spec:

- JSON `true`/`false`, integers, and strings match TLA+ booleans, integers, strings, and model values of the same name (`"w1"` matches model value `w1`).
- JSON arrays match TLA+ sequences (in order) or sets (any order, no duplicates).
- JSON objects match TLA+ records or functions (including integer-keyed functions such as `{"1": "x"}`). Add `"...": 0` (for example `{"w1": "busy", "...": 0}`) to match a partial record or function when one worker logs only its own entry.
- JSON `null` and floating-point numbers (`1.5`) match nothing in TLA+; omit optional fields or project floats to integers/enums before logging.

### Run `everystate conform`

```sh
everystate conform -trace session-ok.jsonl Session.tla                  # exit 0: conforms
everystate conform -trace session-stale-bug.jsonl Session.tla           # exit 20: code diverges from spec
everystate conform -trace session-stale-bug.jsonl -config SessionBroken.cfg Session.tla  # exit 12: spec allows it, invariant fails
```

Useful `conform` flags:

- `-hidden N`: allow up to `N` unlogged spec steps before each observation (default `0`).
- `-stutter`: allow an observation without `action` to match an unchanged state snapshot (off by default so duplicate events are caught).
- `-behavior`: print one full matching TLA+ behavior with unlogged variables filled in.
- `-limit N`: cap simultaneous candidate spec states (default `100000`).
- `-noconstraints`: ignore `CONSTRAINT` and `ACTION_CONSTRAINT` bounds from `.cfg`.
- `-json`: print structured JSON (`status`, `failed`, `lastMatched`, `nearest`, `enabled`, `hints`).

On exit `20`, `everystate conform` prints the exact failing line, the variables before the step, the closest step the spec permits, and every enabled action with its resulting state. Decide against the real code whether the bug is in the implementation or in the model. Fix missing or duplicated logging rather than loosening `-hidden` or `-stutter`, keep observations in causal order across tasks, and run `everystate conform` in CI on traces emitted by an integration test that exercises cancellations, retries, and failures.

## `.cfg` Quick Reference and Modeling Pitfalls

```
SPECIFICATION Spec            \* or INIT Init and NEXT Next
CONSTANTS
  MaxAttempts = 3
  Workers = {w1, w2}          \* model values
INVARIANTS TypeOK NoStaleConnection
PROPERTY EventuallyLeavesConnecting
CHECK_DEADLOCK FALSE          \* when stopping at a bound is legitimate
SYMMETRY Perms                \* Perms == Permutations(Workers); safety checks only
```

Pitfalls to watch for:

- **Forgetting `UNCHANGED` clauses**: Any variable omitted from an action takes arbitrary next values, inflating the state space or producing impossible counterexamples. Always list every untouched variable in `UNCHANGED <<...>>`.
- **Collapsing `.await` boundaries into one TLA+ action**: If Rust reads state, awaits I/O, and writes state back, modeling that as a single atomic TLA+ action conceals the exact race that model checking is meant to find.
- **Combining `SYMMETRY` with liveness `PROPERTY` checks**: Symmetry reduction is sound for safety invariants, not for liveness; run liveness checks in a `.cfg` without `SYMMETRY`.
- **Weakening the spec or invariant to get exit `0`**: A counterexample against the current code is a finding, not an error to suppress. Always verify with a `*Broken.cfg` that your invariants still catch the failure mode.
- **Emitting `null` or floating-point numbers in `conform` traces**: Neither matches any TLA+ value; serialize enums as strings, counters/timestamps as integers, and omit absent optional fields.
