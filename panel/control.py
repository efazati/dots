#!/usr/bin/env python3
"""The control centre: the sliders icon at the right end of the top bar
(polybar's module/control), his pick of 24 Dec 2026. It was on the
top-right hot corner first; he wanted it on the icon, where power was.

  clock and battery
  tiles: Wi-Fi, Bluetooth, VPN, do not disturb, caffeine, microphone; a
    click opens the app for it, the switch turns it on or off, a right
    click on Wi-Fi lists the networks here
  volume with the output device, the microphone, the screen's brightness
  keyboard layout, screen layout, power profile
  what Spotify (or another player) plays
  lock, suspend, log out, restart, shut down; the last three ask once more

Every value is read when it opens: these are the machine's own tools
(nmcli, bluetoothctl, pactl, xbacklight, xset, system76-power, playerctl),
nothing is kept in between. How it opens and closes is panel/side.py's.
"""
import ctypes, datetime, glob, os, re, signal, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import side
from side import Gdk, GLib, Gtk, Pango, label

DOTS = side.DOTS
WIDTH = 400
PID = os.path.expanduser("~/.cache/control-panel.pid")
# A click during the second it takes to start would otherwise end it: USR1's
# default is to terminate, and the bar's script signals whatever pid the
# file names. So the signal is caught from the first line, kept, and acted
# on once the panel is built; the pid file is written only then.
EARLY = []
signal.signal(signal.SIGUSR1, lambda *_: EARLY.append(1))

