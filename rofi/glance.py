#!/usr/bin/env python3
"""glance: Jira, GitHub and mail in one rofi window.  Super+Ctrl+i
Four tabs (Tab and Shift+Tab move between them), each its own rofi mode, the
same way handy is built: the script is linked as glance-jira,
glance-activity, glance-github and glance-mail, and reads which tab it is
from the name it was started under.
  Jira      open tickets assigned to me, most recently touched first
  Activity  tickets I reported, watch or own, changed in the last 3 days
  GitHub    unread notifications, then PRs waiting on my review, then mine
  Mail      both inboxes (work and personal), newest first, unread marked
Enter opens the row in the browser it is used in (mail in Firefox, the rest
in Chromium, as handy does); a GitHub notification opened is marked read.
Where the data comes from, and why it is cached:
  - Jira and mail are read on deputy-blade through Deputy's own MCP servers
    (glance/remote.py sent over ssh), because the Jira and Gmail tokens live
    there and should not be copied to every laptop. That takes 3-5 s.
  - GitHub through gh, which is signed in here.
So the menu never waits on the network: it draws ~/.cache/glance/feed.json,
which glance.timer refreshes every 3 minutes, and an open that finds it
older than a minute refreshes it in the background for the next look.
"""
import datetime, fcntl, html, json, os, subprocess, sys, time

HOME = os.path.expanduser("~")
DOTS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CACHE = os.path.join(HOME, ".cache", "glance")
FEED = os.path.join(CACHE, "feed.json")
DEPUTY_HOST = "deputy@deputy-blade"
ROFI = os.path.dirname(os.path.abspath(__file__))
TABS = ["jira", "activity", "github", "mail"]
CHROMIUM, FIREFOX = "chromium", "firefox"

# FontAwesome 4.7, which dots-doctor installs everywhere
FA = {"ticket": "", "history": "", "bell": "", "eye": "",
      "fork": "", "at": "", "times": "", "comment": "",
      "envelope": "", "envelope-o": "", "check": "", "user": ""}
C = {"fg": "#E6E9EF", "dim": "#8B93A1", "faint": "#5C6370", "blue": "#6CB6FF", "green": "#A3D977",
     "orange": "#F5A65B", "red": "#EF6B73", "gold": "#F0C674", "purple": "#C792EA", "cyan": "#5FD7D7"}
STATUS = {"To Do": "dim", "Backlog": "faint", "In Progress": "blue", "In Review": "purple", "Done": "green",
          "Blocked": "red"}


# ------------------------------------------------------------------ refresh
def sh(cmd, stdin=None, timeout=60):
    return subprocess.run(cmd, stdin=stdin, capture_output=True, text=True, timeout=timeout)


def web_url(api, repo):
    # api.github.com/repos/O/R/pulls/N -> github.com/O/R/pull/N
    if not api:
        return f"https://github.com/{repo}/actions"
    u = api.replace("https://api.github.com/repos/", "https://github.com/")
    return u.replace("/pulls/", "/pull/").replace("/commits/", "/commit/")


def github():
    out, err = [], []
    seen = set()
    r = sh(["gh", "api", "notifications?per_page=40"])
    if r.returncode == 0:
        for n in json.loads(r.stdout):
            title = n["subject"]["title"]
            # CI noise: a run that passed is not news, one that failed is
            if n["reason"] == "ci_activity" and "fail" not in title.lower():
                continue
            url = web_url(n["subject"].get("url"), n["repository"]["full_name"])
            seen.add(url)
            out.append({"kind": "notif", "reason": n["reason"], "type": n["subject"]["type"], "title": title,
                        "repo": n["repository"]["full_name"], "url": url, "at": n["updated_at"],
                        "thread": n["id"], "unread": n["unread"]})
    else:
        err.append("notifications: " + r.stderr.strip()[:120])
    fields = "number,title,repository,url,updatedAt,author,isDraft"
    for kind, flag in (("review", "--review-requested=@me"), ("mine", "--author=@me")):
        r = sh(["gh", "search", "prs", flag, "--state=open", "--json", fields, "--limit", "20"])
        if r.returncode != 0:
            err.append(kind + ": " + r.stderr.strip()[:120])
            continue
        for p in json.loads(r.stdout):
            if p["url"] in seen:
                continue
            seen.add(p["url"])
            out.append({"kind": kind, "title": p["title"], "repo": p["repository"]["nameWithOwner"],
                        "num": p["number"], "url": p["url"], "at": p["updatedAt"],
                        "author": p["author"]["login"], "draft": p["isDraft"]})
    return out, "; ".join(err)


