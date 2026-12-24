#!/usr/bin/env python3
"""The open windows, down the left edge: the top-left hot corner's panel
(bin/hot-corner), in place of rofi's window list, which he found plain
(24 Dec 2026).

Grouped by workspace as polybar names them; the tabs of a tabbed or stacked
container sit together in one card, as they do on screen. The focused window
is marked, glance and the other scratchpad windows come last under Hidden.
One click goes to a window; typing filters, the arrows and Enter work too.
How it opens and closes is panel/side.py's, shared with the notifications.
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import side
from side import Gdk, Gtk, Pango, label
from gi.repository import Gio

DOTS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
WIDTH = 420
PID = side.claim("windows-panel")

CSS = b"""
.search { background: #1C1F26; color: #E6E9EF; border: 1px solid #2E333D; border-radius: 8px;
          padding: 6px 10px; margin: 0 12px 10px 12px; box-shadow: none; caret-color: #6CB6FF; }
.search:focus { border-color: #6CB6FF; }
.ws { color: #8B93A1; font-size: 8pt; font-weight: bold; letter-spacing: 1px; margin: 6px 14px 6px 14px; }
.ws-num { color: #F0C674; }
.group { background: #1C1F26; border: 1px solid #2E333D; border-radius: 10px;
         margin: 0 12px 8px 12px; padding: 4px; }
.group-tag { color: #5C6370; font-size: 7pt; font-weight: bold; letter-spacing: 1px; margin: 4px 8px 2px 8px; }
.win { background: none; border: 1px solid transparent; border-radius: 8px; padding: 6px 8px;
       box-shadow: none; text-shadow: none; }
.win:hover, .win.sel { background: #262A33; }
.win.focused { border-color: #6CB6FF; background: #1e2836; }
.win-title { color: #E6E9EF; }
.win-app { color: #8B93A1; font-size: 8pt; }
"""


# --- icons: the window's class to the icon its .desktop file names

ICONS, NAMES = {}, {}


def _apps():
    yield from Gio.AppInfo.get_all()
    # Snap's .desktop files are only on XDG_DATA_DIRS in some sessions
    # (not over ssh, not always from i3's exec); read them by path too.
    d = "/var/lib/snapd/desktop/applications"
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if f.endswith(".desktop"):
            a = Gio.DesktopAppInfo.new_from_filename(os.path.join(d, f))
            if a:
                yield a


# Keyed by the class the app says it uses, its desktop id, and for a snap
# (slack_slack, telegram-desktop_telegram-desktop) each half of the id. Not
# by executable: every Chromium web app runs "chromium", and one of them
# took Chromium's own icon.
for app in _apps():
    if not isinstance(app, Gio.DesktopAppInfo) or not app.get_icon() or app.get_nodisplay():
        continue
    did = (app.get_id() or os.path.basename(app.get_filename() or "")).removesuffix(".desktop")
    keys = [app.get_startup_wm_class(), did, *did.split("_")]
    for k in keys:
        if k and not k.startswith("chrome-"):
            ICONS.setdefault(k.lower(), app.get_icon())
            NAMES.setdefault(k.lower(), app.get_name())


def keys(cls, inst):
    return [(k or "").lower() for k in (cls, inst, cls.split(".")[-1], cls.split("_")[0], cls.split("-")[0],
                                        cls.lower().removesuffix("desktop") + "-desktop")]


def name_for(cls, inst):
    if cls.startswith("glance-"):
        return f"{cls[7:]} · glance"
    return next((NAMES[k] for k in keys(cls, inst) if k in NAMES), cls)


def icon_for(cls, inst):
    theme = Gtk.IconTheme.get_default()
    if cls.startswith("glance-"):
        cls = "chromium"
    for k in keys(cls, inst):
        if k in ICONS:
            return Gtk.Image.new_from_gicon(ICONS[k], Gtk.IconSize.LARGE_TOOLBAR)
        if k and theme.has_icon(k):
            return Gtk.Image.new_from_icon_name(k, Gtk.IconSize.LARGE_TOOLBAR)
    return Gtk.Image.new_from_icon_name("application-x-executable", Gtk.IconSize.LARGE_TOOLBAR)


# --- i3's tree, as workspaces of groups of windows

def leaves(n):
    if n.get("window"):
        return [n]
    out = []
    for k in n.get("nodes", []) + n.get("floating_nodes", []):
        out += leaves(k)
    return out


def groups(n):
    """A workspace's windows, the tabs of one tabbed or stacked container kept
    together: [(tag, [window, ...]), ...]"""
    out = []

    def walk(c):
        if c.get("window"):
            out.append(("", [c]))
            return
        kids = c.get("nodes", [])
        if c.get("layout") in ("tabbed", "stacked") and len(leaves(c)) > 1:
            out.append(("TABS" if c["layout"] == "tabbed" else "STACK", leaves(c)))
            return
        for k in kids + c.get("floating_nodes", []):
            walk(k)
    walk(n)
    return out


def workspaces():
    tree = json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout)
    out, hidden = [], []

    def walk(n):
        if n.get("type") == "workspace":
            if n["name"] == "__i3_scratch":
                hidden.extend(leaves(n))
            else:
                g = groups(n)
                if g:
                    out.append((n["name"], g))
            return
        for k in n.get("nodes", []):
            walk(k)
    walk(tree)
    if hidden:
        out.append(("Hidden", [("", [w]) for w in hidden]))
    return out


class Windows(side.SidePanel):
    def __init__(self):
        super().__init__("left", WIDTH)
        self.rows = []  # (button, window) in order, for the keys
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        head = Gtk.Box(spacing=8)
        head.get_style_context().add_class("head")
        head.pack_start(label("Windows", "title", wrap=False), False, False, 0)
        self.count = label("", "dim", wrap=False)
        head.pack_end(self.count, False, False, 0)
        outer.pack_start(head, False, False, 0)
        self.search = Gtk.Entry(placeholder_text="Type to filter")
        self.search.get_style_context().add_class("search")
        self.search.connect("changed", lambda *_: self.fill())
        self.search.connect("activate", lambda *_: self.go_sel())
        outer.pack_start(self.search, False, False, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.list)
        outer.pack_start(scroll, True, True, 0)
        self.add(outer)
        self.data = workspaces()
        self.sel = 0
        self.fill()
        self.connect("map-event", lambda *_: self.search.grab_focus())

    def on_key(self, w, e):
        if e.keyval in (Gdk.KEY_Down, Gdk.KEY_Up) and self.rows:
            self.sel = (self.sel + (1 if e.keyval == Gdk.KEY_Down else -1)) % len(self.rows)
            self.mark()
            return True
        return super().on_key(w, e)

    def fill(self):
        for c in self.list.get_children():
            c.destroy()
        q = self.search.get_text().strip().lower()
        self.rows = []
        total = 0
        for ws, gs in self.data:
            shown = []
            for tag, wins in gs:
                wins = [w for w in wins if not q or q in self.text(w).lower()]
                if wins:
                    shown.append((tag, wins))
            total += sum(len(w) for _, w in shown)
            if not shown:
                continue
            num, _, name = ws.partition(":")
            head = Gtk.Label(xalign=0)
            head.get_style_context().add_class("ws")
            if name:
                head.set_markup(f"<span foreground='#F0C674'>{num}</span>  {GLib_escape(name.upper())}")
            else:
                head.set_text(ws.upper())
            self.list.pack_start(head, False, False, 0)
            for tag, wins in shown:
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                card.get_style_context().add_class("group")
                if tag:
                    card.pack_start(label(f"{tag} · {len(wins)}", "group-tag", wrap=False), False, False, 0)
                for w in wins:
                    card.pack_start(self.row(w), False, False, 0)
                self.list.pack_start(card, False, False, 0)
        self.count.set_text(str(total))
        if not self.rows:
            self.list.pack_start(label("No window matches", "empty", wrap=False), False, False, 0)
        self.sel = min(self.sel, max(len(self.rows) - 1, 0)) if not q else 0
        self.list.show_all()
        self.mark()

    @staticmethod
    def text(w):
        p = w.get("window_properties") or {}
        return f"{p.get('title') or w.get('name') or ''} {p.get('class') or ''}"

    def row(self, w):
        p = w.get("window_properties") or {}
        cls = p.get("class") or ""
        b = Gtk.Button()
        b.get_style_context().add_class("win")
        if w.get("focused"):
            b.get_style_context().add_class("focused")
        box = Gtk.Box(spacing=10)
        img = icon_for(cls, p.get("instance") or "")
        img.set_pixel_size(24)
        box.pack_start(img, False, False, 0)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        title = label(p.get("title") or w.get("name") or cls, "win-title", wrap=False)
        title.set_ellipsize(Pango.EllipsizeMode.END)
        txt.pack_start(title, False, False, 0)
        txt.pack_start(label(name_for(cls, p.get("instance") or ""), "win-app", wrap=False), False, False, 0)
        box.pack_start(txt, True, True, 0)
        b.add(box)
        b.connect("clicked", lambda *_: self.go(w))
        b.connect("enter-notify-event", lambda *_: self.hover(b))
        self.rows.append((b, w))
        return b

    def hover(self, b):
        self.sel = next((i for i, (x, _) in enumerate(self.rows) if x is b), self.sel)
        self.mark()

    def mark(self):
        for i, (b, _) in enumerate(self.rows):
            ctx = b.get_style_context()
            (ctx.add_class if i == self.sel else ctx.remove_class)("sel")

    def go_sel(self):
        if self.rows:
            self.go(self.rows[self.sel][1])

    def go(self, w):
        # a scratchpad window comes out where he is; any other is gone to
        hidden = bool(self.data) and self.data[-1][0] == "Hidden" and \
            any(x is w for _, xs in self.data[-1][1] for x in xs)
        cls = (w.get("window_properties") or {}).get("class") or ""
        if hidden and cls.startswith("glance-"):
            # glance's own way, so it fills the screen and the other steps aside
            n = "2" if cls == "glance-ISC" else "1"
            subprocess.Popen([os.path.join(DOTS, "bin/glance"), n], start_new_session=True)
        else:
            subprocess.run(["i3-msg", "-q", f"[con_id={w['id']}] {'scratchpad show' if hidden else 'focus'}"])
        self.quit()


def GLib_escape(s):
    from gi.repository import GLib
    return GLib.markup_escape_text(s)


side.run(Windows, CSS, PID)