# One panel, by lock: a click before the pid file exists starts a second
# copy (panel/control finds no pid), which hands its click to the one
# starting and leaves.
import fcntl, time as _time
_lock = open(os.path.expanduser("~/.cache/control-panel.lock"), "w")
try:
    fcntl.flock(_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    if "--show" in sys.argv:
        for _ in range(50):  # the other writes its pid once it is built
            try:
                os.kill(int(open(PID).read()), signal.SIGUSR1)
                break
            except (FileNotFoundError, ValueError, ProcessLookupError):
                _time.sleep(0.1)
    sys.exit(0)

CSS = b"""
.cc { padding: 14px 14px 12px 14px; }
.cc-time { color: #F2F4F8; font-size: 22pt; font-weight: 300; font-feature-settings: "tnum"; }
.cc-date { color: #8B93A1; font-size: 9pt; }
.batt { color: #A3D977; font-weight: bold; }
.batt.low { color: #EF6B73; }
.batt-sub { color: #8B93A1; font-size: 8pt; }

.tile { background: #1C1F26; border: 1px solid #2E333D; border-radius: 14px; }
.tile.on { background-image: linear-gradient(150deg, #243a5c, #1e2a3f); border-color: #35527d; }
.tile-body { background: none; border: none; box-shadow: none; text-shadow: none; padding: 9px 4px 9px 10px;
             border-radius: 14px; }
.tile-body:hover { background: rgba(255,255,255,0.04); }
.tile-ic { background: #2A2F3A; border-radius: 15px; min-width: 30px; min-height: 30px; }
.tile-ic .gl { color: #B8BFCC; }
.tile.on .tile-ic { background: #6CB6FF; }
.tile.on .tile-ic .gl { color: #0E1420; }
.tile-name { color: #E6E9EF; font-weight: bold; font-size: 9pt; }
.tile-sub { color: #8B93A1; font-size: 8pt; }
.tile.on .tile-sub { color: #A9C6EE; }
switch { background: #2E333D; border: none; border-radius: 11px; min-width: 34px; min-height: 18px; box-shadow: none; }
switch:checked { background: #6CB6FF; }
switch slider { background: #E6E9EF; border: none; border-radius: 9px; min-width: 16px; min-height: 16px;
                margin: 1px; box-shadow: none; }
switch image { color: transparent; }

.box { background: #1A1D24; border: 1px solid #262B35; border-radius: 14px; padding: 10px 12px; }
.row-name { color: #8B93A1; font-size: 8pt; font-weight: bold; letter-spacing: 1px; }
scale trough { min-height: 6px; background: #2E333D; border-radius: 3px; border: none; }
scale highlight { background-image: linear-gradient(90deg, #4f8fd6, #6CB6FF); border-radius: 3px; }
scale slider { min-width: 16px; min-height: 16px; background: #F2F4F8; border-radius: 8px; border: none;
               box-shadow: 0 1px 3px rgba(0,0,0,0.5); margin: -6px 0; }
.pct { color: #B8BFCC; font-size: 9pt; font-feature-settings: "tnum"; min-width: 34px; }
.ic { background: none; border: none; box-shadow: none; padding: 2px; color: #B8BFCC; }
.ic:hover { color: #E6E9EF; }
.ic.muted { color: #EF6B73; }

.pill { background: #111318; border: 1px solid #262B35; border-radius: 10px; padding: 3px; }
.pseg { background: none; border: none; border-radius: 7px; padding: 4px 6px; color: #8B93A1; font-size: 9pt;
        box-shadow: none; text-shadow: none; }
.pseg:hover { color: #E6E9EF; background: #1C1F26; }
.pseg.on { background-image: linear-gradient(160deg, #6CB6FF, #4f8fd6); color: #0E1420; font-weight: bold;
           box-shadow: 0 1px 4px rgba(0,0,0,0.4); }
.pseg.on .gl { color: #0E1420; }
.pseg:disabled { color: #3c424e; }

.net { background: none; border: none; box-shadow: none; padding: 4px 6px; border-radius: 8px; }
.net:hover { background: #262A33; }
.net-name { color: #E6E9EF; font-size: 9pt; }
.net-sub { color: #8B93A1; font-size: 8pt; }

.np-title { color: #E6E9EF; font-weight: bold; }
.np-artist { color: #8B93A1; font-size: 9pt; }
.np-where { color: #6CB6FF; font-size: 8pt; }
.np-where.away { color: #F5A65B; }
.np-body { background: none; border: none; box-shadow: none; padding: 0; text-shadow: none; }
.np-body:hover .np-title { color: #6CB6FF; }

.pw-row { margin-top: 2px; }
.pw { background: none; border: none; box-shadow: none; text-shadow: none; padding: 2px 0; }
.pw-disc { border-radius: 21px; min-width: 42px; min-height: 42px; background: #1C1F26; border: 1px solid #2E333D; }
.pw-name { color: #8B93A1; font-size: 7pt; }
.pw-lock .pw-disc .gl { color: #6CB6FF; }
.pw-sleep .pw-disc .gl { color: #C792EA; }
.pw-out .pw-disc .gl { color: #F5A65B; }
.pw-boot .pw-disc .gl { color: #F0C674; }
.pw-off .pw-disc .gl { color: #EF6B73; }
.pw-lock:hover .pw-disc { background: #1d2a3d; border-color: #6CB6FF; }
.pw-sleep:hover .pw-disc { background: #2a2236; border-color: #C792EA; }
.pw-out:hover .pw-disc { background: #33281c; border-color: #F5A65B; }
.pw-boot:hover .pw-disc { background: #322d1c; border-color: #F0C674; }
.pw-off:hover .pw-disc { background: #3a1f24; border-color: #EF6B73; }
.pw.ask .pw-disc { background: #EF6B73; border-color: #EF6B73; }
.pw.ask .pw-disc .gl { color: #1C1F26; }
.pw.ask .pw-name { color: #EF6B73; font-weight: bold; }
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


def output_of(player_name):
    """The output a player's sound goes to on this computer, by name, or None
    when it has no stream here."""
    app = player_name.split(".")[0].lower()
    sink = None
    cur = {}
    for l in sh("pactl", "list", "sink-inputs").splitlines() + ["Sink Input #end"]:
        l = l.strip()
        if l.startswith("Sink Input #"):
            if cur.get("sink") and app in (cur.get("app", "") + " " + cur.get("bin", "")).lower():
                sink = cur["sink"]
                break
            cur = {}
        elif l.startswith("Sink:"):
            cur["sink"] = l.split(":", 1)[1].strip()
        elif l.startswith("application.name ="):
            cur["app"] = l.split("=", 1)[1].strip().strip('"')
        elif l.startswith("application.process.binary ="):
            cur["bin"] = l.split("=", 1)[1].strip().strip('"')
    if not sink:
        return None
    desc = num = None
    for l in sh("pactl", "list", "sinks").splitlines():
        l = l.strip()
        if l.startswith("Sink #"):
            num = l[6:]
        elif l.startswith("Description:") and num == sink:
            desc = l[12:].strip()
            break
    if not desc:
        return "this computer"
    return "Speakers" if "Built-in" in desc else re.sub(r"(?i)\s*analog stereo$", "", desc)


# ------------------------------------------------------------------ the panel

def boxed(child, cls="box"):
    child.get_style_context().add_class(cls)
    return child


# Material Design icons from Symbols Nerd Font (dots-doctor installs it):
# the theme's symbolic icons came in mixed weights and sizes and he found
# them plain. Keyed by the theme names the code used, or "nf:<codepoint>".
GLYPHS = {
    "network-wireless-signal-excellent-symbolic": "f05a9", "network-wireless-signal-good-symbolic": "f05a9",
    "network-wireless-signal-weak-symbolic": "f05a9", "network-wireless-offline-symbolic": "f05aa",
    "bluetooth-active-symbolic": "f00af", "bluetooth-disabled-symbolic": "f00b2", "network-vpn-symbolic": "f099d",
    "notifications-disabled-symbolic": "f009b", "night-light-symbolic": "f0176",
    "microphone-sensitivity-muted-symbolic": "f036d", "audio-input-microphone-symbolic": "f036c",
    "audio-volume-high-symbolic": "f057e", "audio-volume-muted-symbolic": "f0581",
    "display-brightness-symbolic": "f00e0", "input-keyboard-symbolic": "f030c", "video-display-symbolic": "f0379",
    "power-profile-balanced-symbolic": "f05d1", "power-profile-power-saver-symbolic": "f032a",
    "power-profile-performance-symbolic": "f04c5", "system-lock-screen-symbolic": "f033e",
    "weather-clear-night-symbolic": "f04b2", "system-log-out-symbolic": "f0343", "system-reboot-symbolic": "f0709",
    "system-shutdown-symbolic": "f0425", "audio-speakers-symbolic": "f04c3", "audio-headphones-symbolic": "f02cb",
    "emblem-system-symbolic": "f0493", "media-skip-backward-symbolic": "f04ae", "media-playback-start-symbolic": "f040a",
    "media-playback-pause-symbolic": "f03e4", "media-skip-forward-symbolic": "f04ad",
}


def glyph_markup(name, size):
    cp = name[3:] if name.startswith("nf:") else GLYPHS.get(name, "f0766")
    return f"<span font_desc='Symbols Nerd Font {size}px'>{chr(int(cp, 16))}</span>"


def icon(name, size=16):
    l = Gtk.Label()
    l.set_markup(glyph_markup(name, size))
    l.get_style_context().add_class("gl")
    return l


class Control(side.SidePanel):
    def __init__(self):
        # Stays until a click outside or Escape (his ask): it is used, not
        # glanced at, and the pointer leaving it on the way to a slider's
        # end closed it.
        super().__init__("right", WIDTH, full=False, away=False)
        self.col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self.col.get_style_context().add_class("cc")
        # A popup takes its content's natural width, which the long names
        # (Arctis Nova 7 Gen 2) pushed past the screen's edge. A scrolled
        # window that passes up only the height holds it to WIDTH; the
        # labels ellipsize instead.
        hold = Gtk.ScrolledWindow()
        hold.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.NEVER)
        hold.set_propagate_natural_height(True)
        hold.add(self.col)
        self.add(hold)
        self.build()
        GLib.timeout_add_seconds(5, self.tick)

    def build(self):
        for c in self.col.get_children():
            c.destroy()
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
        self.col.show_all()

    # -- resident: it is built once and shown on the bar's click, so a click
    # shows it at once rather than after Python, GTK and fourteen tools
    # have started (0.4 to 0.9 s, which he found slow). What it shows is
    # what it read last; a fresh read lands a moment after it appears.

    def toggle(self):
        if self.get_visible():
            self.quit()
        else:
            self.place()
            self.show_all()
            self.watch()
            refresh(self)
        return True

    def quit(self, *_):
        Gdk.Display.get_default().get_default_seat().ungrab()
        self.hide()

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

    def tile(self, ic, name, sub, on, open_app, switch=None, right=None):
        """A click on the tile opens what it is about (his ask, 24 Dec
        2026: Wi-Fi the network editor, Bluetooth its manager); the switch
        on its right turns it on or off. A tile with nothing to open
        switches on a click too."""
        box = Gtk.Box(spacing=0)
        ctx = box.get_style_context()
        ctx.add_class("tile")
        if on:
            ctx.add_class("on")
        b = Gtk.Button()
        b.get_style_context().add_class("tile-body")
        inner = Gtk.Box(spacing=9)
        badge = Gtk.Box()
        badge.get_style_context().add_class("tile-ic")
        badge.pack_start(icon(ic, 16), True, True, 0)
        badge.set_valign(Gtk.Align.CENTER)
        inner.pack_start(badge, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        col.set_valign(Gtk.Align.CENTER)
        col.pack_start(label(name, "tile-name", wrap=False), False, False, 0)
        col.pack_start(label(sub, "tile-sub", wrap=False), False, False, 0)
        inner.pack_start(col, True, True, 0)
        b.add(inner)
        b.connect("clicked", lambda *_: open_app())
        if right:
            b.connect("button-press-event", lambda _b, e: e.button == 3 and (right(), True)[1])
        box.pack_start(b, True, True, 0)
        if switch:
            sw = Gtk.Switch()
            sw.set_active(on)
            sw.set_valign(Gtk.Align.CENTER)
            sw.set_margin_end(10)
            # later, not here: switching rebuilds the tiles, this one too
            sw.connect("state-set", lambda *_: (GLib.idle_add(lambda: (switch(), False)[1]), True)[1])
            box.pack_end(sw, False, False, 0)
        return box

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
        vpnmenu = lambda: self.leave(os.path.join(DOTS, "polybar/scripts/vpn.sh"), "--menu")
        dnd_flip = lambda: self.run_then("dunstctl", "set-paused", "toggle")
        caf_flip = lambda: self.run_then("xset", "+dpms") if caf else self.run_then("xset", "-dpms")
        mic_flip = lambda: self.run_then("pactl", "set-source-mute", "@DEFAULT_SOURCE@", "toggle")
        tiles = [
            self.tile("network-wireless-signal-excellent-symbolic" if won else "network-wireless-offline-symbolic",
                      "Wi-Fi", ssid or ("On" if won else "Off"), won,
                      lambda: self.leave("nm-connection-editor"),
                      lambda: self.run_then("nmcli", "radio", "wifi", "off" if won else "on"), self.show_wifi),
            self.tile("bluetooth-active-symbolic" if bon else "bluetooth-disabled-symbolic", "Bluetooth",
                      ", ".join(devs) or ("On" if bon else "Off"), bon,
                      lambda: self.leave("blueman-manager"),
                      lambda: self.run_then("bluetoothctl", "power", "off" if bon else "on")),
            self.tile("network-vpn-symbolic", "VPN", " · ".join(up) or "Off", bool(up), vpnmenu),
            # the notifications themselves are behind do not disturb
            self.tile("notifications-disabled-symbolic", "Silent", "Notifications held" if dnd else "Notifications on", dnd,
                      lambda: self.leave(os.path.join(DOTS, "dunst/notify-panel.py")), dnd_flip),
            # caffeine: no blanking or sleep while it is on (xss-lock locks
            # on the screen saver, so this keeps the lock off too)
            self.tile("night-light-symbolic", "Caffeine", "Screen stays on" if caf else "Off", caf, caf_flip, caf_flip),
            self.tile("microphone-sensitivity-muted-symbolic" if micmuted else "audio-input-microphone-symbolic",
                      "Microphone", "Muted" if micmuted else "Live", not micmuted,
                      lambda: self.pavucontrol("4"), mic_flip),
        ]
        for k, t in enumerate(tiles):
            self.grid.attach(t, k % 2, k // 2, 1, 1)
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

    def pavucontrol(self, tab):
        # i3 parks every pavucontrol window in the scratchpad (Super+p,
        # bin/scratch), so started plainly it opened out of sight and the
        # gear seemed to do nothing (his report, 24 Dec 2026). bin/scratch
        # starts it if need be and shows it.
        self.leave(os.path.join(DOTS, "bin/scratch"), "pulseaudio", "pavucontrol", "-t", tab)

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
        outs = []
        for name, desc, cur in first(sinks):
            short = re.sub(r"(?i)\b(analog stereo|digital stereo.*|controller)\b", "", desc).strip(" -")
            outs.append((name, "Speakers" if "pci" in name else short,
                         "audio-speakers-symbolic" if "pci" in name else "audio-headphones-symbolic", cur))
        out = Gtk.Box(spacing=6)
        out.set_margin_start(30)
        out.pack_start(self.pill([(n, t, ic) for n, t, ic, _ in outs], next((n for n, *_r, c in outs if c), None),
                                 self.set_sink), True, True, 0)
        gear = Gtk.Button()
        gear.get_style_context().add_class("ic")
        gear.add(icon("emblem-system-symbolic", 14))
        gear.set_tooltip_text("Sound settings")
        gear.connect("clicked", lambda *_: self.pavucontrol("3"))
        out.pack_end(gear, False, False, 0)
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

    def pill(self, items, cur, pick, enabled=True):
        """A segmented control: one rounded track, the chosen part lit."""
        track = Gtk.Box(spacing=2, homogeneous=True)
        track.get_style_context().add_class("pill")
        for item in items:
            key, text = item[0], item[1]
            ic = item[2] if len(item) > 2 else None
            b = Gtk.Button()
            b.get_style_context().add_class("pseg")
            if key == cur:
                b.get_style_context().add_class("on")
            inner = Gtk.Box(spacing=5)
            inner.set_halign(Gtk.Align.CENTER)
            if ic:
                inner.pack_start(icon(ic, 13), False, False, 0)
            t = Gtk.Label(label=text)
            t.set_ellipsize(Pango.EllipsizeMode.END)
            inner.pack_start(t, False, False, 0)
            b.add(inner)
            b.set_sensitive(enabled)
            b.connect("clicked", lambda *_, k=key: pick(k))
            track.pack_start(b, True, True, 0)
        return track

    def segs(self, title, ic, items, cur, pick, enabled=True):
        # the name above, so the pill has the whole width: beside it,
        # "Balanced" lost its end
        row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        head = Gtk.Box(spacing=6)
        head.pack_start(icon(ic, 13), False, False, 0)
        head.pack_start(label(title, "row-name", wrap=False), True, True, 0)
        row.pack_start(head, False, False, 0)
        row.pack_start(self.pill(items, cur, pick, enabled), True, True, 0)
        return row

    def settings(self):
        self.setbox = boxed(Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10))
        self.fill_settings()
        return self.setbox

    def fill_settings(self):
        for c in self.setbox.get_children():
            c.destroy()
        names = {"us": "English", "gb": "English", "ir": "فارسی", "de": "Deutsch", "fr": "Français"}
        lays = first(layouts)
        self.setbox.pack_start(self.segs("KEYBOARD", "input-keyboard-symbolic",
                                         [(i, names.get(l, l.upper())) for i, l in enumerate(lays)], kb_group(),
                                         lambda g: (kb_set(g), self.fill_settings())), False, False, 0)
        ext = first(screens)
        self.setbox.pack_start(self.segs("SCREEN", "video-display-symbolic",
                                         [("laptop", "Laptop", "nf:f0322"), ("external", "Monitor", "nf:f0379"),
                                          ("right", "Extend", "nf:f037a"), ("mirror", "Mirror", "nf:f018f")],
                                         None, lambda k: self.leave(os.path.join(DOTS, "bin/screen-layout"), k),
                                         enabled=bool(ext)), False, False, 0)
        prof = first(profile)
        if prof:
            self.setbox.pack_start(self.segs("POWER MODE", "power-profile-balanced-symbolic",
                                             [("battery", "Saver", "power-profile-power-saver-symbolic"),
                                              ("balanced", "Balanced", "power-profile-balanced-symbolic"),
                                              ("performance", "Fast", "power-profile-performance-symbolic")], prof,
                                             lambda k: (sh("system76-power", "profile", k, timeout=8),
                                                        self.fill_settings())), False, False, 0)
        self.setbox.show_all()

    # -- now playing

    def nowplaying(self):
        """The player, kept live while the panel is open: the title and the
        play button follow the player each second and straight after a
        button. Read only when the panel opened, the song after Next stayed
        the one before it (his report, 24 Dec 2026)."""
        p = first(player)
        if not p:
            return None
        self.np_name = p[0]
        box = boxed(Gtk.Box(spacing=10))
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        col.set_valign(Gtk.Align.CENTER)
        self.np_title = label("", "np-title", wrap=False)
        self.np_artist = label("", "np-artist", wrap=False)
        self.np_where = label("", "np-where", wrap=False)
        col.pack_start(self.np_title, False, False, 0)
        col.pack_start(self.np_artist, False, False, 0)
        col.pack_start(self.np_where, False, False, 0)
        # a click on the song brings up the player, where Spotify's own
        # device list is, for music playing somewhere else
        body = Gtk.Button()
        body.get_style_context().add_class("np-body")
        body.add(col)
        body.set_tooltip_text("Open the player")
        body.connect("clicked", lambda *_: self.open_player())
        box.pack_start(body, True, True, 0)

        def btn(ic, cmd):
            b = Gtk.Button()
            b.get_style_context().add_class("ic")
            g = icon(ic, 18)
            b.add(g)

            def go(*_):
                sh("playerctl", "-p", self.np_name, cmd)
                # the player takes a moment to say what it plays now
                GLib.timeout_add(250, self.np_tick, box, True)
                GLib.timeout_add(800, self.np_tick, box, True)
            b.connect("clicked", go)
            box.pack_start(b, False, False, 0)
            return g
        btn("media-skip-backward-symbolic", "previous")
        self.np_play = btn("media-playback-start-symbolic", "play-pause")
        btn("media-skip-forward-symbolic", "next")
        # once now, before the box is in the panel: the timer's check that
        # it still is would stop this first look, and a paused song showed
        # no title until it played
        self.np_tick(box, True)
        GLib.timeout_add_seconds(1, self.np_tick, box)
        return box

    def open_player(self):
        # Spotify waits in the scratchpad here, where focus alone leaves it
        # hidden: from there it is shown, anywhere else gone to.
        cls = self.np_name.split(".")[0]
        crit = f'[class="(?i)^{re.escape(cls)}"]'
        tree = sh("i3-msg", "-t", "get_tree")
        hidden = False
        try:
            def walk(n, ws=""):
                if n.get("type") == "workspace":
                    ws = n.get("name", "")
                c = (n.get("window_properties") or {}).get("class", "")
                if c and c.lower().startswith(cls.lower()):
                    return ws == "__i3_scratch"
                for k in n.get("nodes", []) + n.get("floating_nodes", []):
                    r = walk(k, ws)
                    if r is not None:
                        return r
            hidden = bool(walk(__import__("json").loads(tree)))
        except ValueError:
            pass
        self.leave("i3-msg", "-q", f"{crit} {'scratchpad show' if hidden else 'focus'}")

    def np_tick(self, box, once=False):
        # stops with the panel hidden or this box replaced by a rebuild
        if not once and (not self.get_visible() or box.get_parent() is None):
            return False
        # the one playing now, if another player has started since
        playing = next((n for n in sh("playerctl", "-l").splitlines()
                        if sh("playerctl", "-p", n, "status") == "Playing"), None)
        if playing:
            self.np_name = playing
        out = sh("playerctl", "-p", self.np_name, "metadata", "--format", "{{status}}\t{{title}}\t{{artist}}")
        st, title, artist = (out.split("\t") + ["", "", ""])[:3]
        self.np_title.set_text(title or "Nothing playing")
        self.np_artist.set_text(artist)
        where = output_of(self.np_name)
        ctx = self.np_where.get_style_context()
        if where:
            self.np_where.set_text(f"On {where}")
            ctx.remove_class("away")
        elif st == "Playing":
            # Spotify says Playing and nothing here makes a sound: it plays
            # on another device through Spotify Connect, the desktop app
            # only its remote (what he met on 24 Dec 2026: Play, no sound)
            self.np_where.set_text("On another device · Spotify Connect" if self.np_name.startswith("spotify")
                                   else "Not on this computer's speakers")
            ctx.add_class("away")
        else:
            self.np_where.set_text("")
        self.np_play.set_markup(glyph_markup("media-playback-pause-symbolic" if st == "Playing" else
                                             "media-playback-start-symbolic", 18))
        return not once

    # -- power

    def power(self):
        row = Gtk.Box(spacing=4, homogeneous=True)
        row.get_style_context().add_class("pw-row")
        items = [("lock", "system-lock-screen-symbolic", "Lock", [os.path.expanduser("~/bin/lock")], False),
                 ("sleep", "weather-clear-night-symbolic", "Suspend", ["systemctl", "suspend"], False),
                 ("out", "system-log-out-symbolic", "Log out", ["i3-msg", "exit"], True),
                 ("boot", "system-reboot-symbolic", "Restart", ["systemctl", "reboot"], True),
                 ("off", "system-shutdown-symbolic", "Shut down", ["systemctl", "poweroff"], True)]
        for kind, ic, name, cmd, ask in items:
            b = Gtk.Button()
            b.get_style_context().add_class("pw")
            b.get_style_context().add_class("pw-" + kind)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
            disc = Gtk.Box()
            disc.get_style_context().add_class("pw-disc")
            disc.set_halign(Gtk.Align.CENTER)
            disc.pack_start(icon(ic, 18), True, True, 0)
            col.pack_start(disc, False, False, 0)
            n = label(name, "pw-name", wrap=False)
            n.set_xalign(0.5)
            col.pack_start(n, False, False, 0)
            b.add(col)

            def go(btn, cmd=cmd, ask=ask, n=n, name=name):
                # the ones that end the session ask once more: the disc
                # turns red, a second click does it
                ctx = btn.get_style_context()
                if ask and not ctx.has_class("ask"):
                    ctx.add_class("ask")
                    n.set_text("Again?")
                    GLib.timeout_add_seconds(3, lambda: (ctx.remove_class("ask"), n.set_text(name), False)[2])
                    return
                self.leave(*cmd)
            b.connect("clicked", go)
            row.pack_start(b, True, True, 0)
        return row


READS = [(wifi, ()), (bluetooth, ()), (vpn, ()), (sh, ("dunstctl", "is-paused")), (caffeine, ()),
         (volume, ("source",)), (volume, ("sink",)), (sinks, ()), (battery, ()), (layouts, ()),
         (screens, ()), (profile, ()), (player, ()), (brightness, ())]
POOL = ThreadPoolExecutor(8)


def prefetch():
    for key in READS:
        PRE[key] = POOL.submit(key[0], *key[1])


def refresh(panel):
    """Read everything on threads, then rebuild on GTK's thread."""
    prefetch()
    futures = list(PRE.values())

    def wait():
        for f in futures:
            try:
                f.result()
            except Exception:
                pass
        GLib.idle_add(lambda: (panel.build(), False)[1])
    POOL.submit(wait)


# One resident panel per user: panel/control (the bar's click) signals it
# with USR1 to show or hide, and starts it with --show when it is not up.
provider = Gtk.CssProvider()
provider.load_from_data(side.BASE_CSS + CSS)
Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
prefetch()
panel = Control()
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, panel.toggle)
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda *_: (Gtk.main_quit(), False)[1])
with open(PID, "w") as f:
    f.write(str(os.getpid()))
if ("--show" in sys.argv) != (len(EARLY) % 2 == 1):
    panel.toggle()
Gtk.main()
POOL.shutdown(wait=False)
try:
    os.remove(PID)
except FileNotFoundError:
    pass
