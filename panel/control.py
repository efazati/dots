#!/usr/bin/env python3
"""The control centre: the top-right hot corner's panel (bin/hot-corner),
his pick of 24 Dec 2026.

  clock and battery
  tiles: Wi-Fi, Bluetooth, VPN, do not disturb, caffeine, microphone; a
    click switches, a right click opens the details (Wi-Fi networks here,
    Bluetooth's manager, the VPN menu)
  volume with the output device, the microphone, the screen's brightness
  keyboard layout, screen layout, power profile
  what Spotify (or another player) plays
  lock, suspend, log out, restart, shut down; the last three ask once more

Every value is read when it opens: these are the machine's own tools
(nmcli, bluetoothctl, pactl, xbacklight, xset, system76-power, playerctl),
nothing is kept in between. How it opens and closes is panel/side.py's.
"""
import ctypes, datetime, glob, os, re, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import side
from side import Gdk, GLib, Gtk, Pango, label

DOTS = side.DOTS
WIDTH = 400
PID = side.claim("control-panel")

CSS = b"""
.cc { padding: 14px 14px 12px 14px; }
.cc-time { color: #F2F4F8; font-size: 22pt; font-weight: 300; font-feature-settings: "tnum"; }
.cc-date { color: #8B93A1; font-size: 9pt; }
.batt { color: #A3D977; font-weight: bold; }
.batt.low { color: #EF6B73; }
.batt-sub { color: #8B93A1; font-size: 8pt; }

.tile { background: #1C1F26; border: 1px solid #2E333D; border-radius: 12px; padding: 8px 10px;
        box-shadow: none; text-shadow: none; }
.tile:hover { background: #232833; }
.tile.on { background-image: linear-gradient(150deg, #2a4670, #22324a); border-color: #3d5f92; }
.tile.on:hover { background-image: linear-gradient(150deg, #305080, #283a56); }
.tile-name { color: #E6E9EF; font-weight: bold; font-size: 9pt; }
.tile-sub { color: #8B93A1; font-size: 8pt; }
.tile.on .tile-sub { color: #B9D3F5; }
.tile image { color: #B8BFCC; }
.tile.on image { color: #E6F0FF; }

.box { background: #1A1D24; border: 1px solid #262B35; border-radius: 12px; padding: 8px 12px; }
.row-name { color: #8B93A1; font-size: 8pt; font-weight: bold; letter-spacing: 1px; }
scale trough { min-height: 6px; background: #2E333D; border-radius: 3px; border: none; }
scale highlight { background: #6CB6FF; border-radius: 3px; }
scale slider { min-width: 16px; min-height: 16px; background: #E6E9EF; border-radius: 8px; border: none;
               box-shadow: none; margin: -6px 0; }
.pct { color: #B8BFCC; font-size: 9pt; font-feature-settings: "tnum"; min-width: 34px; }
.ic { background: none; border: none; box-shadow: none; padding: 2px; color: #B8BFCC; }
.ic:hover { color: #E6E9EF; }
.ic.muted { color: #EF6B73; }

.seg { background: #1C1F26; border: 1px solid #2E333D; border-radius: 8px; padding: 3px 8px;
       color: #B8BFCC; font-size: 9pt; box-shadow: none; text-shadow: none; }
.seg:hover { background: #262A33; }
.seg.on { background: #6CB6FF; color: #0E1420; border-color: #6CB6FF; font-weight: bold; }
.seg:disabled { color: #4a5160; }

.net { background: none; border: none; box-shadow: none; padding: 4px 6px; border-radius: 8px; }
.net:hover { background: #262A33; }
.net-name { color: #E6E9EF; font-size: 9pt; }
.net-sub { color: #8B93A1; font-size: 8pt; }

.np-title { color: #E6E9EF; font-weight: bold; }
.np-artist { color: #8B93A1; font-size: 9pt; }

.pw { background: #1C1F26; border: 1px solid #2E333D; border-radius: 10px; padding: 8px 0 6px 0;
      box-shadow: none; text-shadow: none; }
.pw:hover { background: #262A33; }
.pw-name { color: #8B93A1; font-size: 7pt; }
.pw.ask { background: #4a1f25; border-color: #EF6B73; }
.pw.ask .pw-name { color: #F4E6E8; }
"""


def sh(*cmd, timeout=3):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:
        return ""


def bg(*cmd):
    subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     stdin=subprocess.DEVNULL, start_new_session=True)


# ------------------------------------------------------------------ state

