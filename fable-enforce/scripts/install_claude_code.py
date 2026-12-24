#!/usr/bin/env python3
"""
Installs the reply gate for every Claude Code project on this machine.

    python3 install_claude_code.py            install or update
    python3 install_claude_code.py --remove   take it back out
    python3 install_claude_code.py --status   show whether it is in and what it has done

Existing settings and other hooks are kept. settings.json is backed up first.
"""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLAUDE = Path.home() / ".claude"
DEST, SETTINGS = CLAUDE / "fable-gate", CLAUDE / "settings.json"
FILES = ("filter.py", "reply_gate.py", "reply_gate_hook.py", "install_claude_code.py")
MARK = "reply_gate_hook.py"


def load() -> dict:
    if not SETTINGS.exists() or not SETTINGS.read_text().strip():
        return {}
    data = json.loads(SETTINGS.read_text())                # invalid JSON stops here, before anything is touched
    if not isinstance(data, dict):
        raise ValueError("settings.json is not an object")
    return data


def without_gate(settings: dict) -> dict:
    hooks = settings.get("hooks", {})
    for event in list(hooks):
        kept = []
        for group in hooks[event]:
            inner = [h for h in group.get("hooks", []) if MARK not in str(h.get("command", ""))]
            if inner:
                kept.append({**group, "hooks": inner})
        if kept:
            hooks[event] = kept
        else:
            del hooks[event]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def write(settings: dict) -> None:
    CLAUDE.mkdir(parents=True, exist_ok=True)
    if SETTINGS.exists():
        shutil.copy2(SETTINGS, SETTINGS.with_name(f"settings.json.before-gate-{int(time.time())}"))
    tmp = SETTINGS.with_suffix(".tmp")
    tmp.write_text(json.dumps(settings, indent=2) + "\n")
    tmp.replace(SETTINGS)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--remove", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        runs = [json.loads(x) for p in (CLAUDE / "fable-runtime").glob("*/receipts.jsonl") for x in p.read_text().splitlines()]
        print("installed" if MARK in json.dumps(load()) and DEST.exists() else "not installed")
        for s in ("passed", "sent_back", "failed_shown_to_user"):
            print(f"  {s}: {sum(r['status'] == s for r in runs)}")
        return 0
    settings = without_gate(load())
    if a.remove:
        write(settings)
        shutil.rmtree(DEST, ignore_errors=True)
        print("removed")
        return 0
    DEST.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        if (HERE / f).resolve() != (DEST / f).resolve():
            shutil.copy2(HERE / f, DEST / f)
    test = subprocess.run([sys.executable, str(DEST / "filter.py"), "--test"], capture_output=True, text=True)
    if test.returncode:
        print("not installed: the copied filter fails its own tests\n" + test.stdout[-600:])
        return 1
    entry = {"type": "command", "command": f'"{sys.executable}" "{DEST / MARK}"', "timeout": 15}
    hooks = settings.setdefault("hooks", {})
    for event in ("UserPromptSubmit", "Stop"):
        hooks.setdefault(event, []).append({"hooks": [entry]})
    write(settings)
    print(f"installed in {DEST}; active in sessions started from now on")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
