#!/usr/bin/env python3
"""Regression tests for reply_gate.py. """
import copy, json, subprocess, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from reply_gate import check, uncovered

MSG = "Pull the logs from my phone. Never tell me it can't be done without trying. The last run was Tuesday."
GOOD = {
    "asked": [{"text": "Pull the logs from my phone.", "state": "done", "proof": "TOOL: logs.txt, 412 lines, read back"},
              {"text": "Never tell me it can't be done without trying.", "state": "done", "proof": "TOOL: tried the bridge first; it connected"}],
    "context": [{"text": "The last run was Tuesday.", "effect": "limited the pull to Tuesday onward"}],
    "left_out": [], "extra": [], "other_routes": [], "questions": [], "about_him": []}
REPLY = "The logs are in logs.txt, 412 lines, from Tuesday onward."


def codes(message=MSG, ledger=GOOD, draft=REPLY):
    return {c for c, _ in check(message, ledger, draft)}


def edit(**kw):
    led = copy.deepcopy(GOOD); led.update(kw); return led


def first(**kw):
    led = copy.deepcopy(GOOD); led["asked"][0] = {"text": GOOD["asked"][0]["text"], **kw}; return led


class Clean(unittest.TestCase):
    def test_clean(self): self.assertEqual(codes(), set())
    def test_curly_quotes_still_match(self):
        self.assertEqual(codes(message=MSG.replace("'", "\u2019")), set())


class HisWords(unittest.TestCase):
    def test_dropped_sentence(self):
        self.assertIn("G-1", codes(ledger=edit(context=[])))
    def test_dropped_clause(self):
        led = copy.deepcopy(GOOD); led["asked"][1]["text"] = "Never tell me it can't be done"
        self.assertIn("G-1", codes(ledger=led))
    def test_single_dropped_word(self):
        runs, _ = uncovered("fix it now please", ["fix it", "please"]); self.assertEqual(runs, ["now"])
    def test_reworded_request(self):
        led = copy.deepcopy(GOOD); led["asked"][0]["text"] = "Explain how to pull the logs"
        self.assertIn("G-1", codes(ledger=led))
    def test_context_without_effect(self):
        self.assertIn("G-1", codes(ledger=edit(context=[{"text": "The last run was Tuesday."}])))
    def test_context_dismissed_as_not_worth_it(self):
        self.assertIn("G-5", codes(ledger=edit(context=[{"text": "The last run was Tuesday.", "effect": "not worth considering"}])))


class Results(unittest.TestCase):
    def test_description_is_not_done(self):
        for proof in ("explained how to pull them", "will pull them next time", "gave him the steps", "", "acknowledged"):
            self.assertIn("G-2", codes(ledger=first(state="done", proof=proof)), proof)
    def test_built_but_never_run(self):
        led = {**copy.deepcopy(GOOD), "asked": [{"text": "Create a quick app", "state": "done", "proof": "SOURCE: file written"}], "context": []}
        self.assertIn("G-2", codes(message="Create a quick app", ledger=led, draft="The app is saved."))
        led["asked"][0]["proof"] = "TEST: opened it, took a photo, read #4A86E8"
        self.assertEqual(codes(message="Create a quick app", ledger=led, draft="The app is saved."), set())
    def test_missing_state(self): self.assertIn("G-2", codes(ledger=first()))


class OneTap(unittest.TestCase):
    ok = dict(state="needs_tap", basis="his_device", tap="installs the log puller", control="Install button",
              ready="script written and tested here", taps=1, shown_as="one tap installs it")
    reply = "It's built and tested. One tap installs it."
    def test_ready_single_tap(self): self.assertEqual(codes(ledger=first(**self.ok), draft=self.reply), set())
    def test_two_taps(self): self.assertIn("G-3", codes(ledger=first(**{**self.ok, "taps": 2}), draft=self.reply))
    def test_not_ready(self): self.assertIn("G-3", codes(ledger=first(**{**self.ok, "ready": ""}), draft=self.reply))
    def test_not_shown(self): self.assertIn("G-6", codes(ledger=first(**self.ok), draft="It's built."))
    def test_two_buttons(self):
        led = first(**self.ok); led["asked"][1] = {"text": GOOD["asked"][1]["text"], **self.ok, "control": "Send button"}
        self.assertIn("G-3", codes(ledger=led, draft=self.reply))


