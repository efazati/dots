#!/usr/bin/env python3
"""glance: what is waiting, from every Deputy, as a page of its own.

Super+Ctrl+i (bin/glance) opens it in a Chromium window of its own; the same
key closes it. This is the server behind that page, on 127.0.0.1 only:

  GET  /                 the page (glance/index.html)
  GET  /api/feed         every Deputy's `deputy glance`, from the cache
  GET  /api/sessions     every Deputy's sessions now, with what its own web page
                         shows of each (state, context, PR, spend)
  POST /api/refresh      ask them all again now
  GET  /api/sessions     every Deputy's sessions alone, asked fresh (half a
                         second): the page asks every few seconds
  GET  /api/show         one row in full (`deputy glance show`), markdown
                         already turned into HTML
  POST /api/send         hand a row to a session (`deputy send -s <id>`),
                         with files already uploaded
  POST /api/upload       a file for a session, kept by `deputy glance upload`
  POST /api/ask          a one-off on a text (`deputy glance ask`): no
                         session is taken
  POST /api/open         a link in the browser it is used in
  POST /api/close        close the window

Everything comes from Deputy, never from Jira, GitHub or Gmail directly: each
Deputy in glance/deputies is asked over ssh and answers for its own accounts.
No token for any of them lives on this machine.

It was a rofi menu first. rofi draws one font in rows of text, so a ticket's
description, its comments and a PR's checks could only be squeezed into a
message box, and a list with more than three facts a row read as a wall.

Every /api call must carry X-Glance-Token, a secret made at start and handed
to the window in the address's #fragment (which no request carries). A page
on any other site cannot set that header without a preflight, and nothing
here answers one, so it cannot make this server send work to a session.
"""
import base64, concurrent.futures, fcntl, fnmatch, html, http.server, json, os, re, secrets, shlex, socketserver
import shutil, subprocess, sys, threading, time, urllib.parse

HOME = os.path.expanduser("~")
HERE = os.path.dirname(os.path.realpath(__file__))
CACHE = os.path.join(HOME, ".cache", "glance")
FEED = os.path.join(CACHE, "feed.json")
TOKEN = os.path.join(CACHE, "token")
PORT = int(os.environ.get("GLANCE_PORT", "21950"))
# The Chromium this machine has under whatever name: arch has only google-chrome-stable.
CHROMIUM = next((b for b in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome")
                 if shutil.which(b)), "chromium")
SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6"]
EVERY = 180  # seconds between refreshes while the server runs
# ... and while a Deputy does not answer. The first round after a boot runs
# before the network has names, and used to leave an error up for 3 minutes.
RETRY = 20

try:
    import markdown
except ImportError:  # the page still works, as plain text
    markdown = None


# ---------------------------------------------------------------- deputies
def deputies():
    """name, ssh target, deputy user: ~/.config/glance/deputies when this
    machine has its own list, else the dots' one."""
    for path in (os.path.join(HOME, ".config", "glance", "deputies"), os.path.join(HERE, "deputies")):
        if os.path.exists(path):
            out = []
            for line in open(path):
                f = line.split("#")[0].split()
                if len(f) >= 3:
                    out.append({"name": f[0], "ssh": f[1], "user": f[2],
                                "web": f[3].rstrip("/") if len(f) > 3 else ""})
            return out
    return []


def by_name(name):
    return next((d for d in deputies() if d["name"] == name), None)


def run_on(d, *args, timeout=60, stdin=b""):
    """A deputy command on d's machine, stdin handed to it. ~/.local/bin is
    spelled out: a non-interactive ssh shell reads no rc file and has no
    ~/.local/bin."""
    remote = "~/.local/bin/deputy -u " + shlex.quote(d["user"]) + " " + " ".join(shlex.quote(a) for a in args)
    r = subprocess.run(SSH + [d["ssh"], remote], input=stdin, capture_output=True, timeout=timeout)
    out, err = r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    if r.returncode != 0:
        raise RuntimeError((err.strip() or out.strip() or "failed").splitlines()[-1][:300])
    return out


