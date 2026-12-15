#!/usr/bin/env python3
"""Focused window title for polybar, with Persian drawn properly.

Polybar does no text shaping and no bidi: it draws Persian as isolated
letters in left-to-right order, whatever the font. So the title is shaped
here (arabic_reshaper) and put in visual order (python-bidi) before polybar
sees it. Changing fonts alone could never fix this.

Follows i3 over IPC (window and workspace events), so it updates on focus
and on title change without polling. In a tabbed or stacked container it
shows every tab, the focused one highlighted, and a click focuses a tab.
"""
import json, subprocess, sys
try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except ImportError:  # pip3 install --user arabic-reshaper python-bidi
    arabic_reshaper = None

MAX = 70      # one title on its own
ROOM = 110    # all the tabs together
ACTIVE = "%{u#6CB6FF}%{+u}%{F#E6E9EF}"  # like the workspace underline
OTHER = "%{F#8B93A1}"
SEP = "%{F#343A46}|%{F-}"


def has_rtl(s):
    return any("\u0590" <= c <= "\u08ff" or "\ufb1d" <= c <= "\ufefc" for c in s)


def clean(title, limit):
    # bidi marks (LRM, RLM, embeddings, isolates) have no glyph in these
    # fonts and showed up as boxes at the ends of Chromium titles
    title = "".join(c for c in (title or "") if c not in "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069")
    if len(title) > limit:
        title = title[:limit - 1] + "…"
    if arabic_reshaper and has_rtl(title):
        title = get_display(arabic_reshaper.reshape(title))
    return title.replace("%", "%%")


def tree():
    return json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout)


def find_focused(n, parent=None):
    if n.get("focused"):
        return n, parent
    for c in n.get("nodes", []) + n.get("floating_nodes", []):
        r = find_focused(c, n)
        if r:
            return r
    return None


def leaf_name(n):
    # a tab can hold a split container; name it after its focused window
    while n.get("nodes"):
        f = n.get("focus") or [n["nodes"][0]["id"]]
        n = next((c for c in n["nodes"] if c["id"] == f[0]), n["nodes"][0])
    return n.get("name") or ""


# FontAwesome 4 (polybar font slot T5): a window with a title bar for tabs,
# a bulleted list for stacked, columns side by side, rows one above another
LAYOUT = {"tabbed": "\uf2d0", "stacked": "\uf03a", "splith": "\uf0db", "splitv": "\uf0c9"}


def layout_tag(parent):
    """The layout of the container the focused window sits in. A click moves
    to the next one (tabbed, stacked, split), the same as $mod+w/e do."""
    name = LAYOUT.get((parent or {}).get("layout"), "")
    if not name:
        return ""
    return "%%{A1:i3-msg -q layout toggle all; i3-msg -q -t send_tick:}%%{F#8B93A1}%%{T5}%s%%{T-}%%{F-}%%{A}  " % name


def render():
    """The tabs of the focused container when it is tabbed or stacked, else
    the focused title. i3 draws its own tab bar only as a thin coloured
    strip (font size 0 in the i3 config): the names live here, one bar."""
    r = find_focused(tree())
    if not r:
        return ""
    node, parent = r
    if not node.get("window"):
        return ""
    if parent and parent.get("layout") in ("tabbed", "stacked") and len(parent.get("nodes", [])) > 1:
        tabs = parent["nodes"]
        each = max(12, ROOM // len(tabs))
        focus_id = (parent.get("focus") or [None])[0]
        out = []
        for t in tabs:
            name = clean(leaf_name(t), each)
            style = ACTIVE if t["id"] == focus_id else OTHER
            out.append("%%{A1:i3-msg -q [con_id=%d] focus:}%s %s %%{-u}%%{F-}%%{A}" % (t["id"], style, name))
        return layout_tag(parent) + SEP.join(out)
    return layout_tag(parent) + clean(node.get("name"), MAX)


def show():
    print(render(), flush=True)


show()
# A layout change sends no window or workspace event: keys show up as a
# binding event, and the icon click sends a tick, so both redraw at once.
p = subprocess.Popen(["i3-msg", "-t", "subscribe", "-m", '["window","workspace","binding","tick"]'],
                     stdout=subprocess.PIPE, text=True)
last = None
for line in p.stdout:
    out = render()
    if out != last:
        print(out, flush=True)
        last = out
