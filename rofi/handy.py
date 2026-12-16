#!/usr/bin/env python3
"""handy: one rofi menu for the things reached for all day on this laptop.

    Super+Ctrl+space; Tab and Shift+Tab move between the tabs

Four tabs, each its own rofi mode: the script is linked as handy-actions,
handy-web, handy-ssh and handy-dev, and reads which tab it is from the name
it was started under (rofi passes the picked row as the only argument, so
there is no room for a mode argument). Actions come first: they are what
this menu is for; sites and ssh are kept but out of the way.

What goes in it came from how this machine is actually used (December 2026):
it is mostly a client. The browsers carry the day (Deputy, EasyEnv, mail,
calendar, GitHub), ssh goes to a handful of machines, and the code lives on
other hosts: of 32 repos in ~/projects only one had a commit in six months.
So the list is, in this order of weight:

  web      the sites in use, each opened in the browser it is used in
  ssh      machines from zsh history (how often each was reached) and
           ~/.ssh/config, named where the address alone says nothing
  system   lock, suspend, shut down, reboot (shutdown is typed ~140 times
           in history), screenshot, Do Not Disturb, speaker, VPN
  kube     kubectl contexts (kctx is used often); picking one switches
  project  only repos with a commit in the last 60 days, in VS Code
  config   the dotfiles: i3, polybar, dunst, rofi, zsh, ssh
  docker   running containers, a shell inside
plus the entries in ~/handy.json, kept as they were.

Order: each entry starts with a weight from that usage (site visits in the
last 30 days, ssh count in history), and every pick here adds to it,
fading over weeks (~/.cache/handy/usage.json). Typing filters as usual; the
kind is part of each row, so "ssh", "web" or "kube" narrows to that kind.

Rofi script protocol: called with no argument it prints the rows; called
again with the picked row, ROFI_INFO carries that row's id. Anything it
starts must let go of stdout, or rofi waits for it.
"""
import collections, glob, html, json, math, os, re, shutil, sqlite3, subprocess, sys, time

HOME = os.path.expanduser("~")
USER_FILE = os.path.join(HOME, "handy.json")
CACHE = os.path.join(HOME, ".cache", "handy")
USAGE = os.path.join(CACHE, "usage.json")
SITES = os.path.join(CACHE, "sites.json")
TERM = ["urxvt", "-e"]
SCRIPTS = os.path.join(HOME, ".config", "polybar", "scripts")
DIM, FAINT = "#8B93A1", "#5F6774"

# kind -> (label shown on the row, icon)
KINDS = {
    "web": ("web", "web-browser"),
    "ssh": ("ssh", "utilities-terminal"),
    "system": ("system", "emblem-system"),
    "kube": ("kube", "network-workgroup"),
    "project": ("project", "folder-documents"),
    "config": ("config", "preferences-system"),
    "docker": ("docker", "package-x-generic"),
    "key": ("i3 key", ""),
    "command": ("command", "utilities-terminal"),
    "url": ("web", "web-browser"),
    "clipboard": ("copy", "edit-copy"),
    "type": ("type", "input-keyboard"),
    "path": ("folder", "folder"),
}


