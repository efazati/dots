#!/usr/bin/env python3
"""Keeps every desktop notification in ~/.cache/notify-log.jsonl.

dunst 1.5 (Ubuntu 22.04, system76) has no `dunstctl history` to read back,
and dunst's own `script` rule only fires when a notification is *shown*, so
the ones held back while muted would be missing, which are exactly the ones
worth reading later. So this watches the session bus instead: every Notify
call, whoever shows it and whether or not it is shown. The same on arch
(dunst 1.13) keeps one log format on both machines.

One instance: a second start finds the lock held and exits, so i3 and
notify-panel.py can both start it without care.
"""
import fcntl, json, os, re, sys, time
import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

LOG = os.path.expanduser("~/.cache/notify-log.jsonl")
KEEP = 300  # lines kept; trimmed when the file reaches twice that

lock = open(os.path.expanduser("~/.cache/notify-log.lock"), "w")
try:
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(0)

lines = 0
try:
    with open(LOG) as f:
        lines = sum(1 for _ in f)
except FileNotFoundError:
    pass


def write(entry):
    global lines
    with open(LOG, "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    lines += 1
    if lines >= 2 * KEEP:
        with open(LOG) as f:
            tail = f.readlines()[-KEEP:]
        tmp = LOG + ".tmp"
        with open(tmp, "w") as f:
            f.writelines(tail)
        os.replace(tmp, LOG)
        lines = len(tail)


def on_message(_bus, msg):
    if msg.get_member() != "Notify" or msg.get_interface() != "org.freedesktop.Notifications":
        return
    try:
        app, _rid, icon, summary, body, _actions, hints = msg.get_args_list()[:7]
    except ValueError:
        return
    if not (summary or body):
        return
    write({"t": int(time.time()), "app": str(app), "icon": str(icon),
           "summary": str(summary), "body": re.sub(r"<[^>]+>", "", str(body)),
           "urgency": int(hints.get("urgency", 1))})


# dbus-python, not Gio: a Gio connection turned monitor never hands the
# Notify calls to its filter (tried on system76), while this one does.
DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
bus.add_message_filter(on_message)
bus.call_blocking("org.freedesktop.DBus", "/org/freedesktop/DBus",
                  "org.freedesktop.DBus.Monitoring", "BecomeMonitor", "asu",
                  (["type=method_call,interface=org.freedesktop.Notifications,member=Notify"], 0))
GLib.MainLoop().run()
