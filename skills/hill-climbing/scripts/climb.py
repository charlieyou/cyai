#!/usr/bin/env python3
"""Harness for the hill-climbing skill.

It owns everything a leg must not influence: the frozen evaluator run, promotion of a
new best, the text of each leg's first prompt, and the stall and budget counts.

Run it from the repository being optimized. State lives in --state DIR, which must be
outside every leg's checkout. It never waits for input. Python 3.9+ on Linux or macOS,
no dependencies. Start with `climb.py --state DIR init --help`.

The leg prompt, the referee question, the stretch-target tiers and the stall rules are
adapted from nanoclimb (https://github.com/paradigmxyz/nanoclimb, MIT OR Apache-2.0).
"""

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import math
import os
import re
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

# Size of a stretch target as a fraction of the current best score, and, when that
# would pass a known bound, as a fraction of the gap that is left to the bound.
TIER_FRACTION = {"tight": 0.02, "medium": 0.05, "bold": 0.09}
TIER_GAP = {"tight": 0.25, "medium": 0.5, "bold": 0.75}
MAX_HEADROOM_STEPS = 4
# Times an idle leg is told to continue before it must deliver a new candidate.
MAX_IDLE_NUDGES = 2
# Legs in a row that end in an error before the climb stops: every relay twice, and at
# least this many, so that one failure that hits every relay at once is tried again.
MIN_ERROR_STREAK = 3
# Commits of one leg scored per check-in, newest first. The rest wait for the next one.
MAX_EVALS_PER_CHECK = 8
NUMBER = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


def die(message):
    print(f"climb: {message}", file=sys.stderr)
    sys.exit(1)


def now():
    return dt.datetime.now(dt.timezone.utc)


def stamp(moment=None):
    return (moment or now()).strftime(TIME_FORMAT)


def minutes_since(text):
    then = dt.datetime.strptime(text, TIME_FORMAT).replace(tzinfo=dt.timezone.utc)
    return (now() - then).total_seconds() / 60


def git(*args, cwd=None, check=True, env=None):
    result = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, env=env)
    if check and result.returncode != 0:
        die(f"`git {' '.join(args)}` failed: {(result.stderr or result.stdout).strip()}")
    return result


def fmt(score):
    if score is None:
        return "none"
    if float(score).is_integer() and abs(score) < 1e15:
        return str(int(score))
    return f"{score:.6f}".rstrip("0").rstrip(".")


def usd(amount):
    return f"${amount:,.2f}"


# ---------------------------------------------------------------- state


class Store:
    def __init__(self, directory, must_exist=True):
        self.dir = Path(directory).resolve()
        self.plan_path = self.dir / "plan.json"
        self.state_path = self.dir / "state.json"
        if must_exist and not self.plan_path.exists():
            die(f"no climb in {self.dir}. Run `climb.py --state {self.dir} init ...` first.")
        self.plan = json.loads(self.plan_path.read_text()) if self.plan_path.exists() else None
        self.state = json.loads(self.state_path.read_text()) if self.state_path.exists() else None
        # Upgrade old single-model climbs one file at a time: a save can stop between renames.
        if self.plan and "roster" not in self.plan:
            self.plan["roster"] = [{key: self.plan.pop(key) for key in ("model", "effort")}]
        if self.state and len(self.plan["roster"]) == 1:
            for leg in self.state["legs"].values():
                if "model" not in leg:
                    leg.update(self.plan["roster"][0])

    def save(self):
        self.dir.mkdir(parents=True, exist_ok=True)
        for path, value in ((self.plan_path, self.plan), (self.state_path, self.state)):
            scratch = path.with_suffix(".tmp")
            scratch.write_text(json.dumps(value, indent=2) + "\n")
            os.replace(scratch, path)

    def log(self, **event):
        with open(self.dir / "history.jsonl", "a") as handle:
            handle.write(json.dumps({"at": stamp(), **event}) + "\n")

    def leg(self, number):
        leg = self.state["legs"].get(str(number))
        if leg is None:
            die(f"no leg {number}. `climb.py status` lists the legs.")
        return leg

    def running(self):
        return [leg for leg in self.state["legs"].values() if not leg["ended"]]

    def ended(self):
        return [leg for leg in self.state["legs"].values() if leg["ended"]]

    def available_workers(self):
        unavailable = {leg["model"] for leg in self.ended() if leg["reason"] == "unavailable"}
        return [worker for worker in self.plan["roster"] if worker["model"] not in unavailable]


def better(plan, candidate, incumbent, margin=0.0):
    if plan["direction"] == "minimize":
        return candidate < incumbent - margin
    return candidate > incumbent + margin


def branch_name(plan, kind, number):
    return f"climb/{plan['slug']}/{kind}-{number:04d}"


# ---------------------------------------------------------------- evaluation


def parse_score(stdout):
    """The score an evaluator printed on standard output, or None.

    Lines are read from the last one up. A line counts when it is a JSON object with a
    numeric `score` field, or is `score=<number>` or `score: <number>`, optionally written
    `climb_score` or `nanoclimb_score`. Failing that, the last line counts when it is a
    bare number. Nothing may follow the number, so `SCORE=147,734` is not read as 147.
    """
    lines = [line.strip() for line in stdout.splitlines() if line.strip()]
    for line in reversed(lines):
        if line.startswith("{"):
            try:
                value = json.loads(line).get("score")
            except (ValueError, AttributeError):
                continue
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return float(value)
            continue
        match = re.fullmatch(rf"(?i)(?:(?:nano)?climb_)?score\s*[=:]\s*({NUMBER})", line)
        if match:
            return float(match.group(1))
    if lines and re.fullmatch(NUMBER, lines[-1]):
        return float(lines[-1])
    return None