def run(cmd, shell=False):
    subprocess.Popen(cmd, shell=shell, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def out(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=3).stdout
    except Exception:
        return ""


def notify(msg):
    run(["notify-send", "-a", "handy", "-t", "2500", msg])


# ---------------------------------------------------------------- icons
# Each row's icon is a FontAwesome glyph in the polybar palette, drawn once
# into ~/.cache/handy/icons by ImageMagick: themed app icons came in mixed
# styles and many names were missing from Yaru. Sites use their own favicon
# where Chromium has one (the same files dunst shows).
def _fa_font():
    # Asked of fontconfig, not a fixed path: Ubuntu keeps it at
    # opentype/font-awesome/FontAwesome.otf, Arch at TTF/fontawesome-webfont.ttf,
    # and with the Ubuntu path on arch every icon was drawn empty.
    r = subprocess.run(["fc-match", "-f", "%{file}", "FontAwesome"], capture_output=True, text=True)
    return r.stdout.strip() or "/usr/share/fonts/opentype/font-awesome/FontAwesome.otf"
FA_FONT = _fa_font()
ICONS = os.path.join(CACHE, "icons")
FAVICONS = os.path.join(HOME, ".local", "share", "dunst-icons")
BLUE, RED, GREEN, ORANGE, PURPLE, CYAN, GOLD, GREY = (
    "#6CB6FF", "#EF6B73", "#A3D977", "#F5A65B", "#C792EA", "#5FD7D7", "#F5C26B", "#8B93A1")
G = {  # name -> (FontAwesome 4.7 codepoint, colour)
    "keyboard": ("\uf11c", ORANGE), "lock": ("\uf023", BLUE), "power": ("\uf011", RED),
    "reboot": ("\uf01e", ORANGE), "moon": ("\uf186", PURPLE), "camera": ("\uf030", CYAN),
    "bell-off": ("\uf1f6", RED), "bell": ("\uf0f3", GOLD), "speaker": ("\uf028", BLUE),
    "shield": ("\uf132", GREEN), "refresh": ("\uf021", GREY), "bars": ("\uf0c9", GREY),
    "chart": ("\uf080", GREEN), "terminal": ("\uf120", GREY), "copy": ("\uf0c5", GOLD),
    "folder": ("\uf07b", GOLD), "globe": ("\uf0ac", BLUE), "server": ("\uf233", GREEN),
    "cubes": ("\uf1b3", BLUE), "code": ("\uf121", PURPLE), "cog": ("\uf013", GREY),
    "cube": ("\uf1b2", CYAN), "magic": ("\uf0d0", PURPLE),
    "desktop": ("\uf108", CYAN), "clipboard": ("\uf0ea", GOLD),
}


def glyph(name):
    path = os.path.join(ICONS, name + ".png")
    # an empty file is an icon drawn without the font: draw it again
    if (not os.path.exists(path) or os.path.getsize(path) < 400) and name in G:
        os.makedirs(ICONS, exist_ok=True)
        ch, colour = G[name]
        subprocess.run(["convert", "-background", "none", "-fill", colour, "-font", FA_FONT,
                        "-pointsize", "44", "-gravity", "center", "-extent", "56x56",
                        "label:" + ch, path], capture_output=True)
    return path


def entry(eid, kind, name, hint, action, weight=0.0):
    return {"id": eid, "kind": kind, "name": name, "hint": hint, "act": action, "w": weight, "icon": None}


# ---------------------------------------------------------------- web

CHROMIUM = "chromium"
FIREFOX = "firefox"
# name, url, browser. Browser is the one the site is used in today: Deputy
# and the business dashboards in Chromium, mail, calendar and the old work
# accounts in Firefox.
WEB = [
    ("Deputy", "https://deputy.efazati.org:7720/", CHROMIUM),
    ("Deputy on isc", "https://isc.efazati.org:7720/", CHROMIUM),
    ("EasyEnv dashboard", "https://dashboard.easyenv.io/", CHROMIUM),
    ("anydeploy dashboard", "https://dashboard.anydeploy.io/", CHROMIUM),
    ("Gmail", "https://mail.google.com/", FIREFOX),
    ("Calendar", "https://calendar.google.com/", FIREFOX),
    ("Google Chat", "https://chat.google.com/", CHROMIUM),
    ("GitHub", "https://github.com/", CHROMIUM),
    ("GitHub pull requests", "https://github.com/pulls", CHROMIUM),
    ("Jira (Donedeploy)", "https://donedeploy.atlassian.net/jira/your-work", CHROMIUM),
    ("Cloudflare", "https://dash.cloudflare.com/", CHROMIUM),
    ("Stripe", "https://dashboard.stripe.com/", CHROMIUM),
    ("Metabase", "https://metabase.donedeploy.com/", CHROMIUM),
    ("Booking.com extranet", "https://app.business.booking.com/", CHROMIUM),
    ("Apollo", "https://app.apollo.io/", CHROMIUM),
    ("LinkedIn", "https://www.linkedin.com/", CHROMIUM),
    ("UniFi", "https://unifi.ui.com/", CHROMIUM),
    ("Home Assistant", "http://192.168.55.39:8123/", FIREFOX),
    ("Claude", "https://claude.ai/", FIREFOX),
    ("ChatGPT", "https://chatgpt.com/", FIREFOX),
    ("1Password", "https://my.1password.com/", FIREFOX),
    ("Terraform Cloud", "https://app.terraform.io/", FIREFOX),
    ("Amazon.ie", "https://www.amazon.ie/", CHROMIUM),
    ("easyenv.io", "https://easyenv.io/", CHROMIUM),
    ("techhome.ie", "https://techhome.ie/", CHROMIUM),
    ("fairprice.ie", "https://fairprice.ie/", CHROMIUM),
    ("rowaclub.io", "https://rowaclub.io/", CHROMIUM),
]

BROWSER_DBS = [
    (os.path.join(HOME, "snap/chromium/common/chromium/Default/History"),
     "select url, visit_count, last_visit_time from urls",
     lambda t: t / 1e6 - 11644473600),
] + [
    (p, "select url, visit_count, last_visit_date from moz_places", lambda t: (t or 0) / 1e6)
    for p in glob.glob(os.path.join(HOME, "snap/firefox/common/.mozilla/firefox/*/places.sqlite"))
]


def site_visits():
    """Visits per host over the last 30 days, both browsers, cached for a day:
    reading the history databases takes longer than rofi should wait."""
    try:
        if time.time() - os.path.getmtime(SITES) < 86400:
            return json.load(open(SITES))
    except (OSError, ValueError):
        pass
    counts, now = collections.Counter(), time.time()
    os.makedirs(CACHE, exist_ok=True)  # before the copy, which goes in here
    tmp = os.path.join(CACHE, "history.db")
    for db, q, conv in BROWSER_DBS:
        try:
            shutil.copy(db, tmp)  # the browser keeps the original locked
            for url, n, t in sqlite3.connect(tmp).execute(q):
                if url and n and t and now - conv(t) < 30 * 86400:
                    counts[url.split("/")[2] if "://" in url else url] += n
        except Exception:
            continue
    if os.path.exists(tmp):
        os.remove(tmp)
    json.dump(counts, open(SITES, "w"))
    return counts


def web():
    visits = site_visits()
    for name, url, browser in WEB:
        host = url.split("/")[2]
        yield entry("web:" + url, "web", name, host.split(":")[0].removeprefix("www."),
                    lambda u=url, b=browser: run([b, u]), math.log1p(visits.get(host, 0)))


# ---------------------------------------------------------------- ssh

# addresses that say nothing by themselves
SSH_NAMES = {
    "deputy@192.168.55.211": "blade (Deputy)",
    "efazati@192.168.55.166": "isc",
    "efazati@192.168.55.123": "arch",
    "done@10.23.0.246": "EasyEnv Nexus",
    "10.23.0.246": "EasyEnv Nexus",
}


def ssh_history():
    """ssh targets from zsh history, each use weighted by age (halving every
    90 days): the history goes back years, and hosts of finished contracts
    were outranking the machines in use this month."""
    counts = collections.Counter()
    now = time.time()
    try:
        raw = open(os.path.join(HOME, ".zsh_history"), "rb").read().decode("utf-8", "replace")
    except OSError:
        return counts
    for line in raw.splitlines():
        m = re.match(r"^: (\d+):\d+;", line)
        age = now - int(m.group(1)) if m else 365 * 86400
        line = re.sub(r"^: \d+:\d+;", "", line).rstrip("\\").strip()
        if not line.startswith("ssh "):
            continue
        args = line.split()[1:]
        skip = False
        for a in args:
            if skip:
                skip = False
                continue
            if a in ("-i", "-p", "-l", "-o", "-L", "-R", "-D", "-J", "-F"):
                skip = True
                continue
            if a.startswith("-"):
                continue
            if re.match(r"^[\w.-]+@[\w.-]+$|^[\w-]+(\.[\w-]+)*$", a) and a not in ("localhost",):
                counts[a] += 0.5 ** (age / (90 * 86400))
            break
    return counts


def ssh_hosts():
    hist = ssh_history()
    seen = set()
    config_hosts = []
    try:
        for line in open(os.path.join(HOME, ".ssh", "config")):
            parts = line.split()
            if len(parts) >= 2 and parts[0].lower() == "host":
                config_hosts += [h for h in parts[1:] if not any(c in h for c in "*?!")]
    except OSError:
        pass
    for target, n in hist.most_common():
        if n < 0.5 or "127.0.0.1" in target:
            continue
        seen.add(target)
        yield entry("ssh:" + target, "ssh", SSH_NAMES.get(target, target),
                    target if target in SSH_NAMES else "", lambda t=target: run(TERM + ["ssh", t]),
                    math.log1p(n) * 2)
    for h in config_hosts:
        if h not in seen:
            yield entry("ssh:" + h, "ssh", h, "", lambda t=h: run(TERM + ["ssh", t]),
                        math.log1p(hist.get(h, 0)))


# ---------------------------------------------------------------- the rest

def system():
    icons = {"lock": "lock", "suspend": "moon", "shutdown": "power", "reboot": "reboot",
             "shot": "camera", "dnd": "bell-off", "history": "bell", "speaker": "speaker",
             "vpn": "shield", "screens": "desktop", "clipboard": "clipboard", "i3": "refresh", "polybar": "bars", "htop": "chart"}
    s = [
        ("lock", "Lock screen", "", lambda: run("setxkbmap -layout us,ir; i3lock -t -i ~/images/lock.png", shell=True), 3),
        ("suspend", "Suspend", "", lambda: run(["systemctl", "suspend"]), 2),
        ("shutdown", "Shut down", "", lambda: run(["systemctl", "poweroff"]), 3),
        ("reboot", "Reboot", "", lambda: run(["systemctl", "reboot"]), 1),
        ("shot", "Screenshot area", "flameshot", lambda: run(["flameshot", "gui", "-d", "400"]), 2),
        ("dnd", "Do Not Disturb on/off", "notifications", lambda: run(["dunstctl", "set-paused", "toggle"]), 1),
        ("history", "Last notification again", "", lambda: run(["dunstctl", "history-pop"]), 1),
        ("speaker", "Speaker…", "pick output", lambda: run([SCRIPTS + "/audio.sh", "--menu"]), 2),
        ("vpn", "VPN…", "WireGuard, NetworkManager", lambda: run([SCRIPTS + "/vpn.sh", "--menu"]), 1),
        ("screens", "Screens…", "laptop, external, extend, mirror", lambda: run([HOME + "/bin/screen-layout", "--menu"]), 2),
        ("clipboard", "Clipboard history", "Super+c", lambda: run(["rofi", "-modi", "clipboard:" + HOME + "/.local/bin/greenclip print", "-show", "clipboard", "-run-command", "{cmd}"]), 2),
        ("i3", "Reload i3", "", lambda: run(["i3-msg", "reload"]), 0.5),
        ("polybar", "Restart polybar", "", lambda: run(["polybar-msg", "cmd", "restart"]), 0.5),
        ("htop", "htop", "", lambda: run(TERM + ["htop"]), 1),
    ]
    for key, name, hint, act, w in s:
        e = entry("sys:" + key, "system", name, hint, act, w)
        e["icon"] = glyph(icons[key])
        yield e


def kube():
    cur = out(["kubectl", "config", "current-context"]).strip()
    for c in out(["kubectl", "config", "get-contexts", "-o", "name"]).split():
        def act(c=c):
            subprocess.run(["kubectl", "config", "use-context", c], capture_output=True)
            notify(f"kubectl → {c}")
        # gke_project_zone_cluster names are long; the cluster part is the name
        short = c.split("_")[-1] if c.startswith("gke_") else c
        yield entry("kube:" + c, "kube", short, "current" if c == cur else "", act, 0.5)


def projects():
    cutoff = time.time() - 60 * 86400
    for g in glob.glob(os.path.join(HOME, "projects", "*", ".git")):
        p = os.path.dirname(g)
        t = out(["git", "-C", p, "log", "-1", "--format=%ct"]).strip()
        if t.isdigit() and int(t) > cutoff:
            yield entry("project:" + p, "project", os.path.basename(p), "VS Code",
                        lambda p=p: run(["code", p]), 1)


def configs():
    for name, path in [
        ("i3 config", "~/.config/i3/config"), ("polybar config", "~/.config/polybar/config.ini"),
        ("dunst config", "~/.config/dunst/dunstrc"), ("rofi theme", "~/.config/rofi/theme.rasi"),
        ("handy entries", "~/handy.json"), ("zshrc", "~/.zshrc"), ("ssh config", "~/.ssh/config"),
        ("dotfiles", "~/projects/dots"),
    ]:
        yield entry("config:" + path, "config", name, path, lambda f=os.path.expanduser(path): run(["code", f]), 0.3)


def docker():
    for line in out(["docker", "ps", "--format", "{{.Names}}\t{{.Image}}"]).splitlines():
        name, _, image = line.partition("\t")
        yield entry("docker:" + name, "docker", name, image.split("/")[-1],
                    lambda n=name: run(TERM + ["docker", "exec", "-it", n, "sh", "-c", "bash || sh"]), 0)


# the old list's placeholders, entries now covered better above (configs,
# htop, gmail, google, weather), and wg0 up/down which vpn.sh replaced
SKIP = {"debug", "snip", "sample_ssh", "wg_up", "wg_down", "htop", "vim", "i3_config", "zsh_config",
        "fish_config", "google", "gmail"}


# always at the top of Actions, whatever the counts say (the fa/us layout switch)
PINNED = {"fa"}


def user_entries():
    try:
        data = json.load(open(USER_FILE))
    except (OSError, ValueError):
        return
    for it in data:
        t, n = it.get("type", ""), it.get("name", "")
        if n in SKIP or t not in KINDS:
            continue
        if t == "command":
            act = lambda c=it["txt"]: run(c, shell=True)
        elif t == "url":
            act = lambda u=it["host"]: run(["xdg-open", u])
        elif t == "clipboard":
            def act(x=it["txt"]):
                subprocess.run(["xclip", "-selection", "clipboard"], input=x, text=True)
                notify("copied")
        elif t == "type":
            act = lambda x=it["txt"]: run(["xdotool", "sleep", "0.6", "type", "--", x])
        elif t == "path":
            act = lambda p=os.path.expanduser(it["path"]): run(["urxvt", "-cd", p])
        elif t == "ssh":
            act = lambda h=f'{it["user"]}@{it["host"]}': run(TERM + ["ssh", h])
        hint = it.get("host") or it.get("path") or ""
        if hint.startswith("http"):
            hint = hint.split("/")[2]
        w = 1000 if n in PINNED else math.log1p(it.get("rank", 0)) / 2
        yield entry(f"user:{t}:{n}", t, n, hint, act, w)


# ---------------------------------------------------------------- keys
# The i3 bindings, read from the live config so the list never drifts from
# it: the ones used now and then are the ones forgotten. Each row shows the
# key; picking it runs the same command through i3-msg, so the list is a
# way to do the thing as well as to learn the key. Workspace switching,
# focus/move and the media keys are left out: nobody forgets those.
I3_CONFIG = os.path.join(HOME, ".config", "i3", "config")
KEY_NAMES = [  # (pattern in the command, name, glyph)
    (r"tgmedia.*scratchpad show", "Telegram media (scratchpad)", "folder"),
    (r"tgmedia.*move scratchpad", "Send window to Telegram media scratchpad", "folder"),
    (r"fpip.*scratchpad show", "Picture in picture (scratchpad)", "cube"),
    (r"scratchpad_urxvt", "Drop-down terminal", "terminal"),
    (r"thunar-scratch", "Files (scratchpad)", "folder"),
    (r"music.*scratchpad show", "Music (scratchpad)", "speaker"),
    (r"pulseaudio.*scratchpad show", "Mixer (scratchpad)", "speaker"),
    (r"rofi/handy", "handy", "magic"),
    (r"rofi -show drun", "App launcher", "magic"),
    (r"rofi -show window", "Window switcher", "bars"),
    (r"^kill$", "Close window", "power"),
    (r"firefox --new-tab", "New Google tab", "globe"),
    (r"exec --no-startup-id firefox$", "Firefox", "globe"),
    (r"google-chrome", "Chrome", "globe"),
    (r"Telegram", "Telegram", "bell"),
    (r"Cursor.*focus", "Focus Cursor", "code"),
    (r"exec --no-startup-id code$", "VS Code", "code"),
    (r"obsidian", "Obsidian", "copy"),
    (r"flameshot", "Screenshot area", "camera"),
    (r"slack", "Slack", "bell"),
    (r"spotify", "Spotify", "speaker"),
    (r"pavucontrol", "Volume mixer", "speaker"),
    (r"screen/external", "Screens: external monitors", "bars"),
    (r"screen/default", "Screens: laptop only", "bars"),
    (r"gromit-mpx --active", "Draw on screen: start", "magic"),
    (r"gromit-mpx --toggle", "Draw on screen: on/off", "magic"),
    (r"gromit-mpx --clear", "Draw on screen: clear", "magic"),
    (r"gromit-mpx --visibility", "Draw on screen: show/hide", "magic"),
    (r"gromit-mpx --undo", "Draw on screen: undo", "magic"),
    (r"gromit-mpx --redo", "Draw on screen: redo", "magic"),
    (r"i3lock", "Lock screen", "lock"),
    (r"^fullscreen", "Fullscreen", "cube"),
    (r"back_and_forth", "Previous workspace", "reboot"),
    (r"move workspace to output", "Move workspace to the other screen", "bars"),
    (r"layout tabbed", "Layout: tabbed", "bars"),
    (r"layout default", "Layout: split", "bars"),
    (r"floating toggle", "Floating on/off", "cube"),
    (r"sticky toggle", "Sticky on/off (on every workspace)", "cube"),
    (r"focus parent", "Focus parent container", "cubes"),
    (r"workspace next", "Next workspace", "reboot"),
    (r"workspace prev", "Previous workspace in order", "reboot"),
    (r"^restart$", "Restart i3", "refresh"),
    (r"^exit$", "Log out of i3", "power"),
    (r"Master 5%\+", "Volume up", "speaker"),
    (r"Master 5%-", "Volume down", "speaker"),
    (r"vlc-overlay toggle", "VLC: take clicks / let them through", "cube"),
    (r"vlc-overlay away", "VLC: let clicks through", "cube"),
    (r"vlc-overlay click", "VLC: click-through on/off", "cube"),
    (r"vlc-overlay mode", "VLC: overlay on/off", "cube"),
    (r"vlc-overlay fill", "VLC: fill the screen", "cube"),
    (r"vlc-overlay play", "VLC: play/pause", "speaker"),
    (r"vlc-overlay seek -", "VLC: back 10 s", "speaker"),
    (r"vlc-overlay seek", "VLC: forward 10 s", "speaker"),
    (r"vlc-overlay opacity -", "VLC: more see-through", "cube"),
    (r"vlc-overlay opacity", "VLC: less see-through", "cube"),
    (r"vlc-overlay hide", "VLC: hide/show", "cube"),
    (r"vlc-overlay key b", "VLC: next audio track", "speaker"),
    (r"vlc-overlay key v", "VLC: next subtitle", "speaker"),
    (r"dunstctl action", "Open where the last notification came from", "bell"),
    (r"dunstctl history-pop", "Last notification again", "bell"),
    (r"exec --no-startup-id urxvt$", "Terminal", "terminal"),
]
KEY_SKIP = re.compile(r"^workspace (number|\$w)|move container to workspace|^move workspace \$w|^focus (left|right|up|down)$|"
                      r"^move (left|right|up|down)$|^mode |^split |^resize ")


def keys():
    try:
        lines = open(I3_CONFIG).read().splitlines()
    except OSError:
        return
    seen = set()
    for line in lines:
        m = re.match(r"^\s*bindsym\s+(?:--\S+\s+)*(\S+)\s+(.*)$", line)
        if not m:
            continue
        key, cmd = m.group(1), re.sub(r"\s+#.*$", "", m.group(2)).strip()
        if key.startswith("XF86") or KEY_SKIP.search(cmd):
            continue
        shown = (key.replace("$mod", "Super").replace("$mark", "Ctrl").replace("$alt", "Alt")
                 .replace("+", " + ").replace("grave", "`").replace("Prior", "PgUp").replace("Next", "PgDn")
                 .replace("BackSpace", "Backspace").replace("Return", "Enter")
                 .replace("equal", "=").replace("minus", "-").replace("comma", ",").replace("period", "."))
        name, g = None, "terminal"
        for pat, n, gl in KEY_NAMES:
            if re.search(pat, cmd):
                name, g = n, gl
                break
        if name is None:
            name = re.sub(r"^exec (--no-startup-id )?", "", cmd).strip('"')[:50]
        if (name, shown) in seen:
            continue
        seen.add((name, shown))
        e = entry("key:" + key, "key", name, shown, lambda c=cmd: run(["i3-msg", c]), 1)
        e["icon"] = glyph(g)
        yield e


def user_kinds(kinds):
    def src():
        for e in user_entries():
            if e["kind"] in kinds:
                yield e
    return src


TABS = {
    "actions": ("Actions", [system, user_kinds({"command", "clipboard", "type", "path"})]),
    "keys": ("Keys", [keys]),
    "web": ("Web", [web, user_kinds({"url"})]),
    "ssh": ("SSH", [ssh_hosts, user_kinds({"ssh"})]),
    "dev": ("Dev", [kube, projects, configs, docker]),
}
TAB = os.path.basename(sys.argv[0]).removeprefix("handy-").removesuffix(".py")
if TAB not in TABS:
    TAB = "actions"


def entries():
    for src in TABS[TAB][1]:
        try:
            yield from src()
        except Exception:
            continue


# ---------------------------------------------------------------- order

def load_usage():
    try:
        return json.load(open(USAGE))
    except (OSError, ValueError):
        return {}


def picked(u, now):
    """Picks made here, each worth 2, halving in weight every two weeks."""
    if not u:
        return 0.0
    count, last = u
    return 2 * count * 0.5 ** ((now - last) / (14 * 86400))


def bump(eid):
    usage = load_usage()
    count, _ = usage.get(eid, [0, 0])
    usage[eid] = [count + 1, time.time()]
    os.makedirs(CACHE, exist_ok=True)
    json.dump(usage, open(USAGE, "w"))


# ---------------------------------------------------------------- rofi

KIND_GLYPH = {"web": "globe", "url": "globe", "ssh": "terminal", "kube": "cubes", "project": "code",
              "config": "cog", "docker": "cube", "command": "terminal", "clipboard": "copy",
              "type": "keyboard", "path": "folder"}
NAME_GLYPH = {"fa": "keyboard", "snip": "magic", "blade (Deputy)": "server", "isc": "server"}


def icon_for(e):
    if e["icon"]:
        return e["icon"]
    if e["kind"] in ("web", "url"):
        host = e["id"].split("/")[2] if "://" in e["id"] else ""
        fav = os.path.join(FAVICONS, host + ".png")
        if os.path.exists(fav):
            return fav
    return glyph(NAME_GLYPH.get(e["name"]) or KIND_GLYPH.get(e["kind"], "terminal"))


def row(e):
    label, _ = KINDS.get(e["kind"], (e["kind"], ""))
    icon = icon_for(e)
    text = html.escape(e["name"])
    if e["hint"]:
        text += f"  <span size='small' foreground='{DIM}'>{html.escape(e['hint'])}</span>"
    text += f"  <span size='small' foreground='{FAINT}'>{label}</span>"
    return f"{text}\0icon\x1f{icon}\x1finfo\x1f{e['id']}"


def main():
    if len(sys.argv) > 1 and os.environ.get("ROFI_RETV", "0") != "0":
        eid = os.environ.get("ROFI_INFO", "")
        for e in entries():
            if e["id"] == eid:
                bump(eid)
                e["act"]()
                break
        return
    print("\0prompt\x1f" + TABS[TAB][0])
    print("\0markup-rows\x1ftrue")
    print("\0no-custom\x1ftrue")
    usage, now = load_usage(), time.time()
    es = list(entries())
    es.sort(key=lambda e: (-(e["w"] + picked(usage.get(e["id"]), now)), e["name"].lower()))
    for e in es:
        print(row(e))


if __name__ == "__main__":
    main()
