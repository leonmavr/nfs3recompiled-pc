#!/usr/bin/env python3
"""The notes typed in a race (src/nfs3hp/native_feedback.cpp), and which of them are dealt with.

The game only ever adds to nfs3_feedback.log in the project's folder; nothing here changes it.  What became of each note is a line in
nfs3_feedback_handled.log beside it: the note's time, a state, a few words.  Both are local (*.log is not in git).

  tools/feedback_notes.py                          the new notes: without a line, or `open`
  tools/feedback_notes.py --all                    every note with its state
  tools/feedback_notes.py mark STATE "WORDS" "2026-12-27 18:53:47" [more times]

STATE: done; later (Leo said not yet: it is in TODOs.md); skipped (nothing to do: praise, a mistake); asked (Leo has to answer);
open (tried, to be tried again).  The last line for a note counts.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NOTES, HANDLED = ROOT / "nfs3_feedback.log", ROOT / "nfs3_feedback_handled.log"
STATES = ("done", "later", "skipped", "asked", "open")
HEAD = re.compile(r"^\[(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\] ", re.M)


def notes():
    """(time, text) of each note that is closed; one still being typed has no `note:` line yet."""
    text = NOTES.read_text("utf-8", "replace") if NOTES.exists() else ""
    heads = list(HEAD.finditer(text))
    for head, following in zip(heads, heads[1:] + [None]):
        body = text[head.start():following.start() if following else len(text)].rstrip()
        if re.search(r"^  note: ", body, re.M):
            yield head[1], body


def handled():
    states = {}
    for line in HANDLED.read_text("utf-8").splitlines() if HANDLED.exists() else ():
        parts = line.split(" | ", 2)
        if len(parts) == 3:
            states[parts[0]] = parts[1], parts[2]
    return states


def main(args):
    known, states = list(notes()), handled()
    if args[:1] == ["mark"]:
        if len(args) < 4 or args[1] not in STATES:
            sys.exit(__doc__)
        times = {time for time, _ in known}
        unknown = [time for time in args[3:] if time not in times]
        if unknown:
            sys.exit(f"no such note: {', '.join(unknown)}")
        words = " ".join(args[2].split())
        with HANDLED.open("a", encoding="utf-8") as out:
            out.writelines(f"{time} | {args[1]} | {words}\n" for time in args[3:])
        return
    if args not in ([], ["--all"]):
        sys.exit(__doc__)
    shown = 0
    for time, body in known:
        state, words = states.get(time, ("new", ""))
        empty = body.endswith("  note: (none)")
        if not args and (empty or state not in ("new", "open")):
            continue
        shown += 1
        print(body + (f"\n  state: {state}  {words}" if state != "new" else "\n  state: empty" if empty else "") + "\n")
    print(f"{shown} {'notes' if args else 'new notes'}, of {len(known)}")


main(sys.argv[1:])
