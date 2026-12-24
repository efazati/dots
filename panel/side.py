"""What the desktop's side panels share: the notifications on the right
(dunst/notify-panel.py) and the open windows on the left (panel/windows.py).

A panel is a popup that grabs the pointer, the way a menu does, rather than
an i3 window that closes on focus-out: i3 focuses whatever the mouse passes
over, so a focus-out panel closed as soon as the pointer left it on its way
anywhere. With the grab, a click outside comes here and closes the panel;
the button or corner that opened it never sees that click, which is what
makes a second click a close and not a reopen.

It also closes on Escape and when the pointer goes more than AWAY px from
it (his ask, 24 Dec 2026: one way out, and the corner brings it back).
Running the same panel again while it is open closes it, for a key.
"""
import os, signal, subprocess, sys

# The session's bus and runtime dir, if whoever started this left them out.
# i3-msg exec did (24 Dec 2026): the control centre came up without them, and
# playerctl, dunstctl and pactl, which find the session by them, did nothing,
# so Play did not play. They are the same path for every session of a user.
_run = f"/run/user/{os.getuid()}"
if os.path.isdir(_run):
    os.environ.setdefault("XDG_RUNTIME_DIR", _run)
    if os.path.exists(_run + "/bus"):
        os.environ.setdefault("DBUS_SESSION_BUS_ADDRESS", f"unix:path={_run}/bus")
import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango

TOP = 44     # under the top bar (24pt + its 4pt border)
BOTTOM = 44  # above the bottom bar
AWAY = 120
DOTS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))

# bin/hot-corner's corners. While a panel is open its grab keeps the pointer
# from the corner windows, so a push into another corner went nowhere (his
# report, 24 Dec 2026): the panel watches the corners itself and hands over.
CORNERS = {
    "bl": [os.path.join(DOTS, "bin/glance"), "1"],
    "tl": [os.path.join(DOTS, "panel/windows.py")],
    "br": [os.path.join(DOTS, "dunst/notify-panel.py"), "--corner"],
}

# One palette with polybar and dunst
BASE_CSS = b"""
window { background: #14161B; }
window.right { border-left: 1px solid #2E333D; }
window.left { border-right: 1px solid #2E333D; }
window.drop { border-bottom: 1px solid #2E333D; }
.head { padding: 12px 14px 8px 14px; }
.title { color: #E6E9EF; font-weight: bold; font-size: 11pt; }
.btn { background: #1C1F26; color: #B8BFCC; border: 1px solid #2E333D;
       border-radius: 8px; padding: 4px 6px; box-shadow: none; text-shadow: none; }
.btn:hover { background: #262A33; color: #E6E9EF; }
.btn:checked { background: #2E333D; color: #F0C674; border-color: #F0C674; }
.btn image { -gtk-icon-style: symbolic; }
.card { background: #1C1F26; border: 1px solid #2E333D; border-radius: 10px;
        padding: 10px 12px; margin: 0 12px 8px 12px; }
.dim { color: #8B93A1; font-size: 8pt; }
.empty { color: #5C6370; margin-top: 40px; }
scrollbar slider { background: #2E333D; min-width: 4px; }
"""


def claim(name):
    """The pid file for this panel: a panel already open is closed and this
    run ends; otherwise this run is the panel. Only a pid that is still this
    panel counts: one that died without removing the file leaves a number
    the system may since have given to anything else."""
    pidfile = os.path.expanduser(f"~/.cache/{name}.pid")
    try:
        pid = int(open(pidfile).read())
        if os.path.basename(sys.argv[0]).encode() in open(f"/proc/{pid}/cmdline", "rb").read():
            os.kill(pid, signal.SIGTERM)
            sys.exit(0)
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        pass
    open(pidfile, "w").write(str(os.getpid()))
    return pidfile