def wifi():
    on = sh("nmcli", "-t", "-f", "WIFI", "g") == "enabled"
    ssid = next((l.split(":", 2)[1] for l in sh("nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL", "dev", "wifi").splitlines()
                 if l.startswith("yes:")), "")
    return on, ssid


def wifi_list():
    saved = {l.rsplit(":", 1)[0].replace("\\:", ":")
             for l in sh("nmcli", "-t", "-f", "NAME,TYPE", "connection", "show").splitlines()
             if l.endswith(":802-11-wireless")}
    nets, seen = [], set()
    for l in sh("nmcli", "-t", "-f", "ACTIVE,SSID,SIGNAL,SECURITY", "dev", "wifi", "list", timeout=6).splitlines():
        parts = re.split(r"(?<!\\):", l)
        if len(parts) < 4 or not parts[1] or parts[1] in seen:
            continue
        seen.add(parts[1])
        ssid = parts[1].replace("\\:", ":")
        nets.append((parts[0] == "yes", ssid, int(parts[2] or 0), parts[3], ssid in saved))
    return nets[:8]


def bluetooth():
    on = "Powered: yes" in sh("bluetoothctl", "show")
    names = []
    if on:
        for l in sh("bluetoothctl", "paired-devices").splitlines() or sh("bluetoothctl", "devices").splitlines():
            m = re.match(r"Device (\S+) (.+)", l)
            if m and "Connected: yes" in sh("bluetoothctl", "info", m.group(1)):
                names.append(m.group(2))
    return on, names


def vpn():
    up = []
    if "inet" in sh("ip", "-4", "-o", "addr", "show", "tailscale0"):
        up.append("Tailscale")
    up += [l.split(":")[0] for l in sh("nmcli", "-t", "-f", "NAME,TYPE", "connection", "show", "--active").splitlines()
           if l.endswith(":vpn")]
    up += sh("ip", "-o", "link", "show", "type", "wireguard").split(": ")[1:2]
    return up


def caffeine():
    return "DPMS is Disabled" in sh("xset", "q")


def sinks():
    out, cur = [], sh("pactl", "get-default-sink")
    name = desc = None
    for l in sh("pactl", "list", "sinks").splitlines():
        l = l.strip()
        if l.startswith("Name:"):
            name = l[5:].strip()
        elif l.startswith("Description:") and name:
            desc = l[12:].strip()
            out.append((name, desc, name == cur))
    return out


def volume(kind):
    dev = "@DEFAULT_SINK@" if kind == "sink" else "@DEFAULT_SOURCE@"
    v = re.search(r"(\d+)%", sh("pactl", f"get-{kind}-volume", dev))
    muted = "yes" in sh("pactl", f"get-{kind}-mute", dev)
    return int(v.group(1)) if v else 0, muted


def battery():
    out = sh("upower", "-i", "/org/freedesktop/UPower/devices/battery_BAT0")
    pct = re.search(r"percentage:\s+(\d+)", out)
    state = re.search(r"state:\s+(\S+)", out)
    left = re.search(r"time to (empty|full):\s+(.+)", out)
    if not pct:
        return None
    return int(pct.group(1)), state.group(1) if state else "", left.groups() if left else None


# The keyboard group (us or ir) through Xkb itself: setxkbmap only says
# which layouts there are, not which one is in use.
class XkbState(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte), ("locked_group", ctypes.c_ubyte), ("base_group", ctypes.c_ushort),
                ("latched_group", ctypes.c_ushort), ("mods", ctypes.c_ubyte), ("base_mods", ctypes.c_ubyte),
                ("latched_mods", ctypes.c_ubyte), ("locked_mods", ctypes.c_ubyte), ("compat_state", ctypes.c_ubyte),
                ("grab_mods", ctypes.c_ubyte), ("compat_grab_mods", ctypes.c_ubyte), ("lookup_mods", ctypes.c_ubyte),
                ("compat_lookup_mods", ctypes.c_ubyte), ("ptr_buttons", ctypes.c_ushort)]


X11 = ctypes.cdll.LoadLibrary("libX11.so.6")
X11.XOpenDisplay.restype = ctypes.c_void_p
XDPY = X11.XOpenDisplay(None)
XKB_CORE = 0x100


def kb_group():
    st = XkbState()
    X11.XkbGetState(ctypes.c_void_p(XDPY), XKB_CORE, ctypes.byref(st))
    return st.group


