#!/usr/bin/env python3
"""glance hides itself once he is done with it (his ask, 24 Dec 2026).

It stands over the workspace, so anything else taking focus (another window,
a tab of the workspace under it, a link it opened in the browser) or another
workspace means he has moved on: the glance window goes back to i3's
scratchpad, where Super+d or the bottom-left corner find it as it was left.

Follows i3 over IPC like polybar's title.py: no polling. One instance, by
lock; i3 starts it at login and bin/glance starts it too.
"""
import fcntl, json, os, subprocess, sys

lock = open(os.path.expanduser("~/.cache/glance-watch.lock"), "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)


def is_glance(con):
    return ((con or {}).get("window_properties") or {}).get("class", "").startswith("glance-")


def hide():
    subprocess.run(["i3-msg", "-q", '[class="^glance-" floating] move scratchpad'])


p = subprocess.Popen(["i3-msg", "-t", "subscribe", "-m", '["window","workspace"]'],
                     stdout=subprocess.PIPE, text=True)


def focused(n):
    if n.get("focused"):
        return n
    for k in n.get("nodes", []) + n.get("floating_nodes", []):
        f = focused(k)
        if f:
            return f


# Where focus is now, not where the next event says: started while glance
# was up, it otherwise missed the first move away.
tree = json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout)
glance_focused = is_glance(focused(tree))
for line in p.stdout:
    try:
        e = json.loads(line)
    except ValueError:
        continue
    if "container" in e:  # a window event
        if e.get("change") != "focus":
            continue
        now = is_glance(e["container"])
        if glance_focused and not now:
            hide()
        glance_focused = now
    elif e.get("change") == "focus":
        # Another workspace: whatever glance was up stays behind on the old
        # one, and showing it there on the way back would be a surprise.
        hide()
        glance_focused = False
