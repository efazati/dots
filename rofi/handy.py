#!/usr/bin/env python3
"""handy: one rofi menu for the things reached for all day.

    rofi -show handy -modi handy:~/.config/rofi/handy.py      (Super+Ctrl+space)

Most of the list builds itself, so it never goes stale the way a hand-kept
list did (the old one was 20 entries, half of them samples):
  ssh        every Host in ~/.ssh/config, opens in a terminal
  project    every git repo in ~/projects, opens in VS Code
  kube       kubectl contexts; picking one switches to it (current marked)
  docker     running containers; opens a shell inside
  config     the dotfiles worth editing (i3, polybar, dunst, rofi, zsh, ...)
  system     lock, suspend, screenshot, Do Not Disturb, speaker, VPN, reload
  web        a few fixed links
plus the user's own entries from ~/handy.json (types command, url,
clipboard, type, path, ssh), kept as they were.

Ordering is frecency: how often and how recently each entry was picked,
kept in ~/.cache/handy/usage.json (the old script wrote ranks back into
handy.json on every pick).

Rofi script protocol: called with no argument it prints the rows; called
again with the picked row, ROFI_INFO carries that row's id. Anything it
starts must let go of stdout, or rofi waits for it.
"""
import json, os, subprocess, sys, time, glob, html

HOME = os.path.expanduser("~")
USER_FILE = os.path.join(HOME, "handy.json")
USAGE = os.path.join(HOME, ".cache", "handy", "usage.json")
TERM = ["urxvt", "-e"]
DIM = "#8B93A1"
SCRIPTS = os.path.join(HOME, ".config", "polybar", "scripts")

