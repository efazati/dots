#!/usr/bin/env python3
"""glance: what is waiting, from every Deputy, in one rofi window.  Super+Ctrl+i

Four tabs (Tab and Shift+Tab move between them), each its own rofi mode, the
way handy is built: the script is linked as glance-jira, glance-activity,
glance-github and glance-mail, and reads which tab it is from that name.
  Jira      open tickets assigned to me
  Activity  my tickets someone else touched in the last 3 days, and who
  GitHub    notifications, PRs waiting on my review, my own PRs
  Mail      every inbox, newest first, unread in bold

Everything comes from Deputy, never from Jira, GitHub or Gmail directly: each
Deputy in glance/deputies is asked over ssh (`deputy glance`), answers for
its own accounts, and its rows are drawn beside the others'. No token lives
on this machine. (The first version asked gh and Gmail itself; with a second
Deputy that would have meant a second set of every token on every laptop.)

Enter on a row opens it: the details (`deputy glance show`), then a choice of
what to do. Open it in the browser, or hand it to one of that Deputy's
sessions: pick a suggested instruction (or write one), pick the session (a
free one is marked), edit the words, and it goes as `deputy send -s <id>`.

The menu never waits on the network: it draws ~/.cache/glance/feed.json,
which glance.timer refreshes every 3 minutes, and an open that finds it
older than a minute refreshes it in the background for the next look.
"""
import concurrent.futures, datetime, fcntl, html, json, os, re, shlex, subprocess, sys, time

HOME = os.path.expanduser("~")
DOTS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CACHE = os.path.join(HOME, ".cache", "glance")
FEED = os.path.join(CACHE, "feed.json")
ROFI = os.path.dirname(os.path.abspath(__file__))
TABS = ["jira", "activity", "github", "mail"]
CHROMIUM, FIREFOX = "chromium", "firefox"
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6"]

FA = {"ticket": "", "history": "", "bell": "", "eye": "", "fork": "",
      "at": "", "times": "", "comment": "", "envelope": "", "envelope-o": "",
      "check": "", "user": "", "globe": "", "send": "", "pencil": "",
      "terminal": "", "circle": "", "circle-o": "", "github": "", "search": ""}
C = {"fg": "#E6E9EF", "dim": "#8B93A1", "faint": "#5C6370", "blue": "#6CB6FF", "green": "#A3D977",
     "orange": "#F5A65B", "red": "#EF6B73", "gold": "#F0C674", "purple": "#C792EA", "cyan": "#5FD7D7"}
STATUS = {"new": "dim", "indeterminate": "blue", "done": "green"}


# ---------------------------------------------------------------- deputies
def deputies():
    """name, ssh target, deputy user: ~/.config/glance/deputies when this
    machine has its own list, else the dots' one."""
    for path in (os.path.join(HOME, ".config", "glance", "deputies"), os.path.join(DOTS, "glance", "deputies")):
        if os.path.exists(path):
            out = []
            for line in open(path):
                f = line.split("#")[0].split()
                if len(f) >= 3:
                    out.append({"name": f[0], "ssh": f[1], "user": f[2]})
            return out
    return []


def deputy_cmd(d, *args):
    """A deputy command on d's machine. ~/.local/bin is spelled out: a
    non-interactive ssh shell reads no rc file and has no ~/.local/bin."""
    remote = "~/.local/bin/deputy -u " + shlex.quote(d["user"]) + " " + " ".join(shlex.quote(a) for a in args)
    return SSH + [d["ssh"], remote]


def run_on(d, *args, timeout=60):
    r = subprocess.run(deputy_cmd(d, *args), capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr.strip() or r.stdout.strip() or "failed").splitlines()[-1][:200])
    return r.stdout


def by_name(name):
    return next((d for d in deputies() if d["name"] == name), None)


