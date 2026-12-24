#!/usr/bin/env python3
"""Installs into a throwaway home folder and runs the exact commands Claude Code would run."""
import json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from test_reply_gate import GOOD, MSG, REPLY
OLD = {"model": "opus", "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "echo mine"}]}]}}


class Hook(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.home = Path(self.tmp.name)
        (self.home / ".claude").mkdir(); self.settings = self.home / ".claude/settings.json"
        self.settings.write_text(json.dumps(OLD))
        self.env = {**os.environ, "HOME": str(self.home)}; self.env.pop("FABLE_RUNTIME", None)
        self.out = self.install()
    def tearDown(self): self.tmp.cleanup()
    def install(self, *a):
        r = subprocess.run([sys.executable, str(HERE / "install_claude_code.py"), *a], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr); return r.stdout
    def fire(self, event, session="s1", raw=None, **kw):
        cmd = [h["command"] for g in json.loads(self.settings.read_text())["hooks"][event] for h in g["hooks"] if "reply_gate_hook" in h["command"]]
        self.assertEqual(len(cmd), 1)
        data = raw if raw is not None else json.dumps({"hook_event_name": event, "session_id": session, **kw})
        r = subprocess.run(cmd[0], shell=True, input=data, env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr); return r.stdout
    def ask(self, prompt=MSG, **kw): return self.fire("UserPromptSubmit", prompt=prompt, **kw)
    def stop(self, text=REPLY, ledger=None, **kw):
        if ledger is not None: text = f"{text}\n\n```ledger\n{ledger if isinstance(ledger, str) else json.dumps(ledger)}\n```"
        out = self.fire("Stop", last_assistant_message=text, **kw); return json.loads(out) if out.strip() else {}

    def test_keeps_his_other_settings(self):
        s = json.loads(self.settings.read_text())
        self.assertEqual(s["model"], "opus"); self.assertIn("echo mine", json.dumps(s))
        self.assertEqual(len(list(self.settings.parent.glob("settings.json.before-gate-*"))), 1)
    def test_installing_twice_adds_one(self): self.install(); self.ask()
    def test_remove_restores(self):
        self.install("--remove"); self.assertEqual(json.loads(self.settings.read_text()), OLD)
        self.assertFalse((self.home / ".claude/fable-gate").exists())
    def test_no_ledger_is_sent_back(self): self.ask(); self.assertEqual(self.stop()["decision"], "block")
    def test_good_reply_passes(self):
        self.ask(); self.assertEqual(self.stop(ledger=GOOD), {}); self.assertIn("passed: 1", self.install("--status"))
    def test_short_form(self):
        self.ask(); short = {"asked": GOOD["asked"], "context": GOOD["context"], "none": ["left_out", "extra", "other_routes", "questions", "about_him"]}
        self.assertEqual(self.stop(ledger=short), {})
    def test_ledger_sent_on_its_own_belongs_to_the_reply_before(self):
        self.ask(); self.assertEqual(self.stop()["decision"], "block"); self.assertEqual(self.stop("", ledger=GOOD), {})
    def test_ledger_alone_does_not_hide_a_bad_reply(self):
        self.ask(); self.stop("Want me to pull the logs?"); self.assertIn("G-9", self.stop("", ledger=GOOD)["reason"])
    def test_ledger_text_is_not_checked_as_reply(self):
        self.ask(); self.assertNotIn("shown_as", json.dumps(self.stop(ledger={**GOOD, "context": []})))
    def test_never_asks_to_write_a_file(self): self.assertNotIn(".json", self.ask())
    def test_broken_ledger(self): self.ask(); self.assertIn("not valid JSON", self.stop(ledger="{nope")["reason"])
    def test_dropped_words_are_named(self):
        self.ask(); self.assertIn("the last run was tuesday", self.stop(ledger={**GOOD, "context": []})["reason"])
    def test_last_turn_does_not_count(self):
        self.ask(); self.stop(ledger=GOOD); self.ask(); self.assertIn("no reply", self.stop("", ledger=GOOD)["reason"])
    def test_failure_is_shown_not_hidden(self):
        self.ask()
        for _ in range(3): self.assertEqual(self.stop()["decision"], "block")
        self.assertIn("still fails", self.stop()["systemMessage"])
    def test_stop_means_stop(self): self.assertEqual(self.ask("stop"), ""); self.assertEqual(self.stop("Stopped."), {})
    def test_short_message_needs_no_ledger(self):
        self.ask("ok thanks"); self.assertEqual(self.stop("Done."), {}); self.assertEqual(self.stop("How are you holding up")["decision"], "block")
    def test_life_in_danger_is_never_held(self):
        self.ask(); self.assertEqual(self.stop("How are you holding up? Call now.", ledger={"life_in_danger": True}), {})
    def test_sessions_do_not_mix(self):
        self.ask(); self.stop(); self.ask(session="s2"); self.assertIn("no reply", self.stop("", ledger=GOOD, session="s2")["reason"])
    def test_broken_input_is_reported(self): self.assertIn("did not run", self.fire("Stop", raw="{nope"))
    def test_missing_reply_text(self): self.ask(); self.assertEqual(json.loads(self.fire("Stop"))["decision"], "block")


if __name__ == "__main__":
    unittest.main()