def refresh():
    os.makedirs(CACHE, exist_ok=True)
    lock = open(os.path.join(CACHE, "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return  # another refresh is already on it
    old = {}
    try:
        old = json.load(open(FEED))
    except Exception:
        pass
    feed = {"at": time.time(), "errors": {}}
    try:
        with open(os.path.join(DOTS, "glance", "remote.py")) as f:
            r = sh(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", DEPUTY_HOST, "python3", "-"], stdin=f, timeout=90)
        d = json.loads(r.stdout) if r.returncode == 0 else None
        if d is None:
            raise RuntimeError(r.stderr.strip()[:160] or "no answer")
        for k in ("jira", "activity", "mail"):
            feed[k] = d.get(k, [])
        feed["errors"].update(d.get("errors", {}))
    except Exception as e:
        # keep what we had rather than blank the tabs
        for k in ("jira", "activity", "mail"):
            feed[k] = old.get(k, [])
        feed["errors"]["deputy"] = str(e)[:160]
    try:
        feed["github"], err = github()
        if err:
            feed["errors"]["github"] = err
    except Exception as e:
        feed["github"] = old.get("github", [])
        feed["errors"]["github"] = str(e)[:160]
    tmp = FEED + ".tmp"
    with open(tmp, "w") as f:
        json.dump(feed, f, ensure_ascii=False)
    os.replace(tmp, FEED)


# --------------------------------------------------------------------- draw
def esc(s):
    return html.escape(s or "", quote=False)


def span(text, colour, **kw):
    extra = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in kw.items())
    return f'<span foreground="{C.get(colour, colour)}"{extra}>{text}</span>'


def icon(name, colour):
    return span(FA[name], colour, font="FontAwesome 12")


def ago(iso):
    try:
        t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.astimezone()
        s = (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds()
    except Exception:
        return iso
    if s < 3600:
        return f"{max(1, int(s // 60))}m"
    if s < 86400:
        return f"{int(s // 3600)}h"
    return f"{int(s // 86400)}d"


def meta(*parts):
    return span("  ·  ".join(p for p in parts if p), "dim", size="small")


def rows_jira(feed, activity=False):
    for t in feed.get("activity" if activity else "jira", []):
        st = span(esc(t["status"]), STATUS.get(t["status"], "dim"), size="small")
        if activity:
            yield (icon("history", "cyan") + "  " + span(f"<b>{t['key']}</b>", "fg") + "   " + esc(t["title"]) +
                   "   " + st + "  " + meta(t["who"].split()[0] if t["who"] else "", t["when"])), t["url"]
        else:
            yield (icon("ticket", "blue") + "  " + span(f"<b>{t['key']}</b>", "fg") + "   " + esc(t["title"]) +
                   "   " + st + "  " + meta(t["when"])), t["url"]


REASON = {"review_requested": ("eye", "purple", "review"), "mention": ("at", "gold", "mention"),
          "team_mention": ("at", "gold", "team"), "comment": ("comment", "blue", "comment"),
          "author": ("comment", "blue", "yours"), "ci_activity": ("times", "red", "CI failed"),
          "assign": ("user", "orange", "assigned"), "state_change": ("check", "green", "state")}


def rows_github(feed):
    for g in feed.get("github", []):
        where = f"{g['repo'].split('/')[-1]}" + (f"#{g['num']}" if g.get("num") else "")
        if g["kind"] == "notif":
            ic, col, why = REASON.get(g["reason"], ("bell", "blue", g["reason"].replace("_", " ")))
            title = f"<b>{esc(g['title'])}</b>" if g["unread"] else esc(g["title"])
            yield (icon(ic, col if g["unread"] else "faint") + "  " + title + "   " +
                   meta(why, g["repo"].split("/")[-1], ago(g["at"]))), g["url"] + "\t" + g["thread"]
        elif g["kind"] == "review":
            yield (icon("eye", "purple") + "  " + esc(g["title"]) + "   " +
                   meta("review for " + g["author"], where, ago(g["at"]))), g["url"]
        else:
            yield (icon("fork", "faint" if g["draft"] else "green") + "  " + esc(g["title"]) + "   " +
                   meta("draft" if g["draft"] else "my PR", where, ago(g["at"]))), g["url"]


def rows_mail(feed):
    for m in feed.get("mail", []):
        box = "work" if "donedeploy" in m["account"] else "personal"
        who = esc(m["from"])
        line = (icon("envelope" if m["unread"] else "envelope-o", "gold" if m["unread"] else "faint") + "  " +
                (span(f"<b>{who}</b>", "fg") if m["unread"] else span(who, "dim")) + "   " + esc(m["title"]) +
                "   " + meta(box, ago(m["at"])))
        if m.get("url"):
            yield line, m["url"]


def counts(feed):
    return {"jira": len(feed.get("jira", [])), "activity": len(feed.get("activity", [])),
            "github": sum(1 for g in feed.get("github", []) if g.get("unread") or g["kind"] == "review"),
            "mail": sum(1 for m in feed.get("mail", []) if m["unread"])}


def load():
    try:
        return json.load(open(FEED))
    except Exception:
        return {}


def header(feed):
    age = time.time() - feed.get("at", 0)
    msg = f"updated {int(age // 60)} min ago" if age >= 60 else "updated just now"
    errs = feed.get("errors") or {}
    if errs:
        msg += "   " + span("⚠ " + esc("; ".join(f"{k}: {v}" for k, v in errs.items()))[:160], "red")
    return msg


def list_tab(tab):
    feed = load()
    print("\0markup-rows\x1ftrue")
    print("\0no-custom\x1ftrue")
    print("\0message\x1f" + span(header(feed), "dim", size="small"))
    rows = {"jira": lambda: rows_jira(feed), "activity": lambda: rows_jira(feed, True),
            "github": lambda: rows_github(feed), "mail": lambda: rows_mail(feed)}[tab]()
    n = 0
    for text, info in rows:
        n += 1
        print(text.replace("\n", " ") + "\0info\x1f" + info)
    if not n:
        print(span("nothing here", "dim") + "\0nonselectable\x1ftrue")


def act(tab, info):
    url, _, thread = info.partition("\t")
    browser = FIREFOX if tab == "mail" else CHROMIUM
    subprocess.Popen([browser, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    if thread:
        subprocess.Popen(["gh", "api", "-X", "PATCH", "notifications/threads/" + thread],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def open_menu(first="jira"):
    feed = load()
    if not feed:
        refresh()
        feed = load()
    elif time.time() - feed.get("at", 0) > 60:
        subprocess.Popen([os.path.realpath(__file__), "--refresh"], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    n = counts(feed)
    label = {"jira": " Jira", "activity": " Activity", "github": " GitHub", "mail": " Mail"}
    modi = ",".join(f"{label[t]} {n[t]}:{ROFI}/glance-{t}" for t in TABS)
    first_name = f"{label[first]} {n[first]}"
    os.execvp("rofi", ["rofi", "-show", first_name, "-modi", modi, "-i", "-p", "",
                       "-theme-str", THEME])


THEME = """
window { width: 1100px; y-offset: -40px; }
listview { lines: 14; }
element { padding: 7px 10px; children: [ element-text ]; }
element-text { font: "Noto Sans 11"; }
button { font: "FontAwesome 10"; }
textbox { font: "Noto Sans 9"; }
entry { placeholder: "Filter…"; }
"""

if __name__ == "__main__":
    name = os.path.basename(sys.argv[0]).removesuffix(".py")
    if "--refresh" in sys.argv:
        refresh()
    elif name.startswith("glance-"):
        tab = name.removeprefix("glance-")
        if len(sys.argv) > 1 and os.environ.get("ROFI_RETV", "0") != "0":
            if os.environ.get("ROFI_INFO"):
                act(tab, os.environ["ROFI_INFO"])
        else:
            list_tab(tab)
    else:
        open_menu(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in TABS else "jira")
