#!/usr/bin/env python3
"""The notifications sidebar, opened from the bell in polybar or the
bottom-right hot corner (bin/hot-corner).

Lists what notify-log.py kept, newest first, the recent ones until the
list icon asks for all (the cleared ones too, dimmed), down the right
edge of the monitor the pointer is on; today at its foot (panel/today.py:
the next meeting, the weather, the clocks). How it opens and closes is panel/side.py's, shared with the
window list.
"""
import datetime, html, json, os, subprocess, sys, time
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "panel"))
import side
from side import Gdk, GLib, Gtk, icon_button, label
import today

HERE = os.path.dirname(os.path.realpath(__file__))
LOG = os.path.expanduser("~/.cache/notify-log.jsonl")
# Clear and × only put rows out of sight; the log keeps them and the list
# icon brings them back, dimmed. They used to write the log back without
# them, and he wanted back what he had cleared (24 Dec 2026): a clear is a
# "seen", not a delete. The log trims itself at 300 lines (notify-log.py),
# so nothing here grows without end.
CLEARED = os.path.expanduser("~/.cache/notify-cleared.json")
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
.card.gone { opacity: 0.45; }
.list-end { border-bottom: 1px solid #2E333D; margin-bottom: 8px; }
"""


def read_log():
    try:
        with open(LOG) as f:
            rows = [json.loads(l) for l in f if l.strip()]
    except FileNotFoundError:
        rows = []
    return rows[::-1]


def read_cleared():
    try:
        with open(CLEARED) as f:
            c = json.load(f)
        return float(c.get("before", 0)), set(c.get("dropped", []))
    except (FileNotFoundError, ValueError, AttributeError):
        return 0.0, set()


def write_cleared(before, dropped):
    # Only drops newer than the last clear need remembering.
    dropped = sorted(t for t in dropped if t > before)
    with open(CLEARED + ".tmp", "w") as f:
        json.dump({"before": before, "dropped": dropped}, f)
    os.replace(CLEARED + ".tmp", CLEARED)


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
        self.before, self.dropped = read_cleared()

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
        live = [r for r in self.rows if not self.gone(r)]
        since = time.time() - RECENT
        recent = [r for r in live if r.get("t", 0) >= since]
        show = self.rows if self.all.get_active() else (recent if len(recent) >= FEW else live[:FEW])
        if not show:
            self.list.pack_start(label("All clear" if self.rows else "Nothing yet", "empty"), False, False, 0)
            self.list.get_children()[0].set_xalign(0.5)
        hidden = len(self.rows) - len(show)
        self.count.set_text(f"+{hidden} more" if hidden else "")
        self.all.set_tooltip_text("Show the recent ones" if self.all.get_active()
                                  else f"Show all {len(self.rows)}, cleared ones too")
        for r in show:
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            card.get_style_context().add_class("card")
            if self.gone(r):
                card.get_style_context().add_class("gone")
            if r.get("urgency") == 2:
                card.get_style_context().add_class("crit")
            top = Gtk.Box()
            top.pack_start(label(f"{r.get('app') or 'notification'} · {ago(r['t'])}", "app"), True, True, 0)
            x = Gtk.Button(label="×")
            x.get_style_context().add_class("x")
            x.set_valign(Gtk.Align.START)
            x.connect("clicked", self.drop, r.get("t", 0))
            if not self.gone(r):
                top.pack_end(x, False, False, 0)
            card.pack_start(top, False, False, 0)
            if r.get("summary"):
                card.pack_start(label(r["summary"], "sum", 2), False, False, 0)
            if r.get("body"):
                card.pack_start(label(html.unescape(r["body"]), "body", 6), False, False, 0)
            self.list.pack_start(card, False, False, 0)
        self.list.show_all()

    def gone(self, r):
        t = r.get("t", 0)
        return t <= self.before or t in self.dropped

    def drop(self, _btn, t):
        self.dropped.add(t)
        write_cleared(self.before, self.dropped)
        self.fill()

    def clear(self, _btn):
        self.before = max([r.get("t", 0) for r in self.rows] + [time.time()])
        self.dropped = set()
        write_cleared(self.before, self.dropped)
        subprocess.run(["dunstctl", "close-all"], capture_output=True)
        self.fill()


side.run(Panel, CSS + today.CSS, PID)
