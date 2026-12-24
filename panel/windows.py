#!/usr/bin/env python3
"""The open windows, down the left edge: the top-left hot corner's panel
(bin/hot-corner), in place of rofi's window list, which he found plain
(24 Dec 2026).

One card per workspace, its number in a badge (blue where focus is, gold
where a monitor shows it), grouped by monitor when there is more than one.
The tabs of a tabbed or stacked container hang together on a line, as they
do on screen; the scratchpad comes last, dimmed. One click goes to a window,
the arrows and Enter too. No search: he did not want it. How it opens and
closes is panel/side.py's, shared with the notifications.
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
.mon { color: #5C6370; font-size: 7pt; font-weight: bold; letter-spacing: 2px; margin: 8px 16px 6px 16px; }
.ws { background: #1A1D24; border: 1px solid #262B35; border-radius: 12px; margin: 0 12px 10px 12px; padding: 8px 6px 6px 6px; }
.ws.cur { border-color: #34466b; background-image: linear-gradient(160deg, #1d2535, #1A1D24 60%); }
.ws.hidden { background: #16181E; }
.ws-head { margin: 0 6px 6px 6px; }
.badge { background: #262B35; color: #B8BFCC; border-radius: 7px; padding: 1px 7px; font-weight: bold; font-size: 9pt; }
.badge.shown { background: #3a331f; color: #F0C674; }
.badge.cur { background: #6CB6FF; color: #0E1420; }
.ws-name { color: #E6E9EF; font-weight: bold; font-size: 10pt; }
.ws-count { color: #5C6370; font-size: 8pt; }
.tabs { border-left: 2px solid #2E333D; margin: 2px 0 4px 16px; padding-left: 2px; }
.tabs-tag { color: #5C6370; font-size: 7pt; font-weight: bold; letter-spacing: 1px; margin: 2px 8px 2px 8px; }
.win { background: none; border: none; border-radius: 9px; padding: 5px 8px; box-shadow: none; text-shadow: none; }
.win:hover, .win.sel { background: #262A33; }
.win.focused { background: #22324a; }
.tile { background: #232833; border-radius: 8px; padding: 4px; }
.win.focused .tile { background: #2c3e5c; }
.win-title { color: #E6E9EF; }
.win.hid .win-title { color: #8B93A1; }
.win-app { color: #8B93A1; font-size: 8pt; }
.dot { color: #6CB6FF; font-size: 8pt; }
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
    """[(output, [(workspace, groups, focused?, shown?), ...]), ...], the
    scratchpad last as its own "Hidden" output."""
    tree = json.loads(subprocess.run(["i3-msg", "-t", "get_tree"], capture_output=True, text=True).stdout)
    info = {w["name"]: w for w in json.loads(subprocess.run(["i3-msg", "-t", "get_workspaces"],
                                                            capture_output=True, text=True).stdout)}
    outs, hidden = [], []
    for o in tree.get("nodes", []):
        if o.get("name") == "__i3":
            for n in o.get("nodes", []):
                for w in n.get("nodes", []):
                    if w.get("name") == "__i3_scratch":
                        hidden.extend(leaves(w))
            continue
        wss = []
        for con in o.get("nodes", []):
            if con.get("type") != "con":
                continue  # the bars' dock areas
            for w in con.get("nodes", []):
                g = groups(w)
                if g:
                    i = info.get(w["name"], {})
                    wss.append((w["name"], g, i.get("focused"), i.get("visible")))
        if wss:
            outs.append((o["name"], wss))
    if hidden:
        outs.append(("Hidden", [("Hidden", [("", [w]) for w in hidden], False, False)]))
    return outs


class Windows(side.SidePanel):
    def __init__(self):
        super().__init__("left", WIDTH, corner="tl")
        self.rows = []  # (button, window, hidden?) in order, for the keys
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        head = Gtk.Box(spacing=8)
        head.get_style_context().add_class("head")
        head.pack_start(label("Windows", "title", wrap=False), False, False, 0)
        self.count = label("", "dim", wrap=False)
        head.pack_end(self.count, False, False, 0)
        outer.pack_start(head, False, False, 0)
        self.list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.add(self.list)
        outer.pack_start(scroll, True, True, 0)
        self.add(outer)
        self.sel = 0
        self.fill(workspaces())

    def on_key(self, w, e):
        if e.keyval in (Gdk.KEY_Down, Gdk.KEY_Up) and self.rows:
            self.sel = (self.sel + (1 if e.keyval == Gdk.KEY_Down else -1)) % len(self.rows)
            self.mark()
            return True
        if e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter) and self.rows:
            _, win, hid = self.rows[self.sel]
            self.go(win, hid)
            return True
        return super().on_key(w, e)

    def fill(self, outs):
        many = len([o for o in outs if o[0] != "Hidden"]) > 1
        total = 0
        for out, wss in outs:
            if many and out != "Hidden":
                self.list.pack_start(label(out.upper(), "mon", wrap=False), False, False, 0)
            for ws, gs, cur, shown in wss:
                hid = ws == "Hidden"
                card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
                ctx = card.get_style_context()
                ctx.add_class("ws")
                if cur:
                    ctx.add_class("cur")
                if hid:
                    ctx.add_class("hidden")
                top = Gtk.Box(spacing=8)
                top.get_style_context().add_class("ws-head")
                num, _, name = ws.partition(":")
                if hid:
                    num, name = "·", "Hidden"
                elif not name:
                    num, name = ws[:1], ws
                badge = label(num, "badge" + (" cur" if cur else " shown" if shown else ""), wrap=False)
                top.pack_start(badge, False, False, 0)
                top.pack_start(label(name, "ws-name", wrap=False), True, True, 0)
                n = sum(len(w) for _, w in gs)
                total += n
                top.pack_end(label(str(n), "ws-count", wrap=False), False, False, 0)
                card.pack_start(top, False, False, 0)
                for tag, wins in gs:
                    if tag:
                        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
                        box.get_style_context().add_class("tabs")
                        box.pack_start(label(f"{tag} · {len(wins)}", "tabs-tag", wrap=False), False, False, 0)
                        for w in wins:
                            box.pack_start(self.row(w, hid), False, False, 0)
                        card.pack_start(box, False, False, 0)
                    else:
                        card.pack_start(self.row(wins[0], hid), False, False, 0)
                self.list.pack_start(card, False, False, 0)
        self.count.set_text(str(total))
        # start on the focused window, so Enter right away does nothing odd
        self.sel = next((i for i, (_, w, _h) in enumerate(self.rows) if w.get("focused")), 0)
        self.list.show_all()
        self.mark()

    def row(self, w, hid):
        p = w.get("window_properties") or {}
        cls = p.get("class") or ""
        b = Gtk.Button()
        ctx = b.get_style_context()
        ctx.add_class("win")
        if w.get("focused"):
            ctx.add_class("focused")
        if hid:
            ctx.add_class("hid")
        box = Gtk.Box(spacing=10)
        tile = Gtk.Box()
        tile.get_style_context().add_class("tile")
        img = icon_for(cls, p.get("instance") or "")
        img.set_pixel_size(22)
        tile.pack_start(img, False, False, 0)
        tile.set_valign(Gtk.Align.CENTER)
        box.pack_start(tile, False, False, 0)
        txt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        txt.set_valign(Gtk.Align.CENTER)
        title = label(p.get("title") or w.get("name") or cls, "win-title", wrap=False)
        txt.pack_start(title, False, False, 0)
        txt.pack_start(label(name_for(cls, p.get("instance") or ""), "win-app", wrap=False), False, False, 0)
        box.pack_start(txt, True, True, 0)
        if w.get("focused"):
            box.pack_end(label("●", "dot", wrap=False), False, False, 0)
        b.add(box)
        b.connect("clicked", lambda *_: self.go(w, hid))
        b.connect("enter-notify-event", lambda *_: self.hover(b))
        self.rows.append((b, w, hid))
        return b

    def hover(self, b):
        self.sel = next((i for i, (x, _, _h) in enumerate(self.rows) if x is b), self.sel)
        self.mark()

    def mark(self):
        for i, (b, _, _h) in enumerate(self.rows):
            ctx = b.get_style_context()
            (ctx.add_class if i == self.sel else ctx.remove_class)("sel")

    def go(self, w, hid):
        # a scratchpad window comes out where he is; any other is gone to
        subprocess.run(["i3-msg", "-q", f"[con_id={w['id']}] {'scratchpad show' if hid else 'focus'}"])
        self.quit()


def GLib_escape(s):
    from gi.repository import GLib
    return GLib.markup_escape_text(s)


side.run(Windows, CSS, PID)