def label(text, cls, lines=0, wrap=True):
    # Persian lines start at the right, as they would in a chat
    rtl = Pango.find_base_dir(text, -1) == Pango.Direction.RTL
    l = Gtk.Label(label=text, xalign=1 if rtl else 0)
    for c in cls.split():
        l.get_style_context().add_class(c)
    if not wrap:
        l.set_ellipsize(Pango.EllipsizeMode.END)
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


class SidePanel(Gtk.Window):
    """Full height down one edge of the monitor the pointer is on."""

    def __init__(self, side, width, corner=None, full=True, away=True):
        """full: down the whole edge; otherwise as tall as what is in it,
        from the top (the control centre). away: close when the pointer
        goes away; without it only a click outside or Escape closes it."""
        super().__init__(type=Gtk.WindowType.POPUP)
        self.corner, self.in_corner, self.full, self.away = corner, 0, full, away
        self.side, self.width = side, width
        self.get_style_context().add_class(side)
        if not full:
            self.get_style_context().add_class("drop")
        self.place()
        self.watch()
        self.connect("key-press-event", self.on_key)
        self.connect("button-press-event", self.on_click)
        self.connect("map-event", self.grab)

    def watch(self):
        GLib.timeout_add(100, self.watch_pointer)

    def place(self):
        """On the monitor the pointer is on, again each time it shows."""
        side, width, full = self.side, self.width, self.full
        disp = Gdk.Display.get_default()
        _, px, py = disp.get_default_seat().get_pointer().get_position()[0:3]
        geo = disp.get_monitor_at_point(px, py).get_geometry()
        x = geo.x + geo.width - width if side == "right" else geo.x
        self.move(x, geo.y + TOP)
        self.set_size_request(width, geo.height - TOP - BOTTOM if full else -1)
        # From the screen's top to its bottom: the bar button above and the
        # corner below both count as near. A drop-down ends where it does.
        self.area = (x, geo.y, x + width, geo.y + geo.height)
        self.top = geo.y + TOP

    def on_key(self, _w, e):
        if e.keyval == Gdk.KEY_Escape:
            self.quit()
            return True
        return False

    def grab(self, *_):
        seat = Gdk.Display.get_default().get_default_seat()
        # Another client may still hold the pointer for a moment (polybar's
        # own click); try again shortly rather than open without a grab.
        if seat.grab(self.get_window(), Gdk.SeatCapabilities.ALL, True,
                     None, None, None, None) != Gdk.GrabStatus.SUCCESS:
            GLib.timeout_add(50, self.grab)
        return False

    def watch_pointer(self):
        if not self.get_visible():
            return False  # a resident panel, hidden: watched again when shown
        disp = Gdk.Display.get_default()
        _, px, py = disp.get_default_seat().get_pointer().get_position()[0:3]
        g = disp.get_monitor_at_point(px, py).get_geometry()
        left, top = px <= g.x + 1, py <= g.y + 1
        right, bottom = px >= g.x + g.width - 2, py >= g.y + g.height - 2
        c = ("bl" if left and bottom else "tl" if left and top else "br" if right and bottom
             else "tr" if right and top else None)
        if c and c != self.corner:
            # two looks 100 ms apart, as hot-corner wants 150 ms of stay
            self.in_corner += 1
            if self.in_corner >= 2:
                subprocess.Popen(CORNERS[c], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 stdin=subprocess.DEVNULL, start_new_session=True)
                self.quit()
                return False
            return True
        self.in_corner = 0
        if not self.away:
            return True
        x0, y0, x1, y1 = self.area
        if not self.full:
            y1 = self.top + self.get_size()[1]
        if max(x0 - px, 0, px - x1) > AWAY or max(y0 - py, 0, py - y1) > AWAY:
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


def run(panel, css, pidfile):
    provider = Gtk.CssProvider()
    provider.load_from_data(BASE_CSS + css)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    p = panel()
    p.show_all()
    GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: (Gtk.main_quit(), False)[1])
    Gtk.main()
    try:
        os.remove(pidfile)
    except FileNotFoundError:
        pass
