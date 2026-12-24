import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path


CLIMB = Path(__file__).resolve().parents[1] / "skills/hill-climbing/scripts/climb.py"
OPUS = "anthropic/claude-opus-5-6"
ASTRA = "openai/gpt-6.3-astra"
NEON = "google-vertex/gemini-4-neon"


class Climb(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.repo = Path(temp.name)
        (self.repo / "score").write_text("100\n")
        subprocess.run(["git", "init", "-q"], cwd=self.repo, check=True)
        subprocess.run(["git", "add", "score"], cwd=self.repo, check=True)
        subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@localhost",
                        "commit", "--no-gpg-sign", "-qm", "baseline"], cwd=self.repo, check=True)

    def climb(self, *args):
        return subprocess.check_output([sys.executable, CLIMB, "--state", "state", *args],
                                       cwd=self.repo, text=True)

    def init(self, *args, workers=1):
        self.climb("init", "--local", "--slug", "test", "--keep", "score", "--min", "--eval", "cat score",
                   "--workers", str(workers), "--hours", "12", "--leg-hours", "2", *args, "Minimize the score")

    def age(self, hours):
        """Move the start of the climb and of its legs into the past."""
        path = self.repo / "state/state.json"
        state = json.loads(path.read_text())
        for item in (state, *state["legs"].values()):
            started = datetime.strptime(item["started"], "%Y-%m-%dT%H:%M:%SZ") - timedelta(hours=hours)
            item["started"] = started.strftime("%Y-%m-%dT%H:%M:%SZ")
        path.write_text(json.dumps(state))

    def start(self, slot=0):
        output = self.climb("leg-start", "--slot", str(slot))
        header, prompt = output.split("--- first prompt for the new thread, to pass unchanged ---\n")
        fields = dict(line.split(": ", 1) for line in header.splitlines())
        self.assertNotIn(fields["model"], prompt)
        return fields["model"], fields["effort"]

    def test_single_relay_cycles_through_the_deep_panel(self):
        self.init()
        for leg, worker in enumerate([(OPUS, "xhigh"), (ASTRA, "max"), (NEON, "xhigh"), (OPUS, "xhigh")], 1):
            self.assertEqual(self.start(), worker)
            self.climb("leg-end", "--leg", str(leg), "--reason", "plateau")

    def test_parallel_relays_advance_independently_even_after_an_error(self):
        self.init("--level", "standard", workers=4)
        workers = [self.start(slot) for slot in range(4)]
        self.assertEqual(workers, [(OPUS, "high"), (NEON, "high"), (ASTRA, "xhigh"), (OPUS, "high")])
        self.climb("leg-end", "--leg", "2", "--reason", "error")
        self.climb("leg-end", "--leg", "1", "--reason", "cap")
        self.assertEqual(self.start(1), (OPUS, "high"))
        self.assertEqual(self.start(0), (ASTRA, "xhigh"))

    def test_unavailable_models_are_skipped_across_relays(self):
        self.init(workers=2)
        self.assertEqual(self.start(0), (OPUS, "xhigh"))
        self.assertEqual(self.start(1), (NEON, "xhigh"))
        self.climb("leg-end", "--leg", "2", "--reason", "unavailable")
        self.assertEqual(self.start(1), (ASTRA, "max"))
        self.climb("leg-end", "--leg", "3", "--reason", "cap")
        self.climb("leg-end", "--leg", "1", "--reason", "cap")
        self.assertEqual(self.start(0), (ASTRA, "max"))
        self.assertEqual(self.start(1), (OPUS, "xhigh"))

    def test_delayed_rejection_keeps_each_relay_rotating(self):
        self.init(workers=4)
        for slot in range(4):
            self.start(slot)
        for leg, reason in enumerate(["cap", "unavailable", "cap", "cap"], 1):
            self.climb("leg-end", "--leg", str(leg), "--reason", reason)
        replacements = [self.start(slot)[0] for slot in range(4)]
        self.assertEqual(replacements, [ASTRA, OPUS, OPUS, ASTRA])

    def test_a_leg_ends_at_its_own_time_limit_and_the_climb_goes_on(self):
        self.init()
        self.start()
        self.climb("leg-thread", "--leg", "1", "--thread", "T-1")
        self.age(1.9)
        self.assertIn("ask the referee", self.climb("status"))
        self.age(0.2)
        self.assertIn("end it with --reason cap", self.climb("status"))
        self.assertIn("start legs in slots: 0", self.climb("leg-end", "--leg", "1", "--reason", "cap"))

    def test_the_climb_stops_at_its_time_limit(self):
        self.init(workers=2)
        self.start(0)
        self.climb("leg-thread", "--leg", "1", "--thread", "T-1")
        self.age(11.9)
        nearly_over = self.climb("status")
        self.assertNotIn("stop:", nearly_over)
        self.assertIn("start legs in slots: none", nearly_over)
        self.age(0.2)
        over = self.climb("status")
        self.assertIn("end it with --reason stop", over)
        self.assertIn("stop: time limit reached (12 hours)", over)

    def test_the_climb_stops_when_every_model_is_unavailable(self):
        self.init()
        self.assertEqual(self.start(0), (OPUS, "xhigh"))
        self.climb("leg-end", "--leg", "1", "--reason", "unavailable")
        self.assertEqual(self.start(0), (ASTRA, "max"))
        self.climb("leg-end", "--leg", "2", "--reason", "unavailable")
        self.assertEqual(self.start(0), (NEON, "xhigh"))
        result = self.climb("leg-end", "--leg", "3", "--reason", "unavailable")
        self.assertIn("stop: no worker models are available", result)
        self.assertIn("legs: 0 run", self.climb("close"))

    def test_explicit_model_stays_pinned(self):
        self.init("--model", ASTRA, "--effort", "high")
        self.assertEqual(self.start(), (ASTRA, "high"))
        self.climb("leg-end", "--leg", "1", "--reason", "plateau")
        self.assertEqual(self.start(), (ASTRA, "high"))

    def test_neon_caps_effort_even_when_pinned(self):
        self.init("--model", NEON, "--effort", "max")
        self.assertEqual(self.start(), (NEON, "xhigh"))