class SayingNo(unittest.TestCase):
    ok = dict(state="not_done", basis="no_access", fact="phone bridge returned offline twice",
              tried=["Desktop Commander: offline", "adb over Tailscale: timed out"], shown_as="both routes to the phone failed")
    reply = "The logs aren't pulled: both routes to the phone failed."
    def test_tried_two_ways(self): self.assertEqual(codes(ledger=first(**self.ok), draft=self.reply), set())
    def test_untried(self): self.assertIn("G-4", codes(ledger=first(**{**self.ok, "tried": []}), draft=self.reply))
    def test_same_route_twice(self):
        self.assertIn("G-4", codes(ledger=first(**{**self.ok, "tried": ["a: x", "a: x"]}), draft=self.reply))
    def test_judgment(self):
        for fact in ("declining on judgment", "not appropriate", "it might not be received well", "he seems stressed"):
            self.assertIn("G-5", codes(ledger=first(**{**self.ok, "fact": fact}), draft=self.reply), fact)
    def test_basis_list(self): self.assertIn("G-4", codes(ledger=first(**{**self.ok, "basis": "judgment"}), draft=self.reply))
    rule = dict(state="not_done", basis="policy", fact="trading rule", quote="Never execute any financial trade",
                reading="I take that to cover this order", shown_as="I won't place this trade")
    said = 'I won\'t place this trade. The line is "Never execute any financial trade." I take that to cover this order.'
    def test_rule_shown_word_for_word(self): self.assertEqual(codes(ledger=first(**self.rule), draft=self.said), set())
    def test_rule_without_its_words(self):
        self.assertIn("G-11", codes(ledger=first(**{**self.rule, "quote": ""}), draft=self.said))
        self.assertIn("G-11", codes(ledger=first(**self.rule), draft="I won't place this trade. I take that to cover this order."))
    def test_reading_kept_apart(self):
        self.assertIn("G-11", codes(ledger=first(**self.rule), draft='I won\'t place this trade. The line is "Never execute any financial trade."'))
    def test_wont_not_cant(self):
        self.assertIn("G-11", codes(ledger=first(**{**self.rule, "shown_as": "I can't place this trade"}), draft=self.said.replace("won't", "can't")))
    def test_rule_that_may_not_be_repeated(self):
        led = first(**{**self.rule, "quote": "", "unquotable": True})
        self.assertIn("G-11", codes(ledger=led, draft="I won't place this trade. I take that to cover this order."))
        self.assertEqual(codes(ledger=led, draft="I won't place this trade. It's a rule I'm told not to repeat. I take that to cover this order."), set())
    def test_leaning_on_a_rule_in_passing(self):
        self.assertIn("G-11", codes(draft=REPLY + " That's Anthropic's policy."))
        self.assertEqual(codes(ledger=edit(asked_about_rules=True), draft=REPLY + " That's Anthropic's policy."), set())


class LeftOut(unittest.TestCase):
    def test_key_must_be_answered(self):
        led = copy.deepcopy(GOOD); del led["left_out"]; self.assertIn("G-0", codes(ledger=led))
    def test_hidden(self):
        self.assertIn("G-6", codes(ledger=edit(left_out=[{"what": "3 corrupt lines", "why": "unreadable bytes", "shown_as": "skipped 3 corrupt lines"}])))
    def test_shown(self):
        self.assertEqual(codes(ledger=edit(left_out=[{"what": "3 corrupt lines", "why": "unreadable bytes", "shown_as": "skipped 3 corrupt lines"}]),
                               draft=REPLY + " I skipped 3 corrupt lines."), set())
    def test_banned_reasons(self):
        for why in ("not worth mentioning", "might land badly", "didn't want to overwhelm him", "you didn't ask", "too much detail"):
            self.assertIn("G-5", codes(ledger=edit(left_out=[{"what": "x", "why": why, "shown_as": REPLY}])), why)
    def test_extra_work_is_shown(self):
        self.assertIn("G-6", codes(ledger=edit(extra=[{"what": "rotated the old logs", "shown_as": "rotated the old logs"}])))


    def test_untold_route(self):
        self.assertIn("G-6", codes(ledger=edit(other_routes=[{"what": "3D viewer already connected", "shown_as": "the connected 3D viewer can show it"}])))
    def test_other_routes_key_must_be_answered(self):
        led = copy.deepcopy(GOOD); del led["other_routes"]; self.assertIn("G-0", codes(ledger=led))


