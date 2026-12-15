#!/usr/bin/env python3
"""Focused window title for polybar, with Persian drawn properly.

Polybar does no text shaping and no bidi: it draws Persian as isolated
letters in left-to-right order, whatever the font. So the title is shaped
here (arabic_reshaper) and put in visual order (python-bidi) before polybar
sees it. Changing fonts alone could never fix this.

Follows i3 over IPC (window and workspace events), so it updates on focus
and on title change without polling.
"""
import json, subprocess, sys
try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except ImportError:  # pip3 install --user arabic-reshaper python-bidi
    arabic_reshaper = None

MAX = 70


def has_rtl(s):
    return any("֐" <= c <= "ࣿ" or "יִ" <= c <= "ﻼ" for c in s)


def show(title):
    # bidi marks (LRM, RLM, embeddings, isolates) have no glyph in these
    # fonts and showed up as boxes at the ends of Chromium titles
    title = "".join(c for c in (title or "") if c not in "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
    title = title.replace("%", "%%")
    if len(title) > MAX:
        title = title[:MAX - 1] + "…"
    if arabic_reshaper and has_rtl(title):
        title = get_display(arabic_reshaper.reshape(title))
    print(title, flush=True)


def focused_title():
    tree = json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout)
    stack = [tree]
    while stack:
        n = stack.pop()
        if n.get("focused"):
            return n.get("name") if n.get("window") else ""
        stack += n.get("nodes", []) + n.get("floating_nodes", [])
    return ""


show(focused_title())
p = subprocess.Popen(["i3-msg", "-t", "subscribe", "-m", '["window","workspace"]'],
                     stdout=subprocess.PIPE, text=True)
for line in p.stdout:
    try:
        ev = json.loads(line)
    except ValueError:
        continue
    if "container" in ev and ev.get("change") in ("focus", "title"):
        if ev["container"].get("focused"):
            show(ev["container"].get("name"))
    elif ev.get("change") in ("focus", "init", "empty", "close"):
        show(focused_title())
    elif ev.get("change") == "close":
        show(focused_title())