# label, icon, kind
KINDS = {
    "ssh": ("ssh", "utilities-terminal"),
    "project": ("project", "folder-documents"),
    "kube": ("kube", "network-workgroup"),
    "docker": ("docker", "package-x-generic"),
    "config": ("config", "preferences-system"),
    "system": ("system", "emblem-system"),
    "web": ("web", "web-browser"),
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


# ---------------------------------------------------------------- entries
# each entry: id, kind, name, hint, action (a callable taking no arguments)

def ssh_hosts():
    hosts = []
    try:
        for line in open(os.path.join(HOME, ".ssh", "config")):
            parts = line.split()
            if len(parts) >= 2 and parts[0].lower() == "host":
                hosts += [h for h in parts[1:] if not any(c in h for c in "*?!")]
    except OSError:
        pass
    for h in hosts:
        yield ("ssh:" + h, "ssh", h, "", lambda h=h: run(TERM + ["ssh", h]))


def projects():
    for g in sorted(glob.glob(os.path.join(HOME, "projects", "*", ".git"))):
        p = os.path.dirname(g)
        yield ("project:" + p, "project", os.path.basename(p), "~/projects",
               lambda p=p: run(["code", p]))


def kube():
    cur = out(["kubectl", "config", "current-context"]).strip()
    for c in out(["kubectl", "config", "get-contexts", "-o", "name"]).split():
        hint = "current" if c == cur else ""
        def act(c=c):
            subprocess.run(["kubectl", "config", "use-context", c], capture_output=True)
            notify(f"kubectl → {c}")
        yield ("kube:" + c, "kube", c, hint, act)


def docker():
    for line in out(["docker", "ps", "--format", "{{.Names}}\t{{.Image}}"]).splitlines():
        name, _, image = line.partition("\t")
        yield ("docker:" + name, "docker", name, image,
               lambda n=name: run(TERM + ["docker", "exec", "-it", n, "sh", "-c", "bash || sh"]))


def configs():
    files = [
        ("i3", "~/.config/i3/config"), ("polybar", "~/.config/polybar/config.ini"),
        ("dunst", "~/.config/dunst/dunstrc"), ("rofi theme", "~/.config/rofi/theme.rasi"),
        ("handy", "~/.config/rofi/handy.py"), ("handy entries", "~/handy.json"),
        ("zsh", "~/.zshrc"), ("ssh", "~/.ssh/config"), ("picom", "~/.config/picom/picom.conf"),
        ("dotfiles repo", "~/projects/dots"),
    ]
    for name, path in files:
        full = os.path.expanduser(path)
        yield ("config:" + path, "config", name, path, lambda f=full: run(["code", f]))


def system():
    yield ("sys:lock", "system", "Lock screen", "", lambda: run(
        "setxkbmap -layout us,ir; i3lock -t -i ~/images/lock.png", shell=True))
    yield ("sys:suspend", "system", "Suspend", "", lambda: run(["systemctl", "suspend"]))
    yield ("sys:shot", "system", "Screenshot area", "flameshot", lambda: run(["flameshot", "gui", "-d", "400"]))
    yield ("sys:dnd", "system", "Do Not Disturb on/off", "notifications",
           lambda: run(["dunstctl", "set-paused", "toggle"]))
    yield ("sys:speaker", "system", "Speaker…", "pick output", lambda: run([SCRIPTS + "/audio.sh", "--menu"]))
    yield ("sys:vpn", "system", "VPN…", "WireGuard and NetworkManager", lambda: run([SCRIPTS + "/vpn.sh", "--menu"]))
    yield ("sys:history", "system", "Last notification", "dunst history", lambda: run(["dunstctl", "history-pop"]))
    yield ("sys:i3", "system", "Reload i3", "", lambda: run(["i3-msg", "reload"]))
    yield ("sys:polybar", "system", "Restart polybar", "", lambda: run(["polybar-msg", "cmd", "restart"]))
    yield ("sys:htop", "system", "htop", "", lambda: run(TERM + ["htop"]))


def web():
    for name, url in [("GitHub pull requests", "https://github.com/pulls"),
                      ("Deputy", "https://deputy.efazati.org:7720/")]:
        yield ("web:" + url, "web", name, url, lambda u=url: run(["xdg-open", u]))


# the old list's placeholders, and wg0 up/down which vpn.sh replaced
SKIP = {("debug", "debug"), ("ssh", "sample_ssh"), ("command", "wg_up"), ("command", "wg_down")}


def user_entries():
    try:
        data = json.load(open(USER_FILE))
    except (OSError, ValueError):
        return
    for it in data:
        t, n = it.get("type", ""), it.get("name", "")
        if (t, n) in SKIP or t not in KINDS:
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
        yield (f"user:{t}:{n}", t, n, hint, act)


SOURCES = [user_entries, system, ssh_hosts, projects, kube, docker, configs, web]


def entries():
    for src in SOURCES:
        try:
            yield from src()
        except Exception:
            continue


# ---------------------------------------------------------------- frecency

def load_usage():
    try:
        return json.load(open(USAGE))
    except (OSError, ValueError):
        return {}


def score(u, now):
    if not u:
        return 0.0
    if u[1] is None:  # carried over from a rank in handy.json, counted as a month old
        u = [u[0], now - 30 * 86400]
    count, last = u
    age_days = (now - last) / 86400
    return count / (1 + age_days / 7)  # a week-old pick weighs half


def bump(eid):
    usage = load_usage()
    count, _ = usage.get(eid, [0, 0])
    usage[eid] = [count + 1, time.time()]
    os.makedirs(os.path.dirname(USAGE), exist_ok=True)
    json.dump(usage, open(USAGE, "w"))


# ---------------------------------------------------------------- rofi

def row(e):
    eid, kind, name, hint, _ = e
    label, icon = KINDS.get(kind, (kind, "application-x-executable"))
    text = f"{html.escape(name)}"
    if hint.startswith("http"):
        hint = hint.split("/")[2]  # the host is enough to recognise a link
    if hint:
        text += f"  <span size='small' foreground='{DIM}'>{html.escape(hint)}</span>"
    text += f"  <span size='small' foreground='#5F6774'>{label}</span>"
    return f"{text}\0icon\x1f{icon}\x1finfo\x1f{eid}"


def main():
    if len(sys.argv) > 1 and os.environ.get("ROFI_RETV", "0") != "0":
        eid = os.environ.get("ROFI_INFO", "")
        for e in entries():
            if e[0] == eid:
                bump(eid)
                e[4]()
                break
        return
    print("\0prompt\x1fhandy")
    print("\0markup-rows\x1ftrue")
    print("\0no-custom\x1ftrue")
    usage, now = load_usage(), time.time()
    es = list(entries())
    # the old script kept ranks inside handy.json; they still count until
    # the entry has been picked here
    try:
        for it in json.load(open(USER_FILE)):
            eid = "user:%s:%s" % (it.get("type"), it.get("name"))
            if it.get("rank") and eid not in usage:
                usage[eid] = [it["rank"], None]
    except (OSError, ValueError):
        pass
    order = {k: i for i, k in enumerate(["user", "sys", "ssh", "project", "kube", "docker", "config", "web"])}
    es.sort(key=lambda e: (-score(usage.get(e[0]), now), order.get(e[0].split(":")[0], 9), e[2].lower()))
    for e in es:
        print(row(e))


main()
