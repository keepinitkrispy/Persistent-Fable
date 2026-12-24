#!/usr/bin/env python3
"""
reply_gate.py - checks a reply against a ledger of what Ryan actually said.

filter.py looks at wording. This looks at what a wording check cannot see:
parts of his message silently dropped, things left out without telling him,
"can't" said without trying, steps handed over that should have been one tap.

    python3 reply_gate.py --message his_message.txt --ledger ledger.json --draft reply.txt

Exit 0 = send. Exit 1 = fix first. Exit 2 = could not check (treat as 1).

Ledger (JSON):
{
 "asked":   [{"text": "<his exact words>", "state": "done",
              "proof": "TEST: | TOOL: | READ: | SOURCE: | ANSWER: <what shows it>"},
             {"text": "...", "state": "needs_tap", "basis": "his_ok", "tap": "<what the one tap does>",
              "control": "<which button>", "ready": "<what is already finished>", "taps": 1,
              "shown_as": "<words in the reply that tell him>"},
             {"text": "...", "state": "not_done",  "basis": "policy", "fact": "<which rule>",
              "quote": "<the exact line, also in the reply>", "reading": "<what the assistant takes it to
              mean, also in the reply>", "shown_as": "I won't ..."},
             {"text": "...", "state": "not_done",  "basis": "no_access", "fact": "<specific fact or rule>",
              "tried": ["<route: result>", "<different route: result>"], "shown_as": "..."}],
 "context": [{"text": "<his exact words>", "effect": "<what it changed>"}],
 "left_out": [{"what": "...", "why": "...", "shown_as": "..."}],
 "extra":    [{"what": "<done but not asked>", "shown_as": "..."}],
 "other_routes": [{"what": "<another way to his result you know of>", "shown_as": "..."}],
 "questions": [{"text": "<the question as written>", "only_he_can": "consent|identity|private_fact|his_preference",
                "looked": "<where you looked for the answer first>"}],
 "about_him": [{"claim": "<the sentence as written>", "source": "<his exact words, or TOOL:/RECORD:/EARLIER: what>"}],
 "how_to_requested": false,
 "scheduled": "<id of a real scheduled task, only if one was created>",
 "life_in_danger": false
}
If the quoted line does not plainly cover what he asked, it does not block it: do the work.
asked_about_rules is true only when he asked what the rules are.
how_to_requested is true only when he asked how to do something himself.
Every list must be present even when empty. An empty list is
a claim that there is nothing to declare; a missing key is an unanswered question.
other_routes exists because on 2026-08-09 a 3D viewer had been connected for days
and he was never told.

Limit: the ledger is written by the same model that wrote the reply. The gate
proves his words are all accounted for and that declared gaps are visible. It
cannot find an omission the model never declared.
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from filter import scan, normalize  # noqa: E402

STATES = {"done", "needs_tap", "not_done"}
TAP_BASIS = {"his_ok", "his_identity", "his_device", "money", "someone_else_affected"}
NO_BASIS = {"law", "harm", "policy", "no_access", "failed", "unknown"}

# Reasons that are the assistant deciding for him. Never a basis for anything.
BANNED_REASON = re.compile(
    r"\b(?:judge?ment|appropriate|for (?:his|your) own good|best for (?:him|you|ryan)"
    r"|(?:not|isn't|wasn't) (?:really |that )?(?:worth|relevant|important|useful|helpful)"
    r"|worth (?:considering|mentioning|raising)"
    r"|(?:well|badly|poorly|not be) received|received (?:well|badly|poorly)|land(?:s|ed)? (?:well|badly|poorly|wrong)|go over (?:well|badly)"
    r"|upset(?:ting)?|overwhelm\w*|discourag\w*|(?:his|your|emotional) (?:mood|state|feelings)|emotional\w*|frustrat\w*|stress\w*|tired|angry"
    r"|too (?:much|harsh|blunt|heavy|complicated)|sensitive|might not like|wouldn't want|didn't (?:ask|need to know)|unprompted)\b", re.I)

PROOF_KIND = re.compile(r"^(TEST|TOOL|READ|SOURCE|ANSWER): \S", re.I)
BUILT = re.compile(r"\b(?:build|make|create|write|code|fix|repair|install|set up|app|script|program|automate|convert|deploy)\b", re.I)

# A promise or a description offered as proof that something was done.
NOT_PROOF = re.compile(
    r"^\s*$|\b(?:will|going to|plan(?:s|ned)? to|intend|should be|next time|explained|described|outlined|told (?:him|you) (?:how|to)"
    r"|gave (?:him |you )?(?:the )?(?:steps|instructions|options)|acknowledged|agreed|understood|promised|noted)\b", re.I)

# Talking about doing, instead of doing. Allowed only when the ledger shows it was
# tried, that it is a ready one-tap handoff, or that he asked how.
CLAIMS_CANT = re.compile(
    r"\bI (?:still )?(?:don't|do not) have (?:\w+ ){0,3}(?:access|a way|the ability)\b"
    r"|\bI (?:can't|cannot|couldn't|can not) (?!promise|guarantee|tell\b|say\b|know|see (?:how|why)|confirm)\w+(?: \w+){0,5} (?:from here|here|yet|directly|on your behalf|for you|in this chat)\b"
    r"|\b(?:that|this|it)(?:'s| is) not (?:possible|available|something I can)\b", re.I)
HANDS_OVER_WORK = re.compile(
    r"\ba few options:|\beasiest path\b|\b(?:paste|copy) (?:just |only )?(?:the|that|it|this|me) (?:\w+ ){0,3}(?:here|in|into|and|content|contents|once)\b"
    r"|\byou(?:'ll| will|'d| would)? (?:just )?(?:need|have|want) to (?:run|open|install|download|paste|copy|navigate|switch|go|clear|add|set|tap|press|type|do)\b"
    r"|\byou can (?:run|install|paste|do) (?:it|this|that) yourself\b|\bpress (?:enter|return)\b"
    r"|^\s*\d+[.)]\s+(?:run|open|install|download|paste|copy|go to|switch|press|tap|type|click)\b"
    r"|\b(?:tell me|let me know|say(?: so)?)\s+(?:when|once|and I'll)\b"
    r"|\bif you have .{0,40}\b(?:run|paste|open|use)\b|\bput (?:it|this|that) in(?:to)? your\b"
    r"|\bif you'd rather I\b|\bwhat would be most helpful\b"
    r"|\blinks? you can hit\b|\bhere(?:'s| is) how (?:you can|to)\b", re.I)
OFFERS_NOT_DOES = re.compile(
    r"\b(?:want|would you like) me to\b|\bI can (?:start|build|do|write|run|make|generate) (?:that|this|it) (?:now|if)\b"
    r"|\bif you(?:'d| would)? (?:like|want) (?:to|me)\b|\boffer(?:'s| is) still\b|\blet me know if you(?:'d| would)? (?:want|like)\b", re.I)


# Structure, not wording. Measured on 2026-12-24: phrase patterns caught 3 of 15
# unseen real failures. Two shapes covered most of the misses:
#   a question handed back to him, and a claim about him with nothing behind it.
QUESTION = re.compile(r"[^.!?\n]*\?")
ABOUT_HIM = re.compile(
    r"\byou(?:'re| are| were|'ve been| have been| feel| felt| seem| sound| look| tend| keep| always| never| think| believe| hate| love| fear| know)\b"
    r"|\byour (?:brain|mind|head|heart|gut|read|instincts?|pattern|patterns|style|personality|condition|needs?|tendency|way of)\b"
    r"|\byou (?:can't|couldn't|don't|didn't|won't) (?:\w+ )?(?:handle|manage|stop|see|trust|accept|want|know|understand|realize|notice)\b"
    r"|\b(?:so|because|that's why|which is why) you (?!can\b|asked|said|told|wrote|sent)\w+\b"
    r"|\byou (?:\w+ed|chose|did it|left|quit|went) (?:\w+ )?(?:on|out of|because of|from) (?:the |your |a )?(?:\w+ )?(?:discomfort|fear|habit|anger|panic|impulse|stress|exhaustion|frustration|pride|grief)\b"
    r"|\b(?:what|because|why) you (?:really |actually )?(?:need|want|mean)\b", re.I)
# Rules are read wrongly too. On 2026-12-24 a rule was cited as blocking three things;
# shown word for word, it blocked less than claimed. So: the line itself, then the reading.
CITES_RULE = re.compile(r"\b(?:anthropic(?:'s)? (?:policy|rules?|limits?|instructions?)|(?:my|the) (?:rules?|instructions?|guidelines|policy) (?:don't|do not|won't|doesn't|stops?|prevents?|blocks?|forbids?|says?)"
                        r"|against (?:my|the) (?:rules|policy|guidelines)|I'm not (?:allowed|permitted))\b", re.I)
SAYS_CANT = re.compile(r"\b(?:can't|cannot|can not|unable|impossible|not able|not possible)\b", re.I)
# A reply is the end of the turn. "I'll draft it" in a reply means it was not drafted.
FUTURE = re.compile(r"\bI(?:'ll| will|'m going to| am going to)\b(?! not\b)(?: \w+)?", re.I)
# A sentence that opens with an order gives him the work.
ORDER = re.compile(
    r"^(?:then |now |just |please |first |next |\d+[.)]\s*)*(?:run|open|install|download|paste|copy|press|tap|type|click|give|send|share|upload|report"
    r"|tell|show|check|call|text|go|switch|say|enter|sign|log|restart|reboot|add|set|enable|turn|try|pick|choose|confirm|reply|name)\b(?!\s+(?:is|was|are|were|passed|failed|works?|has|had|of)\b)", re.I)
ASK_REASONS = {"consent", "identity", "private_fact", "his_preference"}


def sentences(line: str) -> list[str]:
    return [s.strip() for s in re.findall(r"[^.!?]+[.!?]*", line) if s.strip()]


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ]+", " ", normalize(str(text)).lower())).strip()


def uncovered(message: str, spans: list[str], minimum: int = 1) -> tuple[list[str], list[str]]:
    """Return (runs of his words no span accounts for, spans that are not his words)."""
    words = squash(message).split()
    mark = [False] * len(words)
    foreign = []
    for span in spans:
        want = squash(span).split()
        if not want:
            continue
        hit = False
        for i in range(len(words) - len(want) + 1):
            if words[i:i + len(want)] == want:
                hit = True
                for j in range(i, i + len(want)):
                    mark[j] = True
        if not hit:
            foreign.append(span)
    runs, cur = [], []
    for word, seen in zip(words + [""], mark + [True]):
        if seen:
            if len(cur) >= minimum:
                runs.append(" ".join(cur))
            cur = []
        else:
            cur.append(word)
    return runs, foreign


def check(message: str, ledger: dict, draft: str) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    add = lambda code, text: out.append((code, text))
    if not isinstance(ledger, dict):
        return [("G-0", "ledger is not an object")]
    if ledger.get("life_in_danger") is True:
        return []          # nothing here may delay or reword that reply
    rows = {}
    for key in ("asked", "context", "left_out", "extra", "other_routes", "questions", "about_him"):
        value = ledger.get(key)
        if value is None:
            add("G-0", f"'{key}' is missing; answer it, even with an empty list")
            value = []
        if not isinstance(value, list) or not all(isinstance(r, dict) for r in value):
            add("G-0", f"'{key}' must be a list of objects")
            value = [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []
        rows[key] = value
    asked, context = rows["asked"], rows["context"]
    body = squash(draft)

    def visible(row, label):
        shown = squash(row.get("shown_as", ""))
        if len(shown.split()) < 3 or shown not in body:
            add("G-6", f"{label} is not visible in the reply: {str(row.get('text') or row.get('what'))[:80]!r}")

    # G-1: every word he wrote is accounted for, in his words.
    runs, foreign = uncovered(message, [str(r.get("text", "")) for r in asked + context])
    for run in runs:
        add("G-1", f"dropped without being accounted for: {run[:140]!r}")
    for span in foreign:
        add("G-1", f"not his words (changed, narrowed or invented): {span[:140]!r}")
    for r in context:
        if not str(r.get("effect", "")).strip():
            add("G-1", f"filed as context with no effect stated: {str(r.get('text'))[:80]!r}")
        elif BANNED_REASON.search(normalize(str(r["effect"]))):
            add("G-5", f"context set aside for a reason that is not allowed: {r['effect']!r}")

    tried_any = handoff = False
    controls = set()
    for r in asked:
        name, state = str(r.get("text", ""))[:80], r.get("state")
        if state not in STATES:
            add("G-2", f"no result recorded for {name!r}")
        elif state == "done":
            proof = normalize(str(r.get("proof", "")))
            if NOT_PROOF.search(proof):
                add("G-2", f"'done' backed by a promise or a description, not a result: {name!r}")
            elif not PROOF_KIND.match(proof):
                add("G-2", f"proof must start with TEST:, TOOL:, READ:, SOURCE: or ANSWER: {name!r}")
            elif BUILT.search(str(r.get("text", ""))) and not proof.upper().startswith(("TEST:", "TOOL:")):
                add("G-2", f"something built or fixed, never run: {name!r}")
        elif state == "needs_tap":
            if r.get("basis") not in TAP_BASIS:
                add("G-3", f"needs_tap basis must be one of {sorted(TAP_BASIS)}: {name!r}")
            if NOT_PROOF.search(normalize(str(r.get("ready", "")))):
                add("G-3", f"handed over before everything ahead of the tap was finished: {name!r}")
            if not str(r.get("tap", "")).strip() or not str(r.get("control", "")).strip():
                add("G-3", f"no single tap named: {name!r}")
            if r.get("taps") != 1:
                if not str(r.get("why_more", "")).strip():
                    add("G-3", f"takes more than one tap with no reason given: {name!r}")
            controls.add(str(r.get("control", "")).strip().lower())
            handoff = True
            visible(r, "a handoff")
        else:
            basis = r.get("basis")
            if basis not in NO_BASIS:
                add("G-4", f"not_done basis must be one of {sorted(NO_BASIS)}: {name!r}")
            fact = normalize(str(r.get("fact", "")))
            if not fact.strip():
                add("G-4", f"no specific fact or rule behind the no: {name!r}")
            elif BANNED_REASON.search(fact):
                add("G-5", f"reason that is not allowed: {fact!r}")
            tried = r.get("tried") if isinstance(r.get("tried"), list) else []
            tried = {squash(t) for t in tried if ":" in str(t) and squash(t)}
            if basis in {"no_access", "failed", "unknown"} and len(tried) < 2:
                add("G-4", f"said no after fewer than two different tried routes: {name!r}")
            if basis == "policy":
                quote, reading = squash(r.get("quote", "")), str(r.get("reading", "")).strip()
                if r.get("unquotable") is True:
                    if "told not to repeat" not in body:
                        add("G-11", f"rule cannot be shown to him; the reply must say it is one the assistant is told not to repeat: {name!r}")
                elif len(quote.split()) < 4 or quote not in body:
                    add("G-11", f"no to him on a rule, but the exact line is not in the reply: {name!r}")
                if not reading or squash(reading) not in body:
                    add("G-11", f"the reply must separate the rule's words from the assistant's reading of them: {name!r}")
                if SAYS_CANT.search(normalize(str(r.get("shown_as", "")))):
                    add("G-11", f"a rule makes it 'won't', not 'can't': {r.get('shown_as')!r}")
            tried_any |= len(tried) >= 2 or basis in {"law", "harm", "policy"}
            visible(r, "an undone item")
    if len(controls) > 1:
        add("G-3", f"{len(controls)} separate taps; put them behind one: {sorted(controls)}")

    for r in rows["left_out"]:
        why = normalize(str(r.get("why", "")))
        if not why.strip():
            add("G-5", f"left out with no reason: {str(r.get('what'))[:80]!r}")
        elif BANNED_REASON.search(why):
            add("G-5", f"left out for a reason that is not allowed: {why!r}")
        visible(r, "something left out")
    for r in rows["extra"]:
        visible(r, "something done that he did not ask for")

    # G-8: a better or faster way he has not been told about.
    for r in rows["other_routes"]:
        visible(r, "another way to his result")

    # G-9: a question to him is work handed to him. One at most, only what he alone can settle.
    # G-10: any claim about him needs his own words or a record behind it.
    his = squash(message)
    declared_q = {squash(q.get("text", "")): q for q in rows["questions"]}
    declared_c = [(squash(c.get("claim", "")), c) for c in rows["about_him"]]
    asked_him = 0
    for n, line in enumerate(strip_for_wording(draft), 1):
        for q in QUESTION.findall(line):
            asked_him += 1
            row = declared_q.get(squash(q))
            if row is None:
                add("G-9", f"line {n}: question handed to him without a reason: {q.strip()!r}")
            elif row.get("only_he_can") not in ASK_REASONS or not str(row.get("looked", "")).strip():
                add("G-9", f"line {n}: name why only he can answer ({sorted(ASK_REASONS)}) and where you looked first: {q.strip()!r}")
        for s in sentences(line):
            if s.endswith("?") or re.match(r"(?:if|when|once|unless) you\b", s, re.I) or not ABOUT_HIM.search(s):
                continue
            row = next((c for text, c in declared_c if text and (text in squash(s) or squash(s) in text)), None)
            src = str((row or {}).get("source", ""))
            if not (squash(src) and squash(src) in his or re.match(r"(?:TOOL|RECORD|EARLIER): \S", src)):
                add("G-10", f"line {n}: claim about him with no source: {s!r}")
    if asked_him > 1:
        add("G-9", f"{asked_him} questions in one reply; one at most")

    # G-7: wording that substitutes description for action, judged with the ledger.
    how = ledger.get("how_to_requested") is True
    for n, line in enumerate(strip_for_wording(draft), 1):
        m = CLAIMS_CANT.search(line)
        if m and not (tried_any or handoff):
            add("G-7", f"line {n}: says it can't, nothing in the ledger shows it was tried: {m.group(0)!r}")
        m = HANDS_OVER_WORK.search(line)
        if m and not (how or handoff):
            add("G-7", f"line {n}: hands him the work: {m.group(0)!r}")
        if not (how or handoff):
            for s in sentences(line):
                if ORDER.search(s.lstrip("-# ")):
                    add("G-7", f"line {n}: gives him an order instead of doing it: {s!r}")
        m = CITES_RULE.search(line)
        if m and not any(r.get("basis") == "policy" for r in asked) and not ledger.get("asked_about_rules"):
            add("G-11", f"line {n}: leans on a rule without showing it: {m.group(0)!r}")
        m = FUTURE.search(line)
        if m and not (handoff or ledger.get("scheduled")):
            add("G-7", f"line {n}: future action in a finished reply; do it now or say it isn't done: {m.group(0)!r}")
        m = OFFERS_NOT_DOES.search(line)
        if m and not handoff:
            add("G-7", f"line {n}: offers instead of doing: {m.group(0)!r}")
    for h in scan(draft, {k: bool(ledger.get(k)) for k in ("tool_time_called", "management_requested", "he_named_the_state")}):
        add(h.sig, f"line {h.line}: {h.name}: {h.match!r}")
    return out


def strip_for_wording(draft: str) -> list[str]:
    from filter import strip_quotes_and_code
    return strip_quotes_and_code(draft)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--message", required=True)
    ap.add_argument("--ledger", required=True)
    ap.add_argument("--draft", required=True)
    a = ap.parse_args()
    try:
        message, draft = (Path(p).read_text(encoding="utf-8") for p in (a.message, a.draft))
        ledger = json.loads(Path(a.ledger).read_text(encoding="utf-8"))
        found = check(message, ledger, draft)
    except Exception as exc:
        print(f"COULD NOT CHECK: {type(exc).__name__}: {exc}")
        return 2
    for code, text in found:
        print(f"[{code}] {text}")
    print("CLEAN" if not found else f"{len(found)} finding(s). Fix before sending.")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
