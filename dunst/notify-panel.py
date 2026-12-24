#!/usr/bin/env python3
"""The notifications sidebar, opened from the bell in polybar or the
bottom-right hot corner (bin/hot-corner).

Lists what notify-log.py kept, newest first, the last 10 until the list
icon asks for all, down the right edge of the monitor the pointer is on;
today at its foot (panel/today.py: the next meeting, the weather, the
clocks). How it opens and closes is panel/side.py's, shared with the
window list.
"""
import datetime, html, json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "panel"))
import side
from side import Gdk, GLib, Gtk, icon_button, label
import today

HERE = os.path.dirname(os.path.realpath(__file__))
LOG = os.path.expanduser("~/.cache/notify-log.jsonl")
# Shown until the list icon asks for all: the last three hours (his ask, 24
# Dec 2026: "everything from the last two or three hours"), and never fewer
# than the last ten, so a quiet evening still shows something.
RECENT = 3 * 3600
FEW = 10
WIDTH = 400

PID = side.claim("notify-panel")

# The log only exists while the logger runs; i3 starts it, this makes sure.
subprocess.Popen([os.path.join(HERE, "notify-log.py")], stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, start_new_session=True)

CSS = b"""
.muted { color: #EF6B73; font-size: 9pt; }
.card.crit { border-color: #EF6B73; background: #2A1C20; }
.app { color: #8B93A1; font-size: 8pt; }
.sum { color: #E6E9EF; font-weight: bold; }
.body { color: #B8BFCC; }
.x { background: none; border: none; box-shadow: none; color: #5C6370; padding: 0 4px; min-height: 0; }
.x:hover { color: #E6E9EF; }
.list-end { border-bottom: 1px solid #2E333D; margin-bottom: 8px; }
"""


def read_log():
    try:
        with open(LOG) as f:
            rows = [json.loads(l) for l in f if l.strip()]
    except FileNotFoundError:
        rows = []
    return rows[::-1]  # all of it: a drop or clear writes the file back whole


def write_log(rows_newest_first):
    with open(LOG + ".tmp", "w") as f:
        for r in reversed(rows_newest_first):
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(LOG + ".tmp", LOG)


def ago(t):
    d = datetime.datetime.fromtimestamp(t)
    now = datetime.datetime.now()
    if d.date() == now.date():
        return d.strftime("%H:%M")
    if (now.date() - d.date()).days == 1:
        return "yesterday " + d.strftime("%H:%M")
    return d.strftime("%d %b %H:%M")


def is_paused():
    try:
        return subprocess.run(["dunstctl", "is-paused"], capture_output=True,
                              text=True, timeout=2).stdout.strip() == "true"
    except Exception:
        return False


class Panel(side.SidePanel):
    def __init__(self):
        super().__init__("right", WIDTH, corner="br")
        self.rows = read_log()

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        head = Gtk.Box(spacing=8)
        head.get_style_context().add_class("head")
        head.pack_start(label("Notifications", "title", wrap=False), False, False, 0)
        if is_paused():
            head.pack_start(label("muted", "muted", wrap=False), False, False, 0)
        clear = icon_button("edit-clear-all-symbolic", "Clear all")
        clear.connect("clicked", self.clear)
        head.pack_end(clear, False, False, 0)
        self.all = icon_button("view-list-symbolic", "Show all", Gtk.ToggleButton)
        self.all.connect("toggled", lambda b: (self.today.set_visible(not b.get_active()), self.fill()))
        head.pack_end(self.all, False, False, 0)
        self.count = label("", "app", wrap=False)
        head.pack_end(self.count, False, False, 0)
        outer.pack_start(head, False, False, 0)

        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.list)
        scroll.get_style_context().add_class("list-end")
        outer.pack_start(scroll, True, True, 0)
        # All of them is a long list: the foot steps aside so it has the
        # height (with the foot in place the rest sat below the scroll and
        # looked as if the button had done nothing).
        self.today = today.Today()
        outer.pack_end(self.today, False, False, 0)
        self.add(outer)
        self.fill()

    def fill(self):
        for c in self.list.get_children():
            c.destroy()
        if not self.rows:
            self.list.pack_start(label("Nothing yet", "empty"), False, False, 0)
            self.list.get_children()[0].set_xalign(0.5)
        since = time.time() - RECENT
        recent = [r for r in self.rows if r.get("t", 0) >= since]
        show = self.rows if self.all.get_active() else (recent if len(recent) >= FEW else self.rows[:FEW])
        hidden = len(self.rows) - len(show)
        self.count.set_text(f"+{hidden} older" if hidden else "")
        self.all.set_tooltip_text("Show the last 3 hours" if self.all.get_active() else f"Show all {len(self.rows)}")
        for i, r in enumerate(show):
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            card.get_style_context().add_class("card")
            if r.get("urgency") == 2:
                card.get_style_context().add_class("crit")
            top = Gtk.Box()
            top.pack_start(label(f"{r.get('app') or 'notification'} · {ago(r['t'])}", "app"), True, True, 0)
            x = Gtk.Button(label="×")
            x.get_style_context().add_class("x")
            x.set_valign(Gtk.Align.START)
            x.connect("clicked", self.drop, i)
            top.pack_end(x, False, False, 0)
            card.pack_start(top, False, False, 0)
            if r.get("summary"):
                card.pack_start(label(r["summary"], "sum", 2), False, False, 0)
            if r.get("body"):
                card.pack_start(label(html.unescape(r["body"]), "body", 6), False, False, 0)
            self.list.pack_start(card, False, False, 0)
        self.list.show_all()

    def drop(self, _btn, i):
        del self.rows[i]
        write_log(self.rows)
        self.fill()

    def clear(self, _btn):
        self.rows = []
        write_log([])
        subprocess.run(["dunstctl", "close-all"], capture_output=True)
        self.fill()


side.run(Panel, CSS + today.CSS, PID)
