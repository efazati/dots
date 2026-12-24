#!/usr/bin/env python3
"""The notifications sidebar, opened from the bell in polybar.

Lists what notify-log.py kept, newest first, down the right edge of the
monitor the pointer is on. Closes on a second click of the bell, a click
anywhere outside it, Escape, or the pointer going more than AWAY px
from it.

It is a popup that grabs the pointer, the way a menu does, rather than an
i3 window that closes on focus-out: i3 focuses whatever the mouse passes
over, so a focus-out panel closed as soon as the pointer left it on its way
anywhere. With the grab, a click outside (the bell included) comes here and
closes the panel; the bell never sees it, which is what makes the second
click a close and not a reopen.

Running it again while one is open closes that one instead, for a key
binding.
"""
import datetime, html, json, os, signal, subprocess, sys
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango

HERE = os.path.dirname(os.path.realpath(__file__))
LOG = os.path.expanduser("~/.cache/notify-log.jsonl")
PID = os.path.expanduser("~/.cache/notify-panel.pid")
FEW = 10     # shown until the list icon asks for all
WIDTH = 400
TOP = 44     # under the top bar (24pt + its 4pt border)
BOTTOM = 44  # above the bottom bar
AWAY = 120   # this far from the panel and it goes

# A second run closes the open panel.
# Only if that pid is still a panel: one that died without removing the
# file leaves a number the system may since have given to anything else.
try:
    pid = int(open(PID).read())
    if b"notify-panel" in open(f"/proc/{pid}/cmdline", "rb").read():
        os.kill(pid, signal.SIGTERM)
        sys.exit(0)
except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
    pass
open(PID, "w").write(str(os.getpid()))

# The log only exists while the logger runs; i3 starts it, this makes sure.
subprocess.Popen([os.path.join(HERE, "notify-log.py")], stdout=subprocess.DEVNULL,
                 stderr=subprocess.DEVNULL, start_new_session=True)

CSS = b"""
window { background: #14161B; border-left: 1px solid #2E333D; }
.head { padding: 12px 14px 8px 14px; }
.title { color: #E6E9EF; font-weight: bold; font-size: 11pt; }
.muted { color: #EF6B73; font-size: 9pt; }
.btn { background: #1C1F26; color: #B8BFCC; border: 1px solid #2E333D;
       border-radius: 8px; padding: 4px 6px; box-shadow: none; text-shadow: none; }
.btn:hover { background: #262A33; color: #E6E9EF; }
.btn:checked { background: #2E333D; color: #F0C674; border-color: #F0C674; }
.btn image { -gtk-icon-style: symbolic; }
.card { background: #1C1F26; border: 1px solid #2E333D; border-radius: 10px;
        padding: 10px 12px; margin: 0 12px 8px 12px; }
.card.crit { border-color: #EF6B73; background: #2A1C20; }
.app { color: #8B93A1; font-size: 8pt; }
.sum { color: #E6E9EF; font-weight: bold; }
.body { color: #B8BFCC; }
.x { background: none; border: none; box-shadow: none; color: #5C6370; padding: 0 4px; min-height: 0; }
.x:hover { color: #E6E9EF; }
.empty { color: #5C6370; margin-top: 40px; }
scrollbar slider { background: #2E333D; min-width: 4px; }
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


def label(text, cls, lines=0, wrap=True):
    # Persian lines start at the right, as they would in a chat
    rtl = Pango.find_base_dir(text, -1) == Pango.Direction.RTL
    l = Gtk.Label(label=text, xalign=1 if rtl else 0)
    l.get_style_context().add_class(cls)
    if not wrap:
        return l
    l.set_line_wrap(True)
    l.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
    l.set_max_width_chars(1)  # let the card's width decide, not the text
    if lines:
        l.set_lines(lines)
        l.set_ellipsize(Pango.EllipsizeMode.END)
    return l


def icon_button(icon, tip, kind=Gtk.Button):
    b = kind()
    b.add(Gtk.Image.new_from_icon_name(icon, Gtk.IconSize.MENU))
    b.set_tooltip_text(tip)
    b.get_style_context().add_class("btn")
    b.set_valign(Gtk.Align.CENTER)
    return b


class Panel(Gtk.Window):
    def __init__(self):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.rows = read_log()
        disp = Gdk.Display.get_default()
        _, px, py = disp.get_default_seat().get_pointer().get_position()[0:3]
        geo = disp.get_monitor_at_point(px, py).get_geometry()
        self.move(geo.x + geo.width - WIDTH, geo.y + TOP)
        self.set_size_request(WIDTH, geo.height - TOP - BOTTOM)
        # It goes when the pointer goes away, from the bell as from the
        # corner (his ask: one way out, then the corner brings it back).
        # The area runs from the screen's top to its bottom, so the bell
        # above it and the corner below it both count as near.
        self.area = (geo.x + geo.width - WIDTH, geo.y,
                     geo.x + geo.width, geo.y + geo.height)
        GLib.timeout_add(100, self.watch_pointer)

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
        self.all.connect("toggled", lambda *_: self.fill())
        head.pack_end(self.all, False, False, 0)
        self.count = label("", "app", wrap=False)
        head.pack_end(self.count, False, False, 0)
        outer.pack_start(head, False, False, 0)

        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.list)
        outer.pack_start(scroll, True, True, 0)
        self.add(outer)
        self.fill()

        self.connect("key-press-event", lambda w, e: e.keyval == Gdk.KEY_Escape and self.quit())
        self.connect("button-press-event", self.on_click)
        self.connect("map-event", self.grab)

    def fill(self):
        for c in self.list.get_children():
            c.destroy()
        if not self.rows:
            self.list.pack_start(label("Nothing yet", "empty"), False, False, 0)
            self.list.get_children()[0].set_xalign(0.5)
        show = self.rows if self.all.get_active() else self.rows[:FEW]
        hidden = len(self.rows) - len(show)
        self.count.set_text(f"+{hidden}" if hidden else "")
        self.all.set_tooltip_text("Show the last 10" if self.all.get_active() else f"Show all {len(self.rows)}")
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

    def grab(self, *_):
        seat = Gdk.Display.get_default().get_default_seat()
        # Another client may still hold the pointer for a moment (polybar's
        # own click); try again shortly rather than open without a grab.
        if seat.grab(self.get_window(), Gdk.SeatCapabilities.ALL, True,
                     None, None, None, None) != Gdk.GrabStatus.SUCCESS:
            GLib.timeout_add(50, self.grab)
        return False

    def watch_pointer(self):
        _, px, py = Gdk.Display.get_default().get_default_seat().get_pointer().get_position()[0:3]
        x0, y0, x1, y1 = self.area
        dx = max(x0 - px, 0, px - x1)
        dy = max(y0 - py, 0, py - y1)
        if dx > AWAY or dy > AWAY:
            self.quit()
            return False
        return True

    def on_click(self, _w, e):
        # Root coordinates: a click on a card arrives relative to that
        # card's own window, so e.x/e.y cannot tell inside from outside.
        _, ox, oy = self.get_window().get_origin()
        w, h = self.get_size()
        if not (ox <= e.x_root < ox + w and oy <= e.y_root < oy + h):
            self.quit()
        return False

    def quit(self, *_):
        Gtk.main_quit()


css = Gtk.CssProvider()
css.load_from_data(CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), css,
                                         Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
p = Panel()
p.show_all()
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: (Gtk.main_quit(), False)[1])
Gtk.main()
try:
    os.remove(PID)
except FileNotFoundError:
    pass