def run_shell(command, cwd, timeout, env=None):
    """Run a shell command in its own process group. Returns (exit code, stdout, stderr).

    The exit code is None when the command ran longer than `timeout`. The whole group is
    stopped then, and also when this script is interrupted, so no evaluator outlives it.
    """
    process = subprocess.Popen(
        command, shell=True, cwd=cwd, env=env, text=True, start_new_session=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
        return process.returncode, stdout, stderr
    except BaseException as error:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        if isinstance(error, subprocess.TimeoutExpired):
            return None, "", ""
        raise


def exit_note(code, plan):
    return f"ran longer than {plan['timeout']}s" if code is None else f"exited {code}"


def tail(text, lines=3):
    return " | ".join(text.strip().splitlines()[-lines:])[:300]


def have_commit(plan, commit):
    """Whether this repository has `commit`, after fetching the climb's best branches when
    it does not. A new clone, such as a replaced orb, starts without them."""
    def present():
        return git("cat-file", "-e", f"{commit}^{{commit}}", check=False).returncode == 0
    if present():
        return True
    if plan["remote"]:
        best = f"refs/heads/climb/{plan['slug']}/best-*"
        git("fetch", "-q", plan["remote"], f"+{best}:{best}", check=False)
    return present()


def new_checkout(plan):
    """A new checkout of the base commit for one evaluation, in its own temporary directory.

    Returns that directory. The checkout is `repo` inside it, and `tmp` is the evaluator's TMPDIR.
    """
    git("worktree", "prune")
    if not have_commit(plan, plan["base"]):
        die(f"the base commit {plan['base'][:12]} is in neither this repository nor the climb's branches. "
            "Run this from a clone of the repository the climb started in.")
    scratch = tempfile.mkdtemp(prefix=f"climb-{plan['slug']}-")
    try:
        os.mkdir(os.path.join(scratch, "tmp"))
        git("worktree", "add", "-q", "--detach", os.path.join(scratch, "repo"), plan["base"])
    except SystemExit:
        shutil.rmtree(scratch, ignore_errors=True)
        raise
    return scratch


def drop_checkout(scratch):
    git("worktree", "remove", "--force", os.path.join(scratch, "repo"), check=False)
    shutil.rmtree(scratch, ignore_errors=True)
    git("worktree", "prune", check=False)


def worktree_name(plan, number):
    """The name a --local leg's worktree is created with. A runner puts the worktree
    beside the checkout as `<checkout>-<name>`, on a new branch called `<name>`."""
    return f"climb-{plan['slug']}-leg-{number:04d}"


def drop_leg_worktree(plan, leg):
    """Remove the worktree of an ended --local leg, with its untracked files, so that the
    next leg cannot read the scratch files beside its own worktree.

    The worktree is found by its name and by the leg's branch, because a leg can have
    left its branch or never created it.
    """
    name = worktree_name(plan, leg["leg"])
    path, paths = None, set()
    for line in git("worktree", "list", "--porcelain").stdout.splitlines():
        if line.startswith("worktree "):
            path = line[len("worktree "):]
            if path.endswith(f"-{name}"):
                paths.add(path)
        elif line in (f"branch refs/heads/{leg['branch']}", f"branch refs/heads/{name}"):
            paths.add(path)
    for path in paths:
        # git refuses to remove the main working tree, so only a leg's own can go.
        git("worktree", "remove", "--force", path, check=False)
    git("branch", "-q", "-D", name, check=False)


def commit_on_base(plan, tree_id, message):
    """One commit on the base commit that holds the given tree."""
    env = dict(os.environ)
    if not git("config", "user.email", check=False).stdout.strip():
        for role in ("AUTHOR", "COMMITTER"):
            env[f"GIT_{role}_NAME"] = "hill-climbing"
            env[f"GIT_{role}_EMAIL"] = "hill-climbing@localhost"
    # `git commit-tree` ignores commit.gpgsign, so ask for the signature the repository requires.
    sign = ["-S"] if git("config", "--bool", "commit.gpgsign", check=False).stdout.strip() == "true" else []
    return git("commit-tree", *sign, tree_id, "-p", plan["base"], "-m", message, env=env).stdout.strip()


def evaluate(plan, ref, promote=None):
    """Score `ref` in a new checkout of the base commit that takes only the submission from it.

    Everything else that git tracks, including the evaluator, comes from the base commit,
    so a candidate cannot change how it is judged. The checkout and its temporary
    directory are deleted afterwards, so a candidate cannot leave files there for a later
    one. The evaluator still runs the candidate's code as this user: this is not a sandbox.
    `promote(score)` may return a commit message; the base commit plus the submission is
    then committed as one commit.
    """
    result = {"score": None, "scores": [], "error": None, "commit": None}
    if ref != plan["base"] and submission_blobs(ref, plan["keep"]) is None:
        result["error"] = "a submission file is missing from the candidate, or is not a regular file"
        return result
    scratch = new_checkout(plan)
    tree = os.path.join(scratch, "repo")
    env = dict(os.environ, TMPDIR=os.path.join(scratch, "tmp"))
    try:
        if ref != plan["base"]:
            git("checkout", ref, "--", *plan["keep"], cwd=tree)
        # Taken before any of the candidate's code runs, so this tree is exactly the base
        # commit plus the submission, which is what the next leg inherits.
        tree_id = git("write-tree", cwd=tree).stdout.strip()
        if plan.get("setup"):
            code, _, stderr = run_shell(plan["setup"], tree, plan["timeout"], env)
            if code != 0:
                result["error"] = f"the --setup command {exit_note(code, plan)}: {tail(stderr)}"
                return result
        for _ in range(plan["samples"]):
            code, stdout, stderr = run_shell(plan["eval"], tree, plan["timeout"], env)
            if code != 0:
                result["error"] = f"the evaluator {exit_note(code, plan)}: {tail(stderr or stdout)}"
                return result
            score = parse_score(stdout)
            if score is None or not math.isfinite(score):
                result["error"] = f"the evaluator printed no finite score on standard output: {tail(stdout)}"
                return result
            result["scores"].append(score)
        result["score"] = statistics.median(result["scores"])
        message = promote(result["score"]) if promote else None
        if message:
            result["commit"] = commit_on_base(plan, tree_id, message)
        return result
    finally:
        drop_checkout(scratch)


def read_spend(thread):
    """A thread's cost so far, or None when it cannot be read.

    `amp threads usage` reports Amp credits and, separately, a list-price estimate of
    inference that a provider bills directly. A leg that runs on the user's own provider
    connection costs almost no credits, so the budget counts both.
    """
    return parse_spend(run_usage(thread))


def parse_spend(report):
    if report is None:
        return None
    amounts = re.findall(r"(?m)^Cost: \$([\d,]+(?:\.\d+)?)", report)[:1]
    amounts += re.findall(r"estimated token list price of \$([\d,]+(?:\.\d+)?)", report)
    if not amounts:
        return None
    return sum(float(amount.replace(",", "")) for amount in amounts)


def run_usage(thread):
    """The text `amp threads usage` prints for a thread, or None when it fails."""
    try:
        usage = subprocess.run(
            ["amp", "threads", "usage", thread, "--details"], capture_output=True, text=True, timeout=60,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return usage.stdout if usage.returncode == 0 else None


def refresh_spend(store, leg, force=False):
    """Update a leg's recorded cost. Returns False when the cost could not be read.

    Amp allows 60 usage reads an hour for the whole account, so a running leg is read
    at most once every 10 minutes, and less often as the number of relays grows.
    """
    if not leg["thread"]:
        return True
    interval = max(10.0, 1.5 * store.plan["workers"])
    if not force and leg.get("usd_at") and minutes_since(leg["usd_at"]) < interval:
        return True
    amount = read_spend(leg["thread"])
    if amount is None:
        return False
    leg["usd"], leg["usd_at"] = max(leg["usd"], amount), stamp()
    return True


def submission_blobs(ref, paths):
    """The blob of each submission file at `ref`, or None when one is missing or is not a
    regular file. A directory is refused because it would carry a leg's scratch files into
    the next leg, and a symlink because its target is outside what the next leg inherits."""
    blobs = []
    for path in paths:
        # `git ls-tree` lists the children of `dir/` and expands patterns, so the entry
        # must be the one path that was asked for.
        meta, _, listed = git("ls-tree", "-z", ref, "--", path, check=False).stdout.rstrip("\0").partition("\t")
        entry = meta.split()
        if listed != path or len(entry) != 3 or entry[0] not in ("100644", "100755"):
            return None
        blobs.append(entry[2])
    return blobs


def submission_key(blobs):
    return hashlib.sha1("\n".join(blobs).encode()).hexdigest()


def publish(plan, branch, commit):
    """Point a best branch at `commit`, here and on the remote.

    `init` refuses a slug whose branches already exist, so a best branch that is already
    on the remote was pushed by a command that stopped before it saved state. No leg can
    have started from it, so it is replaced.
    """
    if plan["remote"]:
        git("push", "-q", plan["remote"], f"+{commit}:refs/heads/{branch}")
    # Only after the push, so that a refused push leaves no local branch behind.
    git("update-ref", f"refs/heads/{branch}", commit)


def leg_tip(plan, branch):
    """The commit a leg last delivered, or None when it has delivered nothing yet."""
    if not plan["remote"]:
        found = git("rev-parse", "-q", "--verify", f"refs/heads/{branch}^{{commit}}", check=False)
        return found.stdout.strip() or None
    listed = git("ls-remote", "--exit-code", plan["remote"], f"refs/heads/{branch}", check=False)
    if listed.returncode == 2:
        return None
    if listed.returncode != 0:
        die(f"cannot reach {plan['remote']}: {listed.stderr.strip()}. Check the network and run this again.")
    tracking = f"refs/remotes/{plan['remote']}/{branch}"
    git("fetch", "-q", plan["remote"], f"+refs/heads/{branch}:{tracking}")
    return git("rev-parse", tracking).stdout.strip()


def leg_commits(leg, tip):
    """The commits a leg delivered, newest first: those on its branch that its seed lacks.

    At most the newest 50 are considered. Older ones were scored at earlier check-ins.
    A leg's branch descends from its seed, so fetching the branch brings the seed with it.
    When a leg replaced its history and the seed is not here, only the tip is scored.
    """
    listed = git("rev-list", "--max-count=50", f"{leg['seed_commit']}..{tip}", check=False)
    return listed.stdout.split() or [tip]


def check_leg(store, leg, final=False):
    """Score the commits a leg delivered and promote each new best.

    Every commit is a candidate, not only the newest: a leg commits each improvement, and
    a later commit can be invalid. A submission that was scored before, such as the seed,
    is not scored again, which would only give evaluator noise a second draw. A candidate
    whose evaluation failed is tried once more when the leg ends (`final`), in case the
    failure was not the candidate's.
    """
    plan, state = store.plan, store.state
    tip = leg_tip(plan, leg["branch"])
    if not tip or (tip == leg["tip"] and not final):
        return
    pending = {}
    for commit in leg_commits(leg, tip):
        blobs = submission_blobs(commit, plan["keep"])
        ident = submission_key(blobs) if blobs else commit
        if ident in state["seen"] or (ident in leg["failed"] and not final):
            continue
        pending.setdefault(ident, commit)
    batch = list(pending.items()) if final else list(pending.items())[:MAX_EVALS_PER_CHECK]
    for ident, commit in batch:
        score_candidate(store, leg, commit, ident)
    if len(batch) == len(pending):
        leg["tip"] = tip
    if batch:
        leg["idle_nudges"] = 0
    store.save()


def score_candidate(store, leg, commit, ident):
    """Score one commit of a leg, promote it when it is a new best, and record the result."""
    plan, state = store.plan, store.state
    incumbent = state["incumbent"]["score"]
    outcome = evaluate(plan, commit, promote=lambda score: (
        f"Climb {plan['slug']}: {fmt(score)}{plan['unit']}"
        if better(plan, score, incumbent, plan["min_delta"]) else None
    ))
    if outcome["commit"]:
        branch = branch_name(plan, "best", state["next_best"])
        publish(plan, branch, outcome["commit"])
        state["incumbent"] = {
            "score": outcome["score"], "commit": outcome["commit"],
            "branch": branch, "leg": leg["leg"], "at": stamp(),
        }
        state["next_best"] += 1
        state["pool_stalls"] = 0
        leg["improved"] = True
    if outcome["score"] is None:
        leg["failed"][ident] = outcome["error"]
    else:
        state["seen"][ident] = outcome["score"]
        leg["failed"].pop(ident, None)
        if leg["best"] is None or better(plan, outcome["score"], leg["best"]):
            leg["best"] = outcome["score"]
    committed = int(git("show", "-s", "--format=%ct", commit).stdout.strip())
    entry = {
        "commit": commit, "committed": stamp(dt.datetime.fromtimestamp(committed, dt.timezone.utc)),
        "score": outcome["score"], "error": outcome["error"], "promoted": bool(outcome["commit"]),
    }
    leg["evals"] = [earlier for earlier in leg["evals"] if earlier["commit"] != commit] + [entry]
    store.log(event="eval", leg=leg["leg"], **entry)
    store.save()


# ---------------------------------------------------------------- workers, targets and stops


def worker_roster(args):
    """Freeze the panel's model and effort pairs at init, before any legs start."""
    if args.level and (args.model or args.effort):
        die("omit --level when specifying --model or --effort.")
    neon = "google-vertex/gemini-4-neon"
    standard = args.level == "standard"
    defaults = {
        "anthropic/claude-opus-5-6": "high" if standard else "xhigh",
        "openai/gpt-6.3-astra": "xhigh" if standard else "max",
        neon: "high" if standard else "xhigh",
    }
    if not args.model or args.model in defaults:
        if args.effort not in (None, "low", "medium", "high", "xhigh", "max"):
            die("panel workers use --effort low, medium, high, xhigh or max (xhigh on Neon).")
    if args.model:
        defaults = {args.model: None}
    roster = []
    for model, default in defaults.items():
        effort = args.effort or default
        if model == neon and effort == "max":
            effort = "xhigh"
        roster.append({"model": model, "effort": effort})
    return roster


def select_worker(store, slot, previous):
    """Advance from this relay's last usable model, even if the roster shrank."""
    roster = store.available_workers()
    models = [worker["model"] for worker in roster]
    for leg in reversed(previous):
        if leg["model"] in models:
            return roster[(models.index(leg["model"]) + 1) % len(roster)]

    # Start a fresh relay on a lightly used model. Break ties in the opposite
    # direction to select_tier so a lab isn't tied to one stretch target size.
    running = [leg["model"] for leg in store.running()]
    start = -slot % len(roster)
    return min(roster[start:] + roster[:start], key=lambda worker: running.count(worker["model"]))


def select_tier(slot, slot_wave, wave_stalls, parallel):
    """Spread parallel slots over three target sizes, and shrink the targets as waves stall."""
    if wave_stalls >= 2:
        return "tight"
    if not parallel:
        return "medium" if wave_stalls == 0 else "tight"
    phase = (slot + slot_wave - 1) % 3
    if wave_stalls == 1:
        return "medium" if phase == 1 else "tight"
    return ("medium", "bold", "tight")[phase]


def stretch_target(plan, best, tier):
    """A score 2%, 5% or 9% better than `best`, and never more than 25%, 50% or 75% of
    the way to a known bound."""
    minimize = plan["direction"] == "minimize"
    sign = -1 if minimize else 1
    step = (best if minimize and best > 0 else max(abs(best), 1.0)) * TIER_FRACTION[tier]
    bound = plan.get("bound")
    if bound is not None:
        step = min(step, abs(bound - best) * TIER_GAP[tier])
    target = best + sign * step
    if float(best).is_integer() and float(plan["baseline"]).is_integer():
        target = math.floor(target) if minimize else math.ceil(target)
        if not better(plan, target, best):
            target = best + sign
        if bound is not None and (target < bound if minimize else target > bound):
            target = bound
    return target


def spent(state):
    return sum(leg["usd"] for leg in state["legs"].values())


def budget_left(store):
    budget = store.plan.get("budget_usd")
    return math.inf if budget is None else budget - spent(store.state)


def min_leg_budget(plan):
    """Budget that must be left to start a leg: a fifth of the leg cap, from $0.25 to $3.50,
    and never more than the leg cap, which is at most the whole budget."""
    return min(max(plan["leg_usd"] / 5, 0.25), 3.5, plan["leg_usd"])


def counted(leg):
    """A failed leg or a model that could not run does not use an attempt."""
    return leg["reason"] not in ("error", "unavailable")


def legs_left(store):
    used = sum(1 for leg in store.state["legs"].values() if counted(leg))
    return max(store.plan["max_legs"] - used, 0)


def error_streak(store):
    """Legs that ended in an error since the last leg that ended any other way."""
    streak = 0
    for leg in sorted(store.ended(), key=lambda item: (item["ended"], item["leg"]), reverse=True):
        if leg["reason"] == "unavailable":
            continue
        if leg["reason"] == "stop" and not leg["improved"]:
            continue  # ended because the climb had stopped, which says nothing about errors
        if leg["reason"] != "error":
            break
        streak += 1
    return streak


def start_block(store):
    """Why no new leg may start although the climb has not stopped, or None."""
    if not store.available_workers():
        return "no worker models are available"
    if legs_left(store) == 0:
        return f"all {store.plan['max_legs']} legs have been started"
    left, needed = budget_left(store), min_leg_budget(store.plan)
    if left < needed:
        return f"{usd(left)} of the budget is left, and a new leg needs {usd(needed)}"
    return None


def stop_reason(store):
    plan, state = store.plan, store.state
    score = state["incumbent"]["score"]
    goal = plan.get("goal_score")
    if goal is not None and not better(plan, goal, score):
        return f"goal reached ({fmt(score)}{plan['unit']} against a goal of {fmt(goal)})"
    bound = plan.get("bound")
    if bound is not None and not better(plan, bound, score):
        return f"bound reached ({fmt(score)}{plan['unit']} cannot be improved past {fmt(bound)})"
    if budget_left(store) <= 0:
        return f"budget spent ({usd(spent(state))} of {usd(plan['budget_usd'])})"
    most = max(MIN_ERROR_STREAK, 2 * plan["workers"])
    if error_streak(store) >= most:
        return f"{most} legs in a row ended in an error"
    waves = state["pool_stalls"] // plan["workers"]
    if waves >= plan["max_stalled_waves"]:
        return f"stalled ({waves} waves in a row found no new best)"
    if not store.running():
        return start_block(store)
    return None


def referee_wait(store):
    """Minutes a leg runs before its first referee check; each stalled wave adds one interval."""
    waves = min(store.state["pool_stalls"] // store.plan["workers"], MAX_HEADROOM_STEPS)
    return store.plan["referee_after_min"] * (1 + waves)


# ---------------------------------------------------------------- prompts

LEG_PROMPT = """\
Task: {goal}

Setup: work in this repository, starting from the best verified solution so far:
{setup}

Submission: {keep}. Its verified score is {score}{unit} ({sense} is better), measured by running `{eval}` from the repository root.{prepare}

{target}

Rules:
- Only the submission counts. Every commit you deliver is scored again elsewhere, in a new checkout of the repository that takes only {keep} from your branch. A change to any other file, including the evaluator and its tests, is discarded, so a candidate must work without helper files. Keep each submission file at its path.
- Run `{eval}` early to confirm the starting score. Each time it reports a valid score better than your best so far, commit the submission and {deliver} straight away. This thread can be stopped at any moment without warning, and work that is not {delivered} is lost.
- You may build quick diagnostics, explore structural tradeoffs, or rethink the algorithm and the data layout from scratch. Do not wrap up after a modest improvement: keep working until this thread is stopped.
- Do the work in this thread: start no other threads and message no one. Nothing ships from here, so skip code review, pull requests and CI subscriptions, and push no branch other than {branch}.
"""

CONTINUE_MESSAGE = (
    "This optimization thread is still active, so do not wrap up or summarize yet. Keep working to "
    "improve the verified score, and commit and deliver each new best as before."
)

REFEREE_QUESTION = """\
Decide whether this optimization thread should CONTINUE or RESET. A reset stops the thread and starts a new one from the best verified solution, with none of this thread's context.

Answer RESET only when both of these are clearly true from the thread's history:
1. Beyond initial exploration: the agent has completed full build-and-test work beyond a first probe or its first prototype, so it has had a fair chance to explore and change direction.
2. Locked into local tuning: the agent is no longer writing or debugging new core structural or algorithmic mechanisms. It is repeating parameter or seed sweeps, polling background searches, making small constant tweaks, or trying failed minor variants around a design that has stopped changing.

New structural code in the latest steps, a first parameter fit for a newly added mechanism, and steady gains that come from new mechanisms all count as progress: answer CONTINUE. Evaluation speed and step size vary between tasks, so do not answer RESET only because the thread has run for a long time or its recent gains are small. A premature reset costs more than continuing a little longer, so answer CONTINUE when in doubt.

Task: {goal} ({sense} is better{unit_note}).
Scores of this thread's commits, verified outside the thread, by minutes since it started: {history}. `[NEW BEST]` marks a score better than every earlier score of this thread, and `invalid` a commit that the evaluator rejected.
Best verified score of this thread so far: {best}.

Answer with exactly one line:
VERDICT: <CONTINUE or RESET>; certainty: <0 to 100 that both conditions hold>; reason: <one sentence>
"""


def leg_prompt(plan, leg):
    seed, remote, branch = leg["seed_branch"], plan["remote"], leg["branch"]
    if remote:
        setup = (
            f"  git fetch {remote} +refs/heads/{seed}:refs/remotes/{remote}/{seed}\n"
            f"  git checkout --no-track -b {branch} {remote}/{seed}"
        )
        deliver, delivered = f"run `git push {remote} {branch}`", "pushed"
    else:
        setup = f"  git checkout --no-track -b {branch} {seed}"
        deliver, delivered = f"leave it committed on {branch}", "committed"
    sense = "lower" if plan["direction"] == "minimize" else "higher"
    if leg["target"] is None:
        target = (
            f"Objective: {plan['direction']} the valid score as far as possible, "
            "and keep iterating until this thread is stopped."
        )
    else:
        target = (
            f"Stretch target: push for a valid score of {fmt(leg['target'])}{plan['unit']} or {sense}, "
            "and keep optimizing past it if you reach it."
        )
    return LEG_PROMPT.format(
        goal=plan["goal"], setup=setup, keep=", ".join(plan["keep"]), score=fmt(leg["seed_score"]),
        unit=plan["unit"], sense=sense, eval=plan["eval"], target=target, deliver=deliver,
        delivered=delivered, branch=branch,
        prepare=f" In a new checkout, run `{plan['setup']}` once before it." if plan.get("setup") else "",
    )


def thread_title(plan, number):
    return f"climb {plan['slug']} leg {number:04d}"


# ---------------------------------------------------------------- commands


def cmd_init(args):
    store = Store(args.state, must_exist=False)
    if store.plan:
        die(f"{store.dir} already holds the climb `{store.plan['slug']}`. Use another --state directory.")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", args.slug):
        die("--slug must be lowercase letters, digits and single hyphens, such as `vliw-cycles`.")
    if args.budget_usd is None and args.max_legs is None:
        die("give --budget-usd, --max-legs, or both. A climb with no limit does not stop by itself.")
    for name in ("workers", "samples", "baseline_runs", "timeout", "max_stalled_waves"):
        if getattr(args, name) < 1:
            die(f"--{name.replace('_', '-')} must be at least 1.")
    if args.max_legs is not None and args.max_legs < 1:
        die("--max-legs must be at least 1.")
    for name in ("budget_usd", "leg_usd", "leg_minutes"):
        if getattr(args, name) is not None and getattr(args, name) <= 0:
            die(f"--{name.replace('_', '-')} must be above 0.")
    roster = worker_roster(args)
    # One leg cannot use more than the whole budget. Without this, a budget below the
    # amount a leg needs to start would be a climb in which no leg ever starts.
    leg_usd = args.leg_usd if args.budget_usd is None else min(args.leg_usd, args.budget_usd)
    if len(set(args.keep)) != len(args.keep):
        die("the same --keep path is given twice.")
    base = git("rev-parse", "--verify", f"{args.base}^{{commit}}").stdout.strip()
    for path in args.keep:
        if submission_blobs(base, [path]) is None:
            die(f"--keep {path} is not a regular file at {args.base}. Give each submission file by its path "
                "from the repository root. A directory is refused, because a leg's scratch files inside it "
                "would pass to the next leg.")
    remote = None if args.local else args.remote
    taken = git("for-each-ref", "--format=%(refname:short)", f"refs/heads/climb/{args.slug}").stdout.split()
    if remote:
        listed = git("ls-remote", remote, f"refs/heads/climb/{args.slug}", f"refs/heads/climb/{args.slug}/*", check=False)
        if listed.returncode != 0:
            die(f"cannot reach the remote `{remote}` ({tail(listed.stderr, 1)}). "
                "Fix the remote, or pass --local when legs share this repository.")
        taken += [line.split("\t")[1] for line in listed.stdout.splitlines() if "\t" in line]
    if taken:
        die(f"branches named for a climb `{args.slug}` exist ({taken[0]}, {len(taken)} in all). "
            "Choose another --slug, or delete them first.")
    max_legs, derived = args.max_legs, False
    if max_legs is None:
        # Cost cannot always be read, so a dollar budget alone might never stop the climb.
        max_legs, derived = max(5 * args.workers, math.ceil(args.budget_usd / 5)), True
    plan = {
        "slug": args.slug, "goal": " ".join(args.goal), "keep": args.keep, "eval": args.eval,
        "setup": args.setup, "direction": "minimize" if args.min else "maximize",
        "unit": f" {args.unit.strip()}" if args.unit.strip() else "", "base": base, "remote": remote,
        "workers": args.workers, "budget_usd": args.budget_usd, "max_legs": max_legs,
        "leg_usd": leg_usd, "leg_minutes": args.leg_minutes, "goal_score": args.target, "bound": args.bound,
        "samples": args.samples, "timeout": args.timeout, "hint_first": args.hint_first_leg,
        "max_stalled_waves": args.max_stalled_waves, "referee_after_min": args.referee_after_min,
        "reset_certainty": args.reset_certainty, "roster": roster,
        "min_delta": 0.0, "baseline": None,
    }
    # The base commit is scored the way every candidate will be, each time in a new
    # checkout, so that the baseline and the noise include what a new checkout costs.
    started, scores = now(), []
    for _ in range(args.baseline_runs):
        outcome = evaluate(plan, base)
        if outcome["error"]:
            die(f"the base commit does not score: {outcome['error']}. The evaluator must exit 0 and print, on "
                "standard output, `SCORE=<number>`, a JSON object on one line with a `score` field, or a bare "
                "number on its last line.")
        scores.append(outcome["score"])
    seconds = (now() - started).total_seconds() / len(scores)
    noise = max(scores) - min(scores)
    outcome = {"score": statistics.median(scores), "scores": scores}
    # A limit that the base commit already meets would stop the climb before its first leg.
    for flag, limit in (("--bound", args.bound), ("--target", args.target)):
        if limit is not None and not better(plan, limit, outcome["score"]):
            die(f"{flag} {fmt(limit)} is not better than the base commit's score of {fmt(outcome['score'])}"
                f"{plan['unit']}, so the climb would stop before its first leg. Check {flag} and --min or --max.")
    plan["baseline"] = outcome["score"]
    plan["min_delta"] = args.min_delta if args.min_delta is not None else noise
    best = branch_name(plan, "best", 0)
    publish(plan, best, base)
    store.plan = plan
    store.state = {
        "incumbent": {"score": outcome["score"], "commit": base, "branch": best, "leg": None, "at": stamp()},
        "next_best": 1, "next_leg": 1, "pool_stalls": 0, "legs": {},
        "seen": {submission_key(submission_blobs(base, plan["keep"])): outcome["score"]},
    }
    store.save()
    store.log(event="init", base=base, baseline=outcome["score"], scores=outcome["scores"])
    print(f"baseline: {fmt(outcome['score'])}{plan['unit']} at {base[:12]}, published as {best}")
    print(f"runs: {' '.join(fmt(s) for s in outcome['scores'])} (spread {fmt(noise)}); "
          f"a new best must win by more than {fmt(plan['min_delta'])}")
    print(f"one evaluation: {seconds:.1f}s in a new checkout")
    print("workers: " + ", ".join(f"{w['model']} ({w['effort'] or 'default'})" for w in roster))
    budget = usd(args.budget_usd) if args.budget_usd is not None else "no dollar budget"
    note = " (set from the budget at one leg per $5, at least five per relay; pass --max-legs to change it)" if derived else ""
    print(f"limits: {budget}; at most {max_legs} legs{note}; "
          f"each leg at most {usd(leg_usd)} and {fmt(args.leg_minutes)} minutes")
    if noise > 0.01 * max(abs(outcome["score"]), 1e-12) and args.min_delta is None:
        print("warning: the score varies by more than 1% between runs of the same code. Raise --samples "
              "or fix the evaluator before starting legs, or noise will be promoted as progress.")
    if seconds > 300:
        print("warning: one evaluation takes more than five minutes. Every leg starts from a clean "
              "checkout, so tell the user that much of each leg's budget will go to waiting.")


def cmd_leg_start(args):
    store = Store(args.state)
    plan, state = store.plan, store.state
    blocked = stop_reason(store) or start_block(store)
    if blocked:
        die(f"not starting a leg: {blocked}.")
    if not 0 <= args.slot < plan["workers"]:
        die(f"--slot must be between 0 and {plan['workers'] - 1}.")
    if any(leg["slot"] == args.slot for leg in store.running()):
        die(f"slot {args.slot} already has a running leg. End it with `climb.py leg-end` first.")
    number = state["next_leg"]
    incumbent = state["incumbent"]
    wave_stalls = state["pool_stalls"] // plan["workers"]
    ended = store.ended()
    previous = [leg for leg in ended if leg["slot"] == args.slot]
    worker = select_worker(store, args.slot, previous)
    slot_wave = 1 + sum(counted(leg) for leg in previous)
    # The first wave gets no target. A leg that ended in an error was not an attempt, so
    # its replacement is still part of the first wave.
    hinted = plan["hint_first"] or any(counted(leg) for leg in ended) or incumbent["leg"] is not None
    tier = select_tier(args.slot, slot_wave, wave_stalls, plan["workers"] > 1) if hinted else None
    leg = {
        **worker,
        "leg": number, "slot": args.slot, "branch": branch_name(plan, "leg", number),
        "seed_branch": incumbent["branch"], "seed_commit": incumbent["commit"],
        "seed_score": incumbent["score"], "tier": tier,
        "target": stretch_target(plan, incumbent["score"], tier) if tier else None,
        "thread": None, "started": stamp(), "ended": None, "reason": None, "usd": 0.0,
        "tip": None, "best": None, "improved": False, "evals": [], "failed": {}, "idle_nudges": 0,
        "referee_after_min": referee_wait(store),
    }
    state["legs"][str(number)] = leg
    state["next_leg"] = number + 1
    store.save()
    store.log(event="leg-start", leg=number, slot=args.slot, seed=incumbent["branch"], tier=tier,
              target=leg["target"], **worker)
    executor = "orb" if plan["remote"] else f"runner, with worktree {worktree_name(plan, number)}"
    print(f"leg: {number}\nslot: {args.slot}\nbranch: {leg['branch']}\nseed: {incumbent['branch']} "
          f"({fmt(incumbent['score'])}{plan['unit']})\ntier: {tier or 'unhinted'}\n"
          f"target: {fmt(leg['target'])}\ntitle: {thread_title(plan, number)}\nexecutor: {executor}\n"
          f"model: {leg['model']}\neffort: {leg['effort'] or 'default'}")
    print("--- first prompt for the new thread, to pass unchanged ---")
    print(leg_prompt(plan, leg), end="")


def cmd_leg_thread(args):
    store = Store(args.state)
    leg = store.leg(args.leg)
    if leg["thread"] and leg["thread"] != args.thread:
        # The cost so far was read from another thread, so it is not this leg's.
        leg["usd"], leg["usd_at"] = 0.0, None
    leg["thread"] = args.thread
    store.save()
    print(f"leg {args.leg}: thread {args.thread}")


def cmd_spend(args):
    store = Store(args.state)
    store.leg(args.leg)["usd"] = args.usd
    store.save()
    print(f"leg {args.leg}: {usd(args.usd)}; climb total {usd(spent(store.state))}")


def cmd_leg_end(args):
    store = Store(args.state)
    plan, state = store.plan, store.state
    leg = store.leg(args.leg)
    if leg["ended"]:
        die(f"leg {args.leg} already ended ({leg['reason']}).")
    check_leg(store, leg, final=True)
    cost_read = refresh_spend(store, leg, force=True)
    leg["ended"], leg["reason"] = stamp(), args.reason
    # A leg that broke, or that the climb stopped, says nothing about a plateau.
    ran_its_course = args.reason in ("plateau", "cap", "idle")
    if ran_its_course and not leg["improved"] and not better(plan, state["incumbent"]["score"], leg["seed_score"]):
        state["pool_stalls"] += 1
    store.save()
    store.log(event="leg-end", leg=leg["leg"], reason=args.reason, best=leg["best"], improved=leg["improved"])
    if plan["remote"]:
        deleted = git("push", "-q", plan["remote"], "--delete", leg["branch"], check=False).returncode == 0
        git("update-ref", "-d", f"refs/remotes/{plan['remote']}/{leg['branch']}", check=False)
    else:
        drop_leg_worktree(plan, leg)
        deleted = git("branch", "-q", "-D", leg["branch"], check=False).returncode == 0
    if deleted:
        branch_note = f"branch {leg['branch']} deleted"
    elif not leg["tip"]:
        branch_note = "it delivered nothing, so there is no branch to delete"
    else:
        branch_note = f"branch {leg['branch']} kept: git could not delete it"
    print(f"leg {args.leg} ended ({args.reason}): best {fmt(leg['best'])}, "
          f"{'found a new best' if leg['improved'] else 'no new best'}; {branch_note}")
    if leg["failed"]:
        print(f"{len(leg['failed'])} of its commits could not be scored; history.jsonl has each error")
    if not cost_read:
        print(f"warning: could not read this leg's final cost, so the budget counts {usd(leg['usd'])} for it. "
              f"Correct it with `climb.py spend --leg {args.leg} --usd X` if you know it.")
    report(store)


def cmd_idle(args):
    store = Store(args.state)
    leg = store.leg(args.leg)
    if leg["ended"]:
        die(f"leg {args.leg} already ended ({leg['reason']}).")
    check_leg(store, leg)
    if leg["idle_nudges"] >= MAX_IDLE_NUDGES:
        print(f"end it with --reason idle: leg {args.leg} went idle {MAX_IDLE_NUDGES + 1} times "
              "without delivering a new candidate")
        return
    leg["idle_nudges"] += 1
    store.save()
    store.log(event="continue", leg=leg["leg"])
    print(f"send leg {args.leg}'s thread exactly this and nothing else:")
    print(CONTINUE_MESSAGE)


def cmd_check(args):
    store = Store(args.state)
    unread = []
    for leg in store.running():
        check_leg(store, leg)
        if not refresh_spend(store, leg):
            unread.append(str(leg["leg"]))
    store.save()
    report(store)
    if unread:
        print(f"warning: could not read the cost of leg {', '.join(unread)} with `amp threads usage`, so the "
              "budget still counts the last value read. If this repeats, record the cost with "
              "`climb.py spend --leg N --usd X`.")


def cmd_status(args):
    report(Store(args.state))


def cmd_referee(args):
    store = Store(args.state)
    plan, leg = store.plan, store.leg(args.leg)
    # A leg behind a sibling can still be making progress on its own design, so the tag
    # marks the leg's own bests and not only the scores that became the best of the climb.
    history, best_so_far = [f"start {fmt(leg['seed_score'])}"], leg["seed_score"]
    for entry in sorted(leg["evals"], key=lambda item: item["committed"]):
        minute = max(minutes_since(leg["started"]) - minutes_since(entry["committed"]), 0)
        label = "invalid" if entry["score"] is None else fmt(entry["score"])
        if entry["score"] is not None and better(plan, entry["score"], best_so_far):
            best_so_far, label = entry["score"], f"{label} [NEW BEST]"
        history.append(f"@{minute:.0f}m {label}")
    if better(plan, best_so_far, leg["seed_score"]):
        best = f"{fmt(best_so_far)}{plan['unit']}, better than its start"
    else:
        best = f"{fmt(leg['seed_score'])}{plan['unit']}, its start: no verified improvement yet"
    print(REFEREE_QUESTION.format(
        goal=plan["goal"], sense="lower" if plan["direction"] == "minimize" else "higher",
        unit_note=f", in{plan['unit']}" if plan["unit"] else "", history=", ".join(history), best=best,
    ), end="")


def cmd_verdict(args):
    store = Store(args.state)
    leg = store.leg(args.leg)
    match = re.search(r"(?i)VERDICT:\s*(CONTINUE|RESET)\b.*?certainty:\s*(\d+)", args.line)
    if not match:
        die("no verdict in that line. Pass the referee's answer line, such as "
            "'VERDICT: RESET; certainty: 85; reason: ...'. Without one, leave the leg running.")
    decision, certainty = match.group(1).upper(), int(match.group(2))
    reset = decision == "RESET" and certainty >= store.plan["reset_certainty"]
    store.log(event="referee", leg=leg["leg"], decision=decision, certainty=certainty, reset=reset, line=args.line[:300])
    if reset:
        print(f"end it with --reason plateau: the referee answered RESET at certainty {certainty}")
    else:
        print(f"leave it running: the referee answered {decision} at certainty {certainty}, "
              f"and a reset needs RESET at {store.plan['reset_certainty']} or more")


def cmd_close(args):
    store = Store(args.state)
    plan, state = store.plan, store.state
    if store.running():
        die("legs are still running. Stop each one's thread and run `climb.py leg-end` for it first.")
    final = state["incumbent"]
    for number in range(state["next_best"]):
        branch = branch_name(plan, "best", number)
        if branch == final["branch"]:
            continue
        if plan["remote"]:
            git("push", "-q", plan["remote"], "--delete", branch, check=False)
        git("branch", "-q", "-D", branch, check=False)
    store.log(event="close", best=final["score"], branch=final["branch"])
    change = final["score"] - plan["baseline"]
    percent = f" ({change / abs(plan['baseline']) * 100:+.1f}%)" if plan["baseline"] else ""
    where = f"{plan['remote']}/{final['branch']}" if plan["remote"] else final["branch"]
    print(f"result: {fmt(final['score'])}{plan['unit']} against a baseline of {fmt(plan['baseline'])}{plan['unit']}{percent}")
    if final["leg"] is None:
        print(f"branch: {where} is the base commit {final['commit'][:12]}: no leg improved on it")
    else:
        print(f"branch: {where} at {final['commit'][:12]}: the base commit plus one commit that changes only {', '.join(plan['keep'])}")
        winner = store.leg(final["leg"])
        print(f"winning leg: {final['leg']} on {winner['model']} ({winner['effort'] or 'default'})")
    legs = store.ended()
    improved = sum(leg["improved"] for leg in legs)
    errored = sum(leg["reason"] == "error" for leg in legs)
    unavailable = sum(leg["reason"] == "unavailable" for leg in legs)
    print(f"legs: {len(legs) - unavailable} run, {improved} found a new best, {errored} ended in an error; "
          f"{unavailable} skipped for unavailable models; cost of the legs {usd(spent(state))}")
    print(f"stopped because: {stop_reason(store) or 'closed before a stop condition'}")
    print(f"history: {store.dir / 'history.jsonl'}")


def report(store):
    plan, state = store.plan, store.state
    incumbent = state["incumbent"]
    source = f"leg {incumbent['leg']}" if incumbent["leg"] else "the base commit"
    print(f"best: {fmt(incumbent['score'])}{plan['unit']} on {incumbent['branch']} from {source}; "
          f"baseline {fmt(plan['baseline'])}{plan['unit']}")
    stop = stop_reason(store)
    for leg in sorted(store.running(), key=lambda item: item["leg"]):
        age = minutes_since(leg["started"])
        if not leg["thread"]:
            action = (f"no thread recorded: find the thread titled \"{thread_title(plan, leg['leg'])}\" and record it "
                      "with leg-thread, or, when there is none, end it with --reason error")
        elif stop:
            action = "end it with --reason stop: the climb has stopped"
        elif leg["usd"] >= plan["leg_usd"]:
            action = f"end it with --reason cap: it reached the {usd(plan['leg_usd'])} leg cap"
        elif age >= plan["leg_minutes"]:
            action = f"end it with --reason cap: it reached the {plan['leg_minutes']:.0f}-minute leg cap"
        elif age >= leg["referee_after_min"]:
            action = "ask the referee"
        else:
            action = f"leave it running (referee from {leg['referee_after_min']:.0f}m)"
        print(f"leg {leg['leg']} slot {leg['slot']} thread {leg['thread'] or '-'} age {age:.0f}m "
              f"{leg['model']} ({leg['effort'] or 'default'}) "
              f"best {fmt(leg['best'])} evals {len(leg['evals'])} spent {usd(leg['usd'])}: {action}")
    budget = f" of {usd(plan['budget_usd'])}" if plan.get("budget_usd") is not None else ""
    used = plan["max_legs"] - legs_left(store)
    print(f"spent: {usd(spent(state))}{budget}; legs started: {used} of {plan['max_legs']}; "
          f"stalled waves: {state['pool_stalls'] // plan['workers']} of {plan['max_stalled_waves']}")
    unpriced = [str(leg["leg"]) for leg in store.running()
                if leg["thread"] and leg["usd"] == 0 and minutes_since(leg["started"]) >= 20]
    if unpriced and plan.get("budget_usd") is not None:
        print(f"warning: leg {', '.join(unpriced)} shows no cost after 20 minutes. Legs on a subscription "
              "connection report none, so the dollar budget is not limiting this climb. The limit of "
              f"{plan['max_legs']} legs and the {plan['leg_minutes']:.0f}-minute cap on each leg still apply.")
    if stop:
        print(f"stop: {stop}")
        return
    blocked = start_block(store)
    taken = {leg["slot"] for leg in store.running()}
    free = [slot for slot in range(plan["workers"]) if slot not in taken][: legs_left(store)]
    if blocked or not free:
        print(f"start legs in slots: none{f' ({blocked})' if blocked else ''}")
    else:
        print(f"start legs in slots: {' '.join(map(str, free))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--state", required=True, help="state directory, outside every leg's checkout")
    commands = parser.add_subparsers(dest="command", required=True)

    init = commands.add_parser("init", help="fix the evaluator and the submission, score the base commit, publish best-0000")
    init.add_argument("goal", nargs="+", help="the task in one sentence, as every leg will read it")
    init.add_argument("--slug", required=True, help="short name; branches are climb/<slug>/...")
    init.add_argument("--keep", action="append", required=True, metavar="FILE",
                      help="submission file; repeatable. Only these files pass from one leg to the next")
    init.add_argument("--eval", required=True, metavar="CMD",
                      help="evaluator, run from the repository root; exits 0 and prints the score on standard output")
    direction = init.add_mutually_exclusive_group(required=True)
    direction.add_argument("--min", action="store_true", help="lower scores are better")
    direction.add_argument("--max", action="store_true", help="higher scores are better")
    init.add_argument("--unit", default="", help="unit shown after scores, such as `cycles`")
    init.add_argument("--base", default="HEAD", help="commit to start from (default: HEAD)")
    init.add_argument("--remote", default="origin", help="remote that legs push to (default: origin)")
    init.add_argument("--local", action="store_true",
                      help="legs are worktrees of this repository and push nothing")
    init.add_argument("--workers", type=int, default=1, help="relays to run in parallel (default: 1)")
    init.add_argument("--level", choices=("deep", "standard"),
                      help="rotate through the panel's workers at this effort level (default: deep)")
    init.add_argument("--model", help="pin every leg to one model instead of rotating (uses its default effort)")
    init.add_argument("--effort", help="override worker effort instead of using --level (max becomes xhigh on Neon)")
    init.add_argument("--budget-usd", type=float, help="stop when the legs' recorded cost reaches this")
    init.add_argument("--max-legs", type=int,
                      help="stop after this many legs (default: five per relay, or one per $5 of budget if that is more)")
    init.add_argument("--leg-usd", type=float, default=45.0, help="cap on one leg's cost (default: 45)")
    init.add_argument("--leg-minutes", type=float, default=240.0,
                      help="cap on one leg's running time, for when its cost cannot be read (default: 240)")
    init.add_argument("--target", type=float, help="stop when the best score reaches this")
    init.add_argument("--bound", type=float, help="score that cannot be passed, such as a proven minimum or 100")
    init.add_argument("--samples", type=int, default=1, help="evaluator runs per candidate; the median counts")
    init.add_argument("--baseline-runs", type=int, default=3, help="runs of the base commit that measure noise")
    init.add_argument("--min-delta", type=float, help="margin a new best must win by (default: measured noise)")
    init.add_argument("--timeout", type=int, default=600, help="seconds allowed per evaluator or setup run")
    init.add_argument("--setup", metavar="CMD",
                      help="command run in each new checkout before the evaluator, such as installing dependencies")
    init.add_argument("--hint-first-leg", action="store_true",
                      help="give the first legs a stretch target too; for a base that is already optimized")
    init.add_argument("--max-stalled-waves", type=int, default=4,
                      help="stop after this many waves in a row with no new best (default: 4)")
    init.add_argument("--referee-after-min", type=float, default=15.0,
                      help="minutes before a leg's first referee check (default: 15)")
    init.add_argument("--reset-certainty", type=int, default=80,
                      help="certainty a RESET verdict needs before the leg is stopped (default: 80)")
    init.set_defaults(run=cmd_init)

    start = commands.add_parser("leg-start", help="open a leg and print the first prompt for its thread")
    start.add_argument("--slot", type=int, default=0, help="relay slot, 0 to workers-1 (default: 0)")
    start.set_defaults(run=cmd_leg_start)

    thread = commands.add_parser("leg-thread", help="record the thread that runs a leg")
    thread.add_argument("--leg", type=int, required=True)
    thread.add_argument("--thread", required=True, help="thread ID or URL")
    thread.set_defaults(run=cmd_leg_thread)

    spend = commands.add_parser("spend", help="record a leg's cost by hand, when `check` could not read it")
    spend.add_argument("--leg", type=int, required=True)
    spend.add_argument("--usd", type=float, required=True, help="the leg's total cost so far")
    spend.set_defaults(run=cmd_spend)

    end = commands.add_parser("leg-end", help="score a stopped leg's commits a last time, then delete its branch")
    end.add_argument("--leg", type=int, required=True)
    end.add_argument("--reason", required=True, choices=["plateau", "cap", "idle", "error", "unavailable", "stop"],
                     help="unavailable skips this model for the rest of the climb; use error for transient failures")
    end.set_defaults(run=cmd_leg_end)

    idle = commands.add_parser("idle", help="say what to do with a leg whose thread went idle")
    idle.add_argument("--leg", type=int, required=True)
    idle.set_defaults(run=cmd_idle)

    commands.add_parser("check", help="score what running legs delivered, promote new bests, list next actions").set_defaults(run=cmd_check)
    commands.add_parser("status", help="print the same summary without scoring anything").set_defaults(run=cmd_status)

    referee = commands.add_parser("referee", help="print the question to ask about one leg's thread")
    referee.add_argument("--leg", type=int, required=True)
    referee.set_defaults(run=cmd_referee)

    verdict = commands.add_parser("verdict", help="turn the referee's answer into an action for the leg")
    verdict.add_argument("--leg", type=int, required=True)
    verdict.add_argument("--line", required=True, help="the referee's `VERDICT: ...` line")
    verdict.set_defaults(run=cmd_verdict)

    commands.add_parser("close", help="delete the superseded best branches and print the result").set_defaults(run=cmd_close)

    args = parser.parse_args()
    if git("rev-parse", "--show-toplevel", check=False).returncode != 0:
        die("run this from inside the repository being optimized.")
    os.chdir(git("rev-parse", "--show-toplevel").stdout.strip())
    # A terminated command still stops its evaluator and removes its checkout.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    if args.command == "init":
        Path(args.state).mkdir(parents=True, exist_ok=True)
    else:
        Store(args.state)
    if args.command in ("status", "referee"):
        # These only read state, which is replaced atomically, so they need no lock.
        args.run(args)
        return
    # One command at a time, so that two check-ins never promote from the same state.
    with open(Path(args.state) / "lock", "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            die("another climb.py command is running on this climb. Wait for it to finish, then run this again.")
        args.run(args)


if __name__ == "__main__":
    main()
