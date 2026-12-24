#!/usr/bin/env python3
"""Bottom-right hot corner: push the pointer there and the notifications
sidebar (notify-panel.py) opens.

A 2x2 input-only window sits in that corner of every monitor and waits for
the pointer to enter it, so nothing polls the pointer while it is elsewhere.
The pointer must still be in the corner 150 ms later: passing through on the
way to the bottom bar's battery should not open anything.

Every few seconds the windows are raised again (polybar's bottom bar is a
dock and comes back on top after a restart) and rebuilt if the monitors
changed. One instance, by lock, like notify-log.py.
"""
import fcntl, os, select, subprocess, sys, time
from Xlib import X, display

HERE = os.path.dirname(os.path.realpath(__file__))
PANEL = os.path.join(HERE, "notify-panel.py")
PID = os.path.expanduser("~/.cache/notify-panel.pid")
SIZE = 2
DWELL = 0.15

lock = open(os.path.expanduser("~/.cache/hot-corner.lock"), "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)

d = display.Display()
root = d.screen().root


def monitors():
    # by CRTC: Ubuntu 22.04's python-xlib (0.29) has no get_monitors
    res = root.xrandr_get_screen_resources()
    out = set()
    for c in res.crtcs:
        i = d.xrandr_get_crtc_info(c, res.config_timestamp)
        if i.mode and i.width:
            out.add((i.x, i.y, i.width, i.height))
    return sorted(out)


def build(mons):
    wins = []
    for x, y, w, h in mons:
        cx, cy = x + w - SIZE, y + h - SIZE
        win = root.create_window(cx, cy, SIZE, SIZE, 0, 0, X.InputOnly,
                                 X.CopyFromParent, override_redirect=True,
                                 event_mask=X.EnterWindowMask)
        win.map()
        wins.append((win, cx, cy))
    d.flush()
    return wins


def panel_open():
    try:
        pid = int(open(PID).read())
        return b"notify-panel" in open(f"/proc/{pid}/cmdline", "rb").read()
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        return False


mons = monitors()
wins = build(mons)
last = 0.0
while True:
    if not d.pending_events():
        select.select([d.fileno()], [], [], 3)
    while d.pending_events():
        e = d.next_event()
        if e.type != X.EnterNotify or time.time() - last < 1:
            continue
        time.sleep(DWELL)
        p = root.query_pointer()
        hit = any(cx - 2 <= p.root_x < cx + SIZE + 2 and cy - 2 <= p.root_y < cy + SIZE + 2
                  for _, cx, cy in wins)
        if hit and not panel_open():
            subprocess.Popen([PANEL, "--corner"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)
            last = time.time()
    now = monitors()
    if now != mons:
        for w, _, _ in wins:
            w.destroy()
        mons, wins = now, build(now)
    for w, _, _ in wins:
        w.configure(stack_mode=X.Above)
    d.flush()
