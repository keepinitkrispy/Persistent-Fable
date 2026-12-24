#!/usr/bin/env python3
"""
Runs reply_gate.py on every Claude Code turn, so the check is not up to Claude.
Installed for all projects by install_claude_code.py.

UserPromptSubmit: saves his exact message, gives Claude the ledger format.
Stop:             takes the ledger block off the end of the reply, checks the rest.
                  Findings send Claude back to fix it.
The ledger travels in the reply because writing a file makes Claude Code ask him for
permission on every turn (found on his phone, 2026-12-24: 3 blocks, 0 passes).
                  After MAX_BLOCKS failed tries the turn ends and the findings
                  are shown to him, so a failure is never silent.
"""
from __future__ import annotations
import hashlib, json, os, re, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = Path(os.environ.get("FABLE_RUNTIME", Path.home() / ".claude" / "fable-runtime"))
MAX_BLOCKS = 3
STOPPED = re.compile(r"\s*(?:stop|stop working|cancel|cancel (?:the )?task)[.!\s]*", re.I)


BLOCK = re.compile(r"\n*```ledger\s*\n(.*?)\n?```\s*", re.S)
FORMAT = """End your reply with a ledger for this message: one ```ledger code block holding one line of JSON. It is checked when you stop, then you are done.
Every word of the message goes in asked or context, copied exactly. Shape:
{"asked":[{"text":"his words","state":"done","proof":"TEST:|TOOL:|READ:|SOURCE:|ANSWER: what shows it"}],"context":[{"text":"his words","effect":"what it changed"}],"none":["left_out","extra","other_routes","questions","about_him"]}
"none" names the lists that are truly empty. Otherwise give the list itself:
left_out/extra/other_routes [{"what","why","shown_as"}]; questions (one at most) [{"text","only_he_can":"consent|identity|private_fact|his_preference","looked"}]; about_him [{"claim","source":"his words, or TOOL: what"}].
Other states: {"state":"needs_tap","basis":"his_ok|his_identity|his_device|money|someone_else_affected","control","tap","ready","taps":1,"shown_as"} or {"state":"not_done","basis":"law|harm|policy|no_access|failed|unknown","fact","tried":["route: result","other route: result"],"shown_as"}. shown_as = words that appear in the reply.
Basis policy also needs "quote" (the rule's exact line) and "reading" (what you take it to mean), both in the reply; say won't, not can't. If the line doesn't plainly cover his request, do the work.
Something built or fixed needs TEST: or TOOL: proof. If he asked how to do it himself add "how_to_requested":true. If a life is in danger, answer that and use only {"life_in_danger":true}."""


def folder_for(event: dict) -> Path:
    sid = event.get("session_id")
    if not isinstance(sid, str) or not sid.strip():
        raise ValueError("no session_id in hook input")
    return ROOT / hashlib.sha256(sid.encode()).hexdigest()[:24]


def save(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(path)


def log(folder: Path, status: str, findings: list[str]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / "receipts.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": int(time.time()), "status": status, "findings": findings}) + "\n")


def on_prompt(event: dict) -> int:
    folder, prompt = folder_for(event), event.get("prompt")
    if not isinstance(prompt, str):
        raise ValueError("no prompt in hook input")
    small = len(re.findall(r"\w+", prompt)) < 4 and "?" not in prompt
    save(folder / "turn.json", {"message": prompt, "blocks": 0, "reply": "", "stopped": bool(STOPPED.fullmatch(prompt)), "small": small})
    if not small and not STOPPED.fullmatch(prompt):
        print(FORMAT)
    return 0


def on_stop(event: dict) -> int:
    from filter import scan
    from reply_gate import check
    folder = folder_for(event)
    turn_path = folder / "turn.json"
    if not turn_path.exists():
        return 0                                           # installed mid-session; nothing to check against yet
    turn = json.loads(turn_path.read_text(encoding="utf-8"))
    if turn.get("stopped"):
        return 0
    text = event.get("last_assistant_message")
    if not isinstance(text, str) or not text.strip():
        findings = ["the reply text was not passed to the hook, so it was not checked"]
    else:
        blocks = BLOCK.findall(text)
        reply = BLOCK.sub("\n", text).strip() or turn.get("reply", "")   # a ledger sent on its own belongs to the reply before it
        turn["reply"] = reply
        if turn.get("small"):
            findings = [f"[{h.sig}] line {h.line}: {h.name}: {h.match!r}" for h in scan(reply, {})]
        elif not blocks:
            findings = ["the ledger block is missing. If the reply is right as it stands, send only the ledger block"]
        elif not reply:
            findings = ["there is a ledger but no reply"]
        else:
            try:
                ledger = json.loads(blocks[-1])
                for key in ledger.pop("none", []) if isinstance(ledger, dict) else []:
                    ledger.setdefault(key, [])
                findings = [f"[{c}] {m}" for c, m in check(turn["message"], ledger, reply)]
            except (ValueError, TypeError) as exc:
                findings = [f"the ledger is not valid JSON: {exc}"]
    if not findings:
        log(folder, "passed", [])
        return 0
    turn["blocks"] = int(turn.get("blocks", 0)) + 1
    save(turn_path, turn)
    if turn["blocks"] > MAX_BLOCKS:
        log(folder, "failed_shown_to_user", findings)
        print(json.dumps({"systemMessage": f"Reply gate: this reply still fails after {MAX_BLOCKS} tries. " + " | ".join(findings[:6])}))
        return 0
    log(folder, "sent_back", findings)
    print(json.dumps({"decision": "block", "reason": "Reply gate. Fix the work, not just the wording, then answer again: " + " ; ".join(findings[:12])}))
    return 0


def main() -> int:
    try:
        event = json.load(sys.stdin)
        name = event.get("hook_event_name")
        return on_prompt(event) if name == "UserPromptSubmit" else on_stop(event) if name == "Stop" else 0
    except Exception as exc:                               # never lock him out of his own session; never fail quietly
        print(json.dumps({"systemMessage": f"Reply gate did not run: {type(exc).__name__}: {exc}"}))
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