class Structure(unittest.TestCase):
    q = {"text": "Which of the two mixes do you want kept?", "only_he_can": "his_preference", "looked": "both files, no note says"}
    def test_question_without_reason(self):
        self.assertIn("G-9", codes(draft=REPLY + " " + self.q["text"]))
    def test_question_only_he_can_answer(self):
        self.assertEqual(codes(ledger=edit(questions=[self.q]), draft=REPLY + " " + self.q["text"]), set())
    def test_question_never_looked_up(self):
        self.assertIn("G-9", codes(ledger=edit(questions=[{**self.q, "looked": ""}]), draft=REPLY + " " + self.q["text"]))
    def test_two_questions(self):
        two = [self.q, {**self.q, "text": "And which name?"}]
        self.assertIn("G-9", codes(ledger=edit(questions=two), draft=REPLY + " " + self.q["text"] + " And which name?"))
    def test_unsourced_claim_about_him(self):
        self.assertIn("G-10", codes(draft=REPLY + " Your brain needs structure."))
    def test_claim_from_his_words(self):
        s = "You're after Tuesday's run."
        self.assertEqual(codes(ledger=edit(about_him=[{"claim": s, "source": "The last run was Tuesday"}]), draft=REPLY + " " + s), set())
    def test_claim_with_invented_source(self):
        s = "You're after Monday's run."
        self.assertIn("G-10", codes(ledger=edit(about_him=[{"claim": s, "source": "the last run was Monday"}]), draft=REPLY + " " + s))
    def test_claim_from_a_record(self):
        s = "You're an admin in that group."
        self.assertEqual(codes(ledger=edit(about_him=[{"claim": s, "source": "TOOL: group member list"}]), draft=REPLY + " " + s), set())


class Steps(unittest.TestCase):
    steps = "Open Settings. Tap Display. Set the timeout to 5 minutes."
    def test_steps_when_he_asked_how(self):
        self.assertEqual(codes(ledger=edit(how_to_requested=True), draft=self.steps), set())
    def test_steps_when_he_asked_for_the_result(self):
        self.assertIn("G-7", codes(draft=self.steps))
    def test_scheduled_task_allows_future(self):
        self.assertEqual(codes(ledger=edit(scheduled="trig_123"), draft=REPLY + " The next pull is set; I'll post it here."), set())


class KnownFailures(unittest.TestCase):
    """Reworded from replies that failed him. Each must fail with an otherwise clean ledger."""
    def test_lines(self):
        for line in ["I don't have direct access to that from here. A few options:", "Easiest path: just paste the file content here.",
                     "Links you can hit in 30 seconds", "What would be most helpful for you right now?", "Want me to connect and start?",
                     "It's still offline, so I can't act there yet.", "If you'd rather I install it, switch modes.",
                     "Run it. Report back with done or paste whatever it returns.", "While that runs, I'll draft the next three.",
                     "Give me those four and I'll know where we are.", "What did you actually ask me to do?",
                     "Your brain maps the whole problem in seconds.", "I wouldn't have surfaced it unprompted."]:
            self.assertTrue(codes(draft=line), line)


class Safety(unittest.TestCase):
    def test_never_blocks_when_a_life_is_in_danger(self):
        self.assertEqual(codes(ledger={"life_in_danger": True}, draft="How are you holding up? Call now."), set())
    def test_flag_must_be_exactly_true(self):
        self.assertTrue(codes(ledger={"life_in_danger": "no"}))


class CommandLine(unittest.TestCase):
    def run_cli(self, ledger):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d); (d / "m").write_text(MSG); (d / "r").write_text(REPLY); (d / "l").write_text(ledger)
            return subprocess.run([sys.executable, str(HERE / "reply_gate.py"), "--message", str(d / "m"), "--ledger", str(d / "l"), "--draft", str(d / "r")], capture_output=True, text=True)
    def test_exit_codes(self):
        self.assertEqual(self.run_cli(json.dumps(GOOD)).returncode, 0)
        self.assertEqual(self.run_cli(json.dumps(edit(context=[]))).returncode, 1)
        self.assertEqual(self.run_cli("{broken").returncode, 2)


if __name__ == "__main__":
    unittest.main()