def kb_set(g):
    X11.XkbLockGroup(ctypes.c_void_p(XDPY), XKB_CORE, g)
    X11.XFlush(ctypes.c_void_p(XDPY))


def layouts():
    m = re.search(r"layout:\s+(\S+)", sh("setxkbmap", "-query"))
    return m.group(1).split(",") if m else ["us"]


def screens():
    con = re.findall(r"^(\S+) connected", sh("xrandr", "--query"), re.M)
    return [c for c in con if not re.match(r"(eDP|LVDS)", c)]


def profile():
    m = re.search(r"Power Profile:\s+(\w+)", sh("system76-power", "profile"))
    return m.group(1).lower() if m else ""


def player():
    names = sh("playerctl", "-l").splitlines()
    best = None
    for n in names:
        st = sh("playerctl", "-p", n, "status")
        if st == "Playing":
            return n, st
        if n.startswith("spotify") or best is None:
            best = (n, st)
    return best


# The screen's backlight: xbacklight finds nothing to set on this driver
# (system76, modesetting), and /sys wants root. logind sets it for the
# session on the seat, which is this one; its path is the session id
# escaped the D-Bus way (a digit d is _3d).
BACKLIGHT = next(iter(sorted(glob.glob("/sys/class/backlight/*"))), None)


def brightness():
    if not BACKLIGHT:
        return None
    try:
        return round(100 * int(open(BACKLIGHT + "/brightness").read()) / int(open(BACKLIGHT + "/max_brightness").read()))
    except (OSError, ValueError, ZeroDivisionError):
        return None


def set_brightness(pct):
    mx = int(open(BACKLIGHT + "/max_brightness").read())
    sid = sh("loginctl", "show-user", os.environ.get("USER", ""), "-p", "Display", "--value")
    path = "/org/freedesktop/login1/session/" + "".join(c if c.isalpha() else f"_{ord(c):x}" for c in sid)
    bg("gdbus", "call", "--system", "--dest", "org.freedesktop.login1", "--object-path", path,
       "--method", "org.freedesktop.login1.Session.SetBrightness", "backlight", os.path.basename(BACKLIGHT),
       str(max(1, round(mx * pct / 100))))


# Everything the panel shows is read at once on threads: one after another
# the tools took half a second and the panel 0.9 s to open. A later read
# (after a click) asks again.
PRE = {}


def first(fn, *a):
    f = PRE.pop((fn, a), None)
    return f.result() if f else fn(*a)


# ------------------------------------------------------------------ the panel

def boxed(child, cls="box"):
    child.get_style_context().add_class(cls)
    return child


def icon(name, size=16):
    i = Gtk.Image.new_from_icon_name(name, Gtk.IconSize.MENU)
    i.set_pixel_size(size)
    return i