# ----------------------------------------------------------------- refresh
def refresh():
    os.makedirs(CACHE, exist_ok=True)
    lock = open(os.path.join(CACHE, "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return  # another refresh is already on it
    old = load().get("deputies", {})
    feed = {"at": time.time(), "deputies": {}}

    def one(d):
        try:
            return d["name"], json.loads(run_on(d, "glance"))
        except Exception as e:
            # keep what that Deputy said last rather than blank its rows
            prev = dict(old.get(d["name"], {}))
            prev["unreachable"] = str(e)[:200]
            return d["name"], prev

    with concurrent.futures.ThreadPoolExecutor() as ex:
        for name, f in ex.map(one, deputies()):
            feed["deputies"][name] = f
    tmp = FEED + ".tmp"
    with open(tmp, "w") as f:
        json.dump(feed, f, ensure_ascii=False)
    os.replace(tmp, FEED)


def load():
    try:
        return json.load(open(FEED))
    except Exception:
        return {}


# -------------------------------------------------------------------- draw
def esc(s):
    return html.escape(s or "", quote=False)


def span(text, colour, **kw):
    extra = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in kw.items())
    return f'<span foreground="{C.get(colour, colour)}"{extra}>{text}</span>'


def icon(name, colour, size=12):
    return span(FA[name], colour, font=f"FontAwesome {size}")


def ago(iso):
    try:
        t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00"))
        s = (datetime.datetime.now(datetime.timezone.utc) - t).total_seconds()
    except Exception:
        return ""
    if s < 3600:
        return f"{max(1, int(s // 60))}m"
    if s < 86400:
        return f"{int(s // 3600)}h"
    return f"{int(s // 86400)}d"


def meta(*parts):
    return span("  ·  ".join(p for p in parts if p), "dim", size="small")


def first(name):
    return (name or "").split()[0] if name else ""


REASON = {"review_requested": ("eye", "purple", "review"), "mention": ("at", "gold", "mention"),
          "team_mention": ("at", "gold", "team"), "comment": ("comment", "blue", "comment"),
          "author": ("comment", "blue", "yours"), "ci_activity": ("times", "red", "CI failed"),
          "assign": ("user", "orange", "assigned"), "state_change": ("check", "green", "state")}


def line2(*parts):
    """The row's second line: small and dim, parts already marked up. rofi
    draws a row of two lines when its markup holds a newline, and a script
    mode cannot send a raw one (it ends the row), hence the character
    reference, which Pango reads as one."""
    return "&#10;" + '<span size="small">' + span("   ·   ", "faint").join(p for p in parts if p) + "</span>"


def iso(markup):
    """Text that may be Persian, kept to its own direction (FSI ... PDI)
    inside a line that is otherwise English: without it a Persian comment
    pulled the names and dates beside it into its right-to-left order."""
    return "\u2068" + markup + "\u2069"


def chip(text, colour):
    return span(esc(text), colour)


def small_icon(name, colour):
    return span(FA[name], colour, font="FontAwesome 8")


REVIEW = {"APPROVED": ("check", "green", "approved"), "CHANGES_REQUESTED": ("times", "red", "changes asked"),
          "REVIEW_REQUIRED": ("eye", "orange", "needs review")}
CHECKS = {"SUCCESS": ("check", "green", "CI"), "FAILURE": ("times", "red", "CI failed"), "ERROR": ("times", "red", "CI error"),
          "PENDING": ("circle", "orange", "CI running"), "EXPECTED": ("circle", "orange", "CI waiting")}
PRIO = {"highest": "red", "high": "red", "critical": "red", "blocker": "red", "low": "faint", "lowest": "faint"}


def pr_bits(g):
    bits = []
    if g.get("review") in REVIEW:
        ic, col, word = REVIEW[g["review"]]
        bits.append(small_icon(ic, col) + " " + chip(word, col))
    if g.get("checks") in CHECKS:
        ic, col, word = CHECKS[g["checks"]]
        bits.append(small_icon(ic, col) + " " + chip(word, col))
    if g.get("add") or g.get("del"):
        bits.append(span(f"+{g.get('add', 0)}", "green") + " " + span(f"−{g.get('del', 0)}", "red"))
    if g.get("comments"):
        bits.append(small_icon("comment", "dim") + f" {g['comments']}")
    return bits


def oneline(s, n):
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[:n].rstrip() + "…"


def rows(tab, feed):
    """(markup, info) per row, every Deputy's rows together. info is what
    Enter needs: deputy, then what `glance show` takes, or a bare URL. Each
    row is two lines: what it is, then what is going on with it."""
    many = len(feed.get("deputies", {})) > 1
    out = []
    for dname, f in feed.get("deputies", {}).items():
        tag = span(esc(dname), "cyan", size="small") + "  " if many else ""
        if tab in ("jira", "activity"):
            for t in f.get(tab) or []:
                st = chip(t["status"], STATUS.get(t.get("category"), "dim"))
                pr = ""
                if t.get("prs"):
                    col = {"OPEN": "blue", "MERGED": "purple", "DECLINED": "red"}.get(t.get("pr_state", ""), "dim")
                    pr = small_icon("fork", col) + " " + chip(f"{t['prs']} PR {t.get('pr_state', '').lower()}", col)
                cm = small_icon("comment", "dim") + f" {t['comments']}" if t.get("comments") else ""
                if tab == "jira":
                    ic = icon("ticket", "blue")
                    prio = t.get("priority") or ""
                    second = line2(st, esc(t.get("type", "")), chip(prio, PRIO.get(prio.lower(), "dim")) if prio else "",
                                   pr, cm, span(ago(t.get("updated", "")), "dim"))
                else:
                    ic = icon("history", "cyan")
                    what = t.get("what", "")
                    if what.startswith("comment: "):
                        what = small_icon("comment", "blue") + " " + span(iso(esc(oneline(what[9:], 110))), "fg")
                    else:
                        what = span(iso(esc(oneline(what, 110))), "fg")
                    second = line2(span(esc(first(t.get("by"))), "cyan"), what, st, span(ago(t.get("at", "")), "dim"))
                key = t.get("at") or t.get("updated") or ""
                out.append((key, ic + "  " + tag + span(f"<b>{t['key']}</b>", "fg") + "   " + iso(esc(t["title"])) + second,
                            json.dumps([dname, "jira", t["key"], t["url"]])))
        elif tab == "github":
            for g in f.get("github") or []:
                where = g["repo"].split("/")[-1] + (f"#{g['number']}" if g.get("number") else "")
                kind = "pr" if g.get("type", "PullRequest") == "PullRequest" else ("issue" if g.get("type") == "Issue" else "")
                info = json.dumps([dname, kind, g["url"], g["url"]] if kind else [dname, "url", g["url"], g["url"]])
                who = span(esc(g.get("author", "")), "dim")
                if g["kind"] == "notif":
                    ic, col, why = REASON.get(g["reason"], ("bell", "blue", g["reason"].replace("_", " ")))
                    title = f"<b>{esc(g['title'])}</b>" if g.get("unread") else esc(g["title"])
                    first_line = icon(ic, col if g.get("unread") else "faint") + "  " + tag + title
                    role = chip(why, col)
                elif g["kind"] == "review":
                    first_line = icon("eye", "purple") + "  " + tag + esc(g["title"])
                    role = chip("review asked", "purple")
                else:
                    first_line = icon("fork", "faint" if g.get("draft") else "green") + "  " + tag + esc(g["title"])
                    role = chip("draft" if g.get("draft") else "mine", "faint" if g.get("draft") else "green")
                second = line2(span(esc(where), "fg"), role, who if g["kind"] != "mine" and g.get("author") else "",
                               *pr_bits(g), span(ago(g["updated"]), "dim"))
                out.append(("", first_line + second, info))
        elif tab == "mail":
            for m in f.get("mail") or []:
                who = esc(m["from"])
                unread = m.get("unread")
                first_line = (icon("envelope" if unread else "envelope-o", "gold" if unread else "faint") + "  " + tag +
                              (span(f"<b>{who}</b>", "fg") if unread else span(who, "dim")) + "   " +
                              (f"<b>{esc(m['subject'])}</b>" if unread else esc(m["subject"])))
                second = line2(span(iso(esc(oneline(m.get("snippet", ""), 120))), "dim"), chip(m["account"], "cyan"),
                               span(ago(m["date"]), "dim"))
                out.append((m["date"], first_line + second, json.dumps([dname, "mail", m["account"], m["id"], m["url"]])))
    if tab != "github":
        out.sort(key=lambda r: r[0], reverse=True)
    return [(line, info) for _, line, info in out]


def counts(feed):
    n = dict.fromkeys(TABS, 0)
    for f in feed.get("deputies", {}).values():
        n["jira"] += len(f.get("jira") or [])
        n["activity"] += len(f.get("activity") or [])
        n["github"] += sum(1 for g in f.get("github") or [] if g.get("unread") or g["kind"] == "review")
        n["mail"] += sum(1 for m in f.get("mail") or [] if m.get("unread"))
    return n


def header(feed):
    age = time.time() - feed.get("at", 0)
    msg = f"updated {int(age // 60)} min ago" if age >= 60 else "updated just now"
    bad = []
    for name, f in feed.get("deputies", {}).items():
        if f.get("unreachable"):
            bad.append(f"{name}: {f['unreachable']}")
        for k, v in (f.get("errors") or {}).items():
            bad.append(f"{name} {k}: {v}")
    if bad:
        msg += "   " + span("⚠ " + esc("; ".join(bad))[:220], "red")
    return span(msg, "dim", size="small")


def list_tab(tab):
    feed = load()
    print("\0markup-rows\x1ftrue")
    print("\0no-custom\x1ftrue")
    print("\0message\x1f" + header(feed))
    n = 0
    for text, info in rows(tab, feed):
        n += 1
        print(text.replace("\n", " ") + "\0info\x1f" + info)
    if not n:
        print(span("nothing here", "dim") + "\0nonselectable\x1ftrue")


# ------------------------------------------------------------ opening a row
def browse(url, mail=False):
    subprocess.Popen([FIREFOX if mail else CHROMIUM, url], stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def notify(text, urgent=False):
    subprocess.Popen(["notify-send", "-a", "glance"] + (["-u", "critical"] if urgent else []) + ["glance", text],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def dmenu(rows_, prompt, message="", width="900px", lines=None, filter_=None, markup=True, custom=False, selected=0):
    """One rofi -dmenu step: the picked row's index, or the typed text when
    custom is set and nothing was picked; None on Esc."""
    args = ["rofi", "-dmenu", "-i", "-p", prompt, "-format", "i" if not custom else "s",
            "-theme-str", f"window {{ width: {width}; }} listview {{ lines: {lines or min(max(len(rows_), 1), 12)}; }}"
                          " element { children: [ element-text ]; } textbox { font: \"Noto Sans 10\"; }",
            "-selected-row", str(selected)]
    if markup:
        args.append("-markup-rows")
    if message:
        args += ["-mesg", message]
    if filter_ is not None:
        args += ["-filter", filter_]
    if not custom:
        args.append("-no-custom")
    r = subprocess.run(args, input="\n".join(r.replace("\n", " ") for r in rows_), capture_output=True, text=True)
    if r.returncode != 0:
        return None
    out = r.stdout.rstrip("\n")
    if custom:
        return out
    return int(out) if out.lstrip("-").isdigit() else None


TONE = {"good": "green", "bad": "red", "busy": "orange", "quiet": "dim", "": "fg"}
CHECK = {"fail": ("times", "red"), "running": ("circle", "orange"), "pass": ("check", "green"), "skipped": ("circle-o", "faint")}


def md(text, max_lines=10, max_chars=700):
    """Markdown as Pango markup, for reading in rofi's message box: headings
    and bold stand out, lists get bullets, code is monospace, a link shows its
    words and a bare URL its tail. Past max_lines, or max_chars of text (a
    line wraps, so lines alone let one long paragraph fill the screen), it
    stops with a mark; the rest is one "Open in the browser" away."""
    out, n, fence, used = [], 0, False, 0
    for raw in (text or "").splitlines():
        line = raw.rstrip()
        if line.strip().startswith("```"):
            fence = not fence
            continue
        if not line.strip():
            if out and out[-1] != "":
                out.append("")
            continue
        if re.fullmatch(r"\s*(-{3,}|\*{3,}|_{3,})\s*", line):
            continue
        if n >= max_lines or used >= max_chars:
            out.append(span("…", "dim"))
            break
        n += 1
        if used + len(line) > max_chars:
            line = line[:max(40, max_chars - used)].rstrip() + " …"
        used += len(line)
        if fence:
            out.append(span(f"<tt>{esc(line)}</tt>", "dim"))
            continue
        h = re.match(r"^(#{1,6})\s+(.*)", line)
        body = esc(h.group(2) if h else line)
        # links before anything else marks them up, so their URL is gone
        # before the bare-URL rule looks
        links = []

        def keep(m):
            links.append(span(f"<u>{m.group(1)}</u>", "blue"))
            return f"\x00{len(links) - 1}\x00"
        body = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)", keep, body)
        body = re.sub(r"https?://(?:www\.)?([^\s<\x00]+)", lambda m: keep_url(links, m.group(1)), body)
        body = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", body)
        body = re.sub(r"`([^`]+)`", lambda m: span(f"<tt>{m.group(1)}</tt>", "gold"), body)
        body = re.sub(r"\x00(\d+)\x00", lambda m: links[int(m.group(1))], body)
        if h:
            out.append(span(f"<b>{body}</b>", "gold"))
            continue
        b = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(\[[ xX]\]\s+)?(.*)", body)
        if b:
            pad = "    " * (len(b.group(1)) // 2)
            box = b.group(3)
            if box:
                mark = "☑" if box.strip()[1] in "xX" else "☐"
            else:
                mark = b.group(2) if b.group(2)[0].isdigit() else "•"
            out.append(f"{pad}  {span(mark, 'cyan')} {b.group(4)}")
            continue
        if body.startswith("&gt;"):
            out.append(span("▎ ", "faint") + span(body.removeprefix("&gt;").strip(), "dim"))
            continue
        out.append(body)
    while out and out[-1] == "":
        out.pop()
    return "\n".join(out)


def keep_url(links, rest):
    links.append(span(short_url(rest), "blue"))
    return f"\x00{len(links) - 1}\x00"


def short_url(rest):
    """github.com/donedeploy/EasyEnv/pull/4911 -> EasyEnv#4911, a Jira
    address its key; others keep their host and the end of the path."""
    m = re.match(r"github\.com/[^/]+/([^/]+)/(?:pull|issues)/(\d+)", rest)
    if m:
        return f"{m.group(1)}#{m.group(2)}"
    m = re.match(r"[^/]+\.atlassian\.net/browse/([A-Z][A-Z0-9]+-\d+)", rest)
    if m:
        return m.group(1)
    host, _, path = rest.partition("/")
    tail = path.rstrip("/").split("/")[-1] if path else ""
    return host + ("/…/" + tail[:24] if tail else "")


def render_detail(det):
    """The top of the detail window: the title, the fields as a strip of
    label and value, CI, linked PRs, the text, and the last comments."""
    parts = []
    key = span(f"<b>{esc(det.get('key'))}</b>   ", "gold") if det.get("key") else ""
    parts.append(f'<span size="x-large">{key}<b>{esc(det.get("title"))}</b></span>')
    fields = [span(esc(f["label"]), "faint", size="small") + "  " + span(esc(f["value"]), TONE.get(f.get("tone", ""), "fg"))
              for f in det.get("fields", []) if f.get("value")]
    for i in range(0, len(fields), 4):
        parts.append("        ".join(fields[i:i + 4]))
    checks = det.get("checks") or []
    if checks:
        cnt = {k: sum(1 for c in checks if c["state"] == k) for k in CHECK}
        line = span("CI", "faint", size="small") + "   " + "     ".join(
            span(FA[CHECK[k][0]], CHECK[k][1], font="FontAwesome 9") + f" {cnt[k]} {k}"
            for k in ("pass", "fail", "running") if cnt[k])
        failed = [c["name"] for c in checks if c["state"] == "fail"]
        if failed:
            line += "      " + span(esc(", ".join(failed[:4])), "red")
        parts.append(line)
    for l in det.get("links") or []:
        col = {"open": "blue", "merged": "purple", "declined": "red"}.get(l.get("state", ""), "dim")
        parts.append(span(FA["fork"], col, font="FontAwesome 9") + "  " + span(esc(l.get("state", "")), col) + "   " +
                     esc(l["title"]) + "   " + span(short_url(l["url"].split("://", 1)[-1]), "blue"))
    body = md(det.get("body", ""))
    if body:
        parts += ["", body]
    comments = det.get("comments") or []
    if comments:
        comments = comments[-2:]
        parts += ["", span(f"<b>Comments</b>   the last {len(comments)}", "faint")]
        for c in comments:
            parts.append(span(FA["comment"], "blue", font="FontAwesome 9") + "  " + span(f"<b>{esc(c['author'])}</b>", "cyan") +
                         "   " + span(ago(c.get("at", "")), "dim", size="small"))
            parts.append(md(c.get("body", ""), max_lines=3, max_chars=260))
    return "\n".join(parts)


def detail(info):
    """The second step: what the row is, and what to do with it."""
    dname, kind, *rest = info
    d = by_name(dname)
    url = rest[-1]
    if kind == "url" or d is None:
        browse(url)
        return
    show = {"jira": ["glance", "show", "jira", rest[0]], "pr": ["glance", "show", "pr", rest[0]],
            "issue": ["glance", "show", "issue", rest[0]], "mail": ["glance", "show", "mail", rest[0], rest[1]]}[kind]
    try:
        det = json.loads(run_on(d, *show, timeout=45))
    except Exception as e:
        notify(f"{dname} could not open it: {e}", urgent=True)
        browse(url, kind == "mail")
        return
    msg = render_detail(det)
    sugg = det.get("suggest", [])
    choices = [icon("globe", "blue") + "   Open in the browser"]
    choices += [icon("send", "gold") + f"   {esc(s['label'])}  " + span("→ a session", "dim", size="small") for s in sugg]
    choices += [icon("pencil", "green") + "   Something else…  " + span("→ a session, in my words", "dim", size="small")]
    pick = dmenu(choices, dname, message=msg, width="1100px", lines=len(choices))
    if pick is None:
        return
    if pick == 0:
        browse(det.get("url") or url, kind == "mail")
        return
    text = sugg[pick - 1]["text"] if pick <= len(sugg) else f"{det.get('title')}  {det.get('url') or url}\n"
    hand_over(d, det, text)


def hand_over(d, det, text):
    """Which session, then the words as they will be sent."""
    feed = load().get("deputies", {}).get(d["name"], {})
    sessions = [s for s in feed.get("sessions") or [] if s.get("running")]
    # free ones first: work given to one of those interrupts nothing
    sessions.sort(key=lambda s: (not s.get("free"), s.get("busy", False), s["id"] != "main"))
    labels = []
    for s in sessions:
        state = span("free", "green") if s.get("free") else (span("busy", "orange") if s.get("busy") else span("idle", "dim"))
        what = esc(s.get("title") or s.get("note") or "")
        labels.append(icon("terminal", "blue") + f"   <b>{esc(s['id'])}</b>   " + state + "   " + span(what, "dim", size="small"))
    pick = dmenu(labels, "to session", message=esc(det.get("title", "")), width="820px")
    if pick is None:
        return
    sid = sessions[pick]["id"]
    words = dmenu([], f"→ {sid}", message=span("Enter sends these words; edit them first if you like.", "dim"),
                  width="1000px", lines=0, filter_=" ".join(text.split()), markup=False, custom=True)
    if not words or not words.strip():
        return
    args = ["send"] + ([] if sid == "main" else ["-s", sid]) + [words.strip()]
    try:
        run_on(d, *args, timeout=30)
        notify(f"sent to {d['name']} {sid}")
    except Exception as e:
        notify(f"not sent to {sid}: {e}", urgent=True)


def act(info_json):
    # rofi waits for whatever this starts to let go of stdout, so the next
    # windows run in a process of their own and this one returns at once
    subprocess.Popen([os.path.realpath(__file__), "--detail", info_json], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


# -------------------------------------------------------------------- open
THEME = """
window { width: 1100px; y-offset: -40px; }
listview { lines: 8; spacing: 6px; }
element { padding: 8px 12px; children: [ element-text ]; }
element-text { font: "Noto Sans 11"; }
button { font: "FontAwesome 10"; }
textbox { font: "Noto Sans 9"; }
entry { placeholder: "Filter…"; }
"""


def open_menu(first_tab="jira"):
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
    os.execvp("rofi", ["rofi", "-show", f"{label[first_tab]} {n[first_tab]}", "-modi", modi, "-i",
                       "-p", FA["search"], "-theme-str", THEME])


if __name__ == "__main__":
    name = os.path.basename(sys.argv[0]).removesuffix(".py")
    if "--refresh" in sys.argv:
        refresh()
    elif len(sys.argv) > 2 and sys.argv[1] == "--detail":
        detail(json.loads(sys.argv[2]))
    elif name.startswith("glance-"):
        tab = name.removeprefix("glance-")
        if len(sys.argv) > 1 and os.environ.get("ROFI_RETV", "0") != "0":
            if os.environ.get("ROFI_INFO"):
                act(os.environ["ROFI_INFO"])
        else:
            list_tab(tab)
    else:
        open_menu(sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in TABS else "jira")