# ----------------------------------------------------------------- the feed
def hidden():
    """Sessions the menu leaves out: the social bots (linkedin, reddit, x),
    which only ever wait for a yes on their own tab. glance/hidden-sessions,
    or ~/.config/glance/hidden-sessions for this machine alone."""
    for path in (os.path.join(HOME, ".config", "glance", "hidden-sessions"), os.path.join(HERE, "hidden-sessions")):
        if os.path.exists(path):
            return {w for line in open(path) for w in line.split("#")[0].split()}
    return set()


# Claude Code wraps a paste in <pasted_content id="…"> … </pasted_content>:
# its bookkeeping, not anything that was written.
PASTE = re.compile(r'</?pasted_content[^>]*>\n?')


def unhidden(list_):
    h = hidden()
    out = [x for x in list_ or [] if not any(fnmatch.fnmatchcase(x.get("id", ""), p) for p in h)]
    for x in out:
        if x.get("last"):
            x["last"] = PASTE.sub("", x["last"]).strip()
    return out


def load():
    try:
        feed = json.load(open(FEED))
    except Exception:
        return {}
    for f in feed.get("deputies", {}).values():
        f["sessions"] = unhidden(f.get("sessions"))
    return feed


def refresh():
    os.makedirs(CACHE, exist_ok=True)
    lock = open(os.path.join(CACHE, "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fcntl.flock(lock, fcntl.LOCK_EX)  # one is under way: wait for it, then use its answer
        return
    old = load().get("deputies", {})
    feed = {"at": time.time(), "deputies": {}}

    def one(d):
        try:
            f = json.loads(run_on(d, "glance"))
            # a source that refused (GitHub's rate limit) keeps its last rows
            for k in f.get("errors") or {}:
                k = k.split(":")[0]
                if len(f.get(k) or []) < len((old.get(d["name"]) or {}).get(k) or []):
                    f[k] = old[d["name"]][k]
            return d["name"], f
        except Exception as e:
            # keep what that Deputy said last rather than blank its rows
            prev = dict(old.get(d["name"], {}))
            prev["unreachable"] = str(e)[:300]
            return d["name"], prev

    with concurrent.futures.ThreadPoolExecutor() as ex:
        for name, f in ex.map(one, deputies()):
            feed["deputies"][name] = f
    tmp = FEED + ".tmp"
    with open(tmp, "w") as f:
        json.dump(feed, f, ensure_ascii=False)
    os.replace(tmp, FEED)


def refresher():
    while True:
        try:
            refresh()
        except Exception as e:
            print("refresh:", e, file=sys.stderr)
        down = any(f.get("unreachable") for f in load().get("deputies", {}).values())
        time.sleep(RETRY if down else EVERY)


# ------------------------------------------------------------------ a row
def md(text):
    """Markdown to HTML with raw HTML switched off rather than escaped first:
    what comes back from a ticket or a PR is other people's writing, and
    markdown passes HTML straight through; escaping before it would show a
    `<` in a code span as &lt;, since markdown escapes code again."""
    if markdown is None:
        t = html.escape(text or "", quote=False)
        return "<p>" + t.replace("\n\n", "</p><p>").replace("\n", "<br>") + "</p>"
    m = markdown.Markdown(extensions=["fenced_code", "sane_lists", "nl2br", "tables"])
    m.preprocessors.deregister("html_block")
    m.inlinePatterns.deregister("html")
    # "#5061 is merged" at the start of a line is a PR, not a heading
    out = m.convert(re.sub(r"(?m)^( {0,3})#(?=\d)", r"\1\\#", text or ""))
    # links only to the web: javascript: and the like are text
    out = re.sub(r'href="(?!https?://)[^"]*"', 'href="#"', out)
    # each block finds its own direction: a Persian paragraph right to left,
    # an English one left to right, in the same ticket
    return re.sub(r"<(p|li|h[1-6]|ul|ol|pre|table|blockquote)>", r'<\1 dir="auto">', out)


def plain(text):
    """A mail body: not markdown, only paragraphs and the links in it."""
    t = html.escape(text or "", quote=False).strip()
    t = re.sub(r"\n{3,}", "\n\n", t)
    t = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', t)
    return "".join(f'<p dir="auto">{p.replace(chr(10), "<br>")}</p>' for p in t.split("\n\n"))


def show(q):
    d = by_name(q.get("d", ""))
    if d is None:
        raise RuntimeError("no Deputy named " + q.get("d", ""))
    kind = q.get("kind", "")
    args = {"jira": ["jira", q.get("a", "")], "pr": ["pr", q.get("a", "")], "issue": ["issue", q.get("a", "")],
            "mail": ["mail", q.get("a", ""), q.get("b", "")], "session": ["session", q.get("a", "")]}.get(kind)
    if not args:
        raise RuntimeError("cannot show a " + kind)
    det = json.loads(run_on(d, "glance", "show", *args, timeout=45))
    det["body_html"] = plain(det.get("body")) if kind == "mail" else md(det.get("body"))
    for c in det.get("comments") or []:
        c["body_html"] = md(c.get("body"))
    for t in det.get("turns") or []:
        t["text"] = PASTE.sub("", t.get("text") or "").strip()
        t["html"] = md(t.get("text")) if t.get("text") and not t.get("compacted") else ""
    return det


def web(d, *paths, timeout=15, body=None):
    """What d's own web page is given, one body per path, asked for on d's
    machine: the page's token is read there and handed to curl on stdin, so it
    is neither on a command line nor on this machine. The page already knows
    what each session is doing, how full it is, its PR and its spend; working
    that out a second time in `deputy glance` would only drift from it."""
    token = "~/.local/share/deputy/users/" + shlex.quote(d["user"]) + "/state/web.token"
    post = "" if body is None else "-H 'Content-Type: application/json' --data-binary " + shlex.quote(json.dumps(body)) + " "
    remote = ("printf 'cookie = \"deputy_web=%s\"\\n' \"$(cat " + token + ")\" | curl -sf -m 60 -H 'X-Deputy: 1' --config - " + post
              + " ".join(shlex.quote(d["web"] + p) for p in paths))
    r = subprocess.run(SSH + [d["ssh"], remote], capture_output=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError("its page did not answer (curl %d)" % r.returncode)
    return r.stdout


# The spend is points of the plan and moves slowly, and /api/vitals reads the
# whole machine: once a minute is plenty beside a list asked every 5 s.
SPEND_EVERY = 60
spend_kept = {}


def vitals(d):
    """What the foot of Deputy's page shows (weather, cost, CPU, memory, the
    plan, the hours worked) and each session's share of the plan, as one read."""
    at, got = spend_kept.get(d["name"], (0, None))
    if got is None or time.time() - at > SPEND_EVERY:
        v = json.loads(web(d, "/api/vitals"))
        w, l = v.get("weather") or {}, v.get("life") or {}
        got = {"spend": {x["id"]: {"win": x.get("conv_window") or 0, "week": x.get("week") or x.get("conv_week") or 0,
                                   "hot": bool(x.get("hot"))} for x in v.get("spend") or [] if x.get("mine")},
               "foot": {k: v.get(k) for k in ("cost_today", "cost_known", "week", "week_known", "session", "session_known",
                                              "week_reset", "session_reset", "cpu", "mem_used", "mem_total", "account_plan")}
                       | {"weather": {k: w.get(k) for k in ("temp", "feels", "condition", "place", "min", "max", "rain")} if w else None,
                          "life": {k: l.get(k) for k in ("all", "total", "own", "remote", "remote_name", "max", "warn")} if l.get("max") else None}}
        spend_kept[d["name"]] = (time.time(), got)
    return got


def spend(d):
    return vitals(d)["spend"]


# what a row and its card draw; the rest of the page's answer stays behind
PAGE = ("state", "step", "since", "summary", "doing", "context", "model", "fresh", "queued", "work",
        "agent_count", "agent_tokens", "autopilot", "tasks")


def detailed(d, rows):
    """The sessions with what the web page shows of each. Any part that fails
    is left out: the list itself never waits on it."""
    if not d["web"]:
        return rows
    with concurrent.futures.ThreadPoolExecutor() as ex:
        st, sp = ex.submit(web, d, "/api/state"), ex.submit(spend, d)
        try:
            st = json.loads(st.result())
        except Exception as e:
            print("page of", d["name"] + ":", e, file=sys.stderr)
            st = {}
        try:
            sp = sp.result()
        except Exception as e:
            print("spend of", d["name"] + ":", e, file=sys.stderr)
            sp = {}
    by = {x.get("id"): x for x in st.get("sessions") or []}
    for x in rows:
        p = by.get(x["id"]) or {}
        x["url"] = d["web"] + "/chats/" + urllib.parse.quote(x["id"])
        x["page"] = {k: p[k] for k in PAGE if p.get(k)}
        bg = p.get("background") or {}
        if bg:
            x["page"]["background"] = {"shells": bg.get("shells", 0), "agents": bg.get("agents", 0), "tokens": bg.get("tokens", 0),
                "tasks": [{k: t.get(k) for k in ("kind", "title", "started", "tokens", "doing")} | {"title": (t.get("title") or t.get("command") or "")[:120]}
                          for t in bg.get("tasks") or []]}
        x["asks"] = [{"id": c.get("id", ""), "q": c.get("question", ""), "options": c.get("options") or []}
                     for c in st.get("choices") or [] if c.get("session") == x["id"]]
        x["approvals"] = sum(1 for a in st.get("approvals") or [] if a.get("session") == x["id"])
        x["spend"] = sp.get(x["id"])
        if x["id"] == "main":
            x["name"] = (st.get("assistant") or {}).get("name") or ""
    return rows


faces = {}


def face(d):
    """The assistant's own picture, for main's row, as a data: address (an
    <img> cannot carry this server's token). Asked once per run."""
    if d["name"] not in faces:
        b = web(d, "/assistant-photo")
        kind = "image/png" if b[:4] == b"\x89PNG" else "image/webp" if b[8:12] == b"WEBP" else "image/jpeg"
        faces[d["name"]] = "data:" + kind + ";base64," + base64.b64encode(b).decode()
    return {"face": faces[d["name"]]}


def sessions():
    def one(d):
        try:
            return d["name"], detailed(d, unhidden(json.loads(run_on(d, "glance", "sessions", timeout=15))))
        except Exception as e:
            return d["name"], {"error": str(e)[:300]}
    with concurrent.futures.ThreadPoolExecutor() as ex:
        return dict(ex.map(one, deputies()))


# Deputy's web page adds the same line under a message with files: the
# session reads the paths after it.
ATTACHED = "\n\nAttached, saved locally:\n"


def send(body):
    d = by_name(body.get("d", ""))
    sid, text = body.get("session", ""), (body.get("text") or "").strip()
    files = [f for f in body.get("files") or [] if isinstance(f, str) and f.startswith("/")]
    if d is None or not sid or not (text or files):
        raise RuntimeError("a Deputy, a session and some words, please")
    if files:
        text = (text or "I've attached a file.") + ATTACHED + "\n".join(files)
    run_on(d, "send", *([] if sid == "main" else ["-s", sid]), text, timeout=30)
    return {"sent": True, "to": f"{d['name']} {sid}"}


def ask(body):
    """One of `deputy glance ask`'s actions on a text, on the Deputy named."""
    d = by_name(body.get("d", "")) or (deputies() or [None])[0]
    if d is None:
        raise RuntimeError("no Deputy to ask")
    action, text = body.get("action", ""), body.get("text") or ""
    args = ["glance", "ask", action] + ([body.get("instruction", "")] if action == "custom" else [])
    return {"answer": run_on(d, *args, timeout=200, stdin=text.encode()).strip(), "by": d["name"]}


def upload(d_name, name, data):
    d = by_name(d_name)
    if d is None:
        raise RuntimeError("no Deputy named " + d_name)
    return {"path": run_on(d, "glance", "upload", name, timeout=120, stdin=data).strip(), "name": name}


def open_url(body):
    url = body.get("url", "")
    if not re.match(r"^https?://", url):
        raise RuntimeError("not a web address")
    # mail in Firefox, the rest in Chromium: the browsers they are used in
    browser = "firefox" if body.get("mail") or url.startswith("https://mail.google.com/") else CHROMIUM
    subprocess.Popen([browser, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {"opened": url}


def close_window():
    subprocess.run(["i3-msg", '[class="^glance$"] kill'], capture_output=True)
    return {"closed": True}


# ----------------------------------------------------------------- serving
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def reply(self, code, body, kind="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        if self.headers.get("X-Glance-Token") != SECRET:
            self.reply(403, {"error": "no token"})
            return False
        return True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.path == "/":
            return self.reply(200, open(os.path.join(HERE, "index.html"), "rb").read(), "text/html; charset=utf-8")
        if not self.allowed():
            return
        try:
            if u.path == "/api/feed":
                feed = load()
                if time.time() - feed.get("at", 0) > 60:
                    threading.Thread(target=refresh, daemon=True).start()
                return self.reply(200, feed)
            if u.path == "/api/sessions":
                return self.reply(200, sessions())
            if u.path == "/api/vitals":
                d = by_name(q.get("d", ""))
                return self.reply(200, vitals(d)["foot"] if d and d["web"] else {})
            if u.path == "/api/face":
                d = by_name(q.get("d", ""))
                return self.reply(200, face(d) if d and d["web"] else {})
            if u.path == "/api/show":
                return self.reply(200, show(q))
        except Exception as e:
            return self.reply(502, {"error": str(e)})
        self.reply(404, {"error": "no such thing"})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        if not self.allowed():
            return
        n = int(self.headers.get("Content-Length") or 0)
        try:
            if u.path == "/api/upload":
                # the file itself is the body; which Deputy and its name ride
                # in the query
                q = dict(urllib.parse.parse_qsl(u.query))
                return self.reply(200, upload(q.get("d", ""), q.get("name", "file"), self.rfile.read(n)))
            body = json.loads(self.rfile.read(n) or b"{}")
            if u.path == "/api/ask":
                return self.reply(200, ask(body))
            if u.path == "/api/refresh":
                refresh()
                return self.reply(200, load())
            if u.path in ("/api/choose", "/api/replies"):
                # a question's button pressed, as on the page; or the ready
                # replies to Deputy's last message, the page's own suggestions
                d = by_name(body.get("d", ""))
                if not d or not d["web"]:
                    raise RuntimeError("no web page for " + body.get("d", ""))
                if u.path == "/api/choose":
                    web(d, "/api/choose", body={"id": body.get("id", ""), "option": int(body.get("option", 0))})
                    return self.reply(200, {"chosen": True})
                return self.reply(200, json.loads(web(d, "/api/typing/replies", timeout=70,
                                                      body={"deputy": body.get("deputy", ""), "hist": body.get("hist") or []}) or b"{}"))
            if u.path == "/api/send":
                return self.reply(200, send(body))
            if u.path == "/api/open":
                return self.reply(200, open_url(body))
            if u.path == "/api/close":
                return self.reply(200, close_window())
        except Exception as e:
            return self.reply(502, {"error": str(e)})
        self.reply(404, {"error": "no such thing"})


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    os.makedirs(CACHE, exist_ok=True)
    SECRET = secrets.token_urlsafe(24)
    fd = os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    os.write(fd, SECRET.encode())
    os.close(fd)
    threading.Thread(target=refresher, daemon=True).start()
    Server(("127.0.0.1", PORT), Handler).serve_forever()