class Control(side.SidePanel):
    def __init__(self):
        super().__init__("right", WIDTH, corner="tr", full=False)
        self.col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.col.get_style_context().add_class("cc")
        self.add(self.col)
        self.col.pack_start(self.header(), False, False, 0)
        self.col.pack_start(self.tiles(), False, False, 0)
        self.netbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.col.pack_start(self.netbox, False, False, 0)
        self.col.pack_start(self.sound(), False, False, 0)
        self.col.pack_start(self.settings(), False, False, 0)
        np = self.nowplaying()
        if np:
            self.col.pack_start(np, False, False, 0)
        self.col.pack_start(self.power(), False, False, 0)
        GLib.timeout_add_seconds(5, self.tick)

    # -- clock and battery

    def header(self):
        row = Gtk.Box(spacing=12)
        self.t = label("", "cc-time", wrap=False)
        row.pack_start(self.t, False, False, 0)
        self.d = label("", "cc-date", wrap=False)
        self.d.set_valign(Gtk.Align.CENTER)
        row.pack_start(self.d, False, False, 0)
        b = first(battery)
        if b:
            pct, state, left = b
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            col.set_valign(Gtk.Align.CENTER)
            charging = state in ("charging", "fully-charged")
            l = label(("⚡ " if charging else "") + f"{pct}%", "batt" + (" low" if pct <= 20 and not charging else ""),
                      wrap=False)
            l.set_xalign(1)
            col.pack_start(l, False, False, 0)
            if left:
                s = label(f"{left[1]} {'to full' if left[0] == 'full' else 'left'}", "batt-sub", wrap=False)
                s.set_xalign(1)
                col.pack_start(s, False, False, 0)
            row.pack_end(col, False, False, 0)
        self.tick()
        return row

    def tick(self):
        now = datetime.datetime.now()
        self.t.set_text(now.strftime("%H:%M"))
        self.d.set_text(now.strftime("%A\n%-d %B"))
        return True

    # -- tiles

    def tile(self, ic, name, sub, on, click, right=None):
        b = Gtk.Button()
        b.get_style_context().add_class("tile")
        if on:
            b.get_style_context().add_class("on")
        box = Gtk.Box(spacing=8)
        box.pack_start(icon(ic, 18), False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        col.pack_start(label(name, "tile-name", wrap=False), False, False, 0)
        col.pack_start(label(sub, "tile-sub", wrap=False), False, False, 0)
        box.pack_start(col, True, True, 0)
        b.add(box)
        b.connect("clicked", lambda *_: click())
        if right:
            b.connect("button-press-event", lambda _b, e: e.button == 3 and (right(), True)[1])
        return b

    def tiles(self):
        self.grid = Gtk.Grid(column_spacing=8, row_spacing=8, column_homogeneous=True)
        self.fill_tiles()
        return self.grid

    def fill_tiles(self):
        for c in self.grid.get_children():
            c.destroy()
        won, ssid = first(wifi)
        bon, devs = first(bluetooth)
        up = first(vpn)
        dnd = first(sh, "dunstctl", "is-paused") == "true"
        caf = first(caffeine)
        _, micmuted = first(volume, "source")
        tiles = [
            self.tile("network-wireless-signal-excellent-symbolic" if won else "network-wireless-offline-symbolic",
                      "Wi-Fi", ssid or ("On" if won else "Off"), won,
                      lambda: self.run_then("nmcli", "radio", "wifi", "off" if won else "on"), self.show_wifi),
            self.tile("bluetooth-active-symbolic" if bon else "bluetooth-disabled-symbolic", "Bluetooth",
                      ", ".join(devs) or ("On" if bon else "Off"), bon,
                      lambda: self.run_then("bluetoothctl", "power", "off" if bon else "on"),
                      lambda: self.leave("blueman-manager")),
            self.tile("network-vpn-symbolic", "VPN", " · ".join(up) or "Off", bool(up),
                      lambda: self.leave(os.path.join(DOTS, "polybar/scripts/vpn.sh"), "--menu"),
                      lambda: self.leave(os.path.join(DOTS, "polybar/scripts/vpn.sh"), "--menu")),
            self.tile("notifications-disabled-symbolic", "Do not disturb", "Held back" if dnd else "Off", dnd,
                      lambda: self.run_then("dunstctl", "set-paused", "toggle")),
            # caffeine: no blanking or sleep while it is on (xss-lock locks
            # on the screen saver, so this keeps the lock off too)
            self.tile("night-light-symbolic", "Caffeine", "Screen stays on" if caf else "Off", caf,
                      lambda: self.run_then("xset", "+dpms") if caf else self.run_then("xset", "-dpms")),
            self.tile("microphone-sensitivity-muted-symbolic" if micmuted else "audio-input-microphone-symbolic",
                      "Microphone", "Muted" if micmuted else "Live", not micmuted,
                      lambda: self.run_then("pactl", "set-source-mute", "@DEFAULT_SOURCE@", "toggle")),
        ]
        for i, t in enumerate(tiles):
            self.grid.attach(t, i % 2, i // 2, 1, 1)
        self.grid.show_all()

    def run_then(self, *cmd):
        sh(*cmd, timeout=8)
        self.fill_tiles()
        self.refresh_sound()

    def leave(self, *cmd):
        # A window of its own (blueman, rofi, the lock): the grab would be in
        # its way, so it goes before the program starts, not after.
        Gdk.Display.get_default().get_default_seat().ungrab()
        self.hide()
        Gdk.Display.get_default().flush()
        bg(*cmd)
        self.quit()

    def show_wifi(self):
        if self.netbox.get_children():
            for c in self.netbox.get_children():
                c.destroy()
            return
        box = boxed(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2))
        box.pack_start(label("WI-FI NETWORKS", "row-name", wrap=False), False, False, 4)
        for active, ssid, sig, sec, saved in wifi_list():
            b = Gtk.Button()
            b.get_style_context().add_class("net")
            r = Gtk.Box(spacing=8)
            r.pack_start(icon("network-wireless-signal-excellent-symbolic" if sig > 66 else
                              "network-wireless-signal-good-symbolic" if sig > 33 else
                              "network-wireless-signal-weak-symbolic", 14), False, False, 0)
            r.pack_start(label(ssid, "net-name", wrap=False), True, True, 0)
            r.pack_end(label("connected" if active else "saved" if saved else (sec or "open"), "net-sub", wrap=False),
                       False, False, 0)
            b.add(r)
            if not active:
                # a saved one connects here; a new one needs a password, so
                # NetworkManager's own editor
                b.connect("clicked", lambda *_, s=ssid, k=saved: self.run_then("nmcli", "connection", "up", "id", s)
                          if k else self.leave("nm-connection-editor"))
            box.pack_start(b, False, False, 0)
        self.netbox.pack_start(box, False, False, 0)
        self.netbox.show_all()

    # -- sound and brightness

    def slider(self, ic, value, on_change, muted=None, on_icon=None):
        row = Gtk.Box(spacing=8)
        btn = Gtk.Button()
        btn.get_style_context().add_class("ic")
        if muted:
            btn.get_style_context().add_class("muted")
        btn.add(icon(ic, 16))
        if on_icon:
            btn.connect("clicked", lambda *_: on_icon())
        row.pack_start(btn, False, False, 0)
        sc = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
        sc.set_draw_value(False)
        sc.set_value(value)
        pct = label(f"{value}%", "pct", wrap=False)
        pct.set_xalign(1)

        def changed(s):
            v = int(s.get_value())
            pct.set_text(f"{v}%")
            on_change(v)
        sc.connect("value-changed", changed)
        row.pack_start(sc, True, True, 0)
        row.pack_start(pct, False, False, 0)
        return row

    def sound(self):
        self.soundbox = boxed(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4))
        self.refresh_sound()
        return self.soundbox

    def refresh_sound(self):
        for c in self.soundbox.get_children():
            c.destroy()
        vol, vm = first(volume, "sink")
        mic, mm = first(volume, "source")
        self.soundbox.pack_start(self.slider("audio-volume-muted-symbolic" if vm else "audio-volume-high-symbolic", vol,
                                             lambda v: bg("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{v}%"), vm,
                                             lambda: self.run_then("pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle")),
                                 False, False, 0)
        out = Gtk.Box(spacing=6)
        out.set_margin_start(30)
        for name, desc, cur in first(sinks):
            short = re.sub(r"(?i)\b(analog stereo|digital stereo.*|controller)\b", "", desc).strip(" -")
            short = "Speakers" if "pci" in name else short
            b = Gtk.Button(label=short)
            b.get_style_context().add_class("seg")
            if cur:
                b.get_style_context().add_class("on")
            b.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            b.connect("clicked", lambda *_, n=name: self.set_sink(n))
            out.pack_start(b, True, True, 0)
        self.soundbox.pack_start(out, False, False, 0)
        self.soundbox.pack_start(self.slider("microphone-sensitivity-muted-symbolic" if mm else "audio-input-microphone-symbolic",
                                             mic, lambda v: bg("pactl", "set-source-volume", "@DEFAULT_SOURCE@", f"{v}%"), mm,
                                             lambda: self.run_then("pactl", "set-source-mute", "@DEFAULT_SOURCE@", "toggle")),
                                 False, False, 0)
        bl = first(brightness)
        if bl is not None:
            self.soundbox.pack_start(self.slider("display-brightness-symbolic", bl, set_brightness), False, False, 0)
        self.soundbox.show_all()

    def set_sink(self, name):
        # the default for what starts next, and what plays now moves with it
        sh("pactl", "set-default-sink", name)
        for l in sh("pactl", "list", "short", "sink-inputs").splitlines():
            sh("pactl", "move-sink-input", l.split()[0], name)
        self.refresh_sound()

    # -- keyboard, screens, power profile

    def segs(self, title, items, cur, pick, enabled=True):
        row = Gtk.Box(spacing=6)
        n = label(title, "row-name", wrap=False)
        n.set_size_request(78, -1)
        row.pack_start(n, False, False, 0)
        for key, text in items:
            b = Gtk.Button(label=text)
            b.get_style_context().add_class("seg")
            if key == cur:
                b.get_style_context().add_class("on")
            b.set_sensitive(enabled)
            b.connect("clicked", lambda *_, k=key: pick(k))
            row.pack_start(b, True, True, 0)
        return row

    def settings(self):
        self.setbox = boxed(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6))
        self.fill_settings()
        return self.setbox

    def fill_settings(self):
        for c in self.setbox.get_children():
            c.destroy()
        lays = first(layouts)
        self.setbox.pack_start(self.segs("KEYBOARD", [(i, l.upper()) for i, l in enumerate(lays)], kb_group(),
                                         lambda g: (kb_set(g), self.fill_settings())), False, False, 0)
        ext = first(screens)
        self.setbox.pack_start(self.segs("SCREEN", [("laptop", "Laptop"), ("external", "External"),
                                                    ("right", "Extend"), ("mirror", "Mirror")],
                                         None, lambda k: self.leave(os.path.join(DOTS, "bin/screen-layout"), k),
                                         enabled=bool(ext)), False, False, 0)
        prof = first(profile)
        if prof:
            self.setbox.pack_start(self.segs("POWER", [("battery", "Battery"), ("balanced", "Balanced"),
                                                       ("performance", "Perform.")], prof,
                                             lambda k: (sh("system76-power", "profile", k, timeout=8),
                                                        self.fill_settings())), False, False, 0)
        self.setbox.show_all()

    # -- now playing

    def nowplaying(self):
        p = first(player)
        if not p:
            return None
        name, st = p
        meta = sh("playerctl", "-p", name, "metadata", "--format", "{{title}}\t{{artist}}").split("\t")
        if not meta or not meta[0]:
            return None
        box = boxed(Gtk.Box(spacing=10))
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        col.set_valign(Gtk.Align.CENTER)
        col.pack_start(label(meta[0], "np-title", wrap=False), False, False, 0)
        if len(meta) > 1 and meta[1]:
            col.pack_start(label(meta[1], "np-artist", wrap=False), False, False, 0)
        box.pack_start(col, True, True, 0)
        play = [None]

        def btn(ic, cmd):
            b = Gtk.Button()
            b.get_style_context().add_class("ic")
            img = icon(ic, 18)
            b.add(img)

            def go(*_):
                sh("playerctl", "-p", name, cmd)
                if cmd == "play-pause":
                    playing = sh("playerctl", "-p", name, "status") == "Playing"
                    img.set_from_icon_name("media-playback-pause-symbolic" if playing else
                                           "media-playback-start-symbolic", Gtk.IconSize.MENU)
            b.connect("clicked", go)
            box.pack_start(b, False, False, 0)
        btn("media-skip-backward-symbolic", "previous")
        btn("media-playback-pause-symbolic" if st == "Playing" else "media-playback-start-symbolic", "play-pause")
        btn("media-skip-forward-symbolic", "next")
        return box

    # -- power

    def power(self):
        row = Gtk.Box(spacing=6, homogeneous=True)
        items = [("system-lock-screen-symbolic", "Lock", [os.path.expanduser("~/bin/lock")], False),
                 ("media-playback-pause-symbolic", "Suspend", ["systemctl", "suspend"], False),
                 ("system-log-out-symbolic", "Log out", ["i3-msg", "exit"], True),
                 ("system-reboot-symbolic", "Restart", ["systemctl", "reboot"], True),
                 ("system-shutdown-symbolic", "Shut down", ["systemctl", "poweroff"], True)]
        for ic, name, cmd, ask in items:
            b = Gtk.Button()
            b.get_style_context().add_class("pw")
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            col.pack_start(icon(ic, 18), False, False, 0)
            n = label(name, "pw-name", wrap=False)
            n.set_xalign(0.5)
            col.pack_start(n, False, False, 0)
            b.add(col)

            def go(btn, cmd=cmd, ask=ask, n=n, name=name):
                # the ones that end the session ask once more: the button
                # turns red, a second click does it
                ctx = btn.get_style_context()
                if ask and not ctx.has_class("ask"):
                    ctx.add_class("ask")
                    n.set_text("Sure?")
                    GLib.timeout_add_seconds(3, lambda: (ctx.remove_class("ask"), n.set_text(name), False)[2])
                    return
                self.leave(*cmd)
            b.connect("clicked", go)
            row.pack_start(b, True, True, 0)
        return row


with ThreadPoolExecutor(8) as pool:
    for key in [(wifi, ()), (bluetooth, ()), (vpn, ()), (sh, ("dunstctl", "is-paused")), (caffeine, ()),
                (volume, ("source",)), (volume, ("sink",)), (sinks, ()), (battery, ()), (layouts, ()),
                (screens, ()), (profile, ()), (player, ()), (brightness, ())]:
        PRE[key] = pool.submit(key[0], *key[1])
    side.run(Control, CSS, PID)
