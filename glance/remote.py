"""glance, the half that runs on deputy-blade: Jira and mail, read through
Deputy's own MCP servers (`deputy mcp jira|gmail`), printed as one JSON.

rofi/glance.py sends this file over ssh (`ssh deputy-blade python3 -`) rather
than having it installed there: the tokens for Jira and both Gmail accounts
live in Deputy and nowhere else, and this way they stay there. Only titles,
senders and ids come back to the laptop.

The MCP tools answer in text meant for a model to read, so this parses that
text. If its layout changes, a list comes back empty and the menu says so;
it never shows half-parsed rows."""
import datetime, json, re, subprocess, sys

DEPUTY = "/home/deputy/.local/bin/deputy"
USER = "efazati"
JIRA = "https://donedeploy.atlassian.net/browse/"
MAILBOXES = [("work", "mohammad@donedeploy.com"), ("personal", "mohammad@efazati.org")]


def call(server, tool, args):
    p = subprocess.Popen([DEPUTY, "mcp", server, "-u", USER, "-actor", "glance"],
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    def send(m):
        p.stdin.write(json.dumps(m) + "\n"); p.stdin.flush()
    def recv():
        while True:
            line = p.stdout.readline()
            if not line:
                raise RuntimeError(server + " closed")
            m = json.loads(line)
            if "id" in m:
                return m
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "glance", "version": "1"}}})
        recv()
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": tool, "arguments": args}})
        r = recv()
        if "error" in r or r.get("result", {}).get("isError"):
            raise RuntimeError(json.dumps(r)[:300])
        return "".join(c.get("text", "") for c in r["result"]["content"])
    finally:
        p.kill()


def jira(jql, n):
    # EAS-5682     To Do       summary…
    #              Mohammad Efazati, updated 15 Dec
    out, cur = [], None
    for line in call("jira", "search_issues", {"jql": jql, "max": n}).splitlines():
        m = re.match(r"^([A-Z][A-Z0-9]+-\d+)\s+(.+?)\s{2,}(.*)$", line)
        if m:
            # the tool cuts long titles by bytes, leaving half a Persian letter
            cur = {"key": m[1], "status": m[2], "title": m[3].replace("\ufffd", "").strip(), "url": JIRA + m[1], "who": "", "when": ""}
            out.append(cur)
        elif cur and line.startswith(" ") and "updated" in line:
            who, _, when = line.strip().rpartition(", updated ")
            cur["who"], cur["when"] = who, when
    return out


def day_of(header, today):
    # "Today · Thu 17 Dec", "Yesterday · Wed 16 Dec", "Mon 14 Dec"
    part = header.split("·")[-1].strip()
    try:
        d = datetime.datetime.strptime(part + f" {today.year}", "%a %d %b %Y").date()
    except ValueError:
        return None
    return d.replace(year=today.year - 1) if d > today else d


def mail(account, email, n):
    # Today · Thu 17 Dec
    # • 20:40  Google — Updates to …      (• = unread)
    #     snippet
    #     id:1a285bc320a474cd
    out, day, cur = [], None, None
    today = datetime.date.today()
    text = call("gmail", "list_messages", {"account": account, "max": n, "query": "in:inbox"})
    for line in text.splitlines():
        if line and not line.startswith((" ", "•")):
            day = day_of(line, today) or day
            continue
        m = re.match(r"^(•| ) (\d\d:\d\d)\s+(.*?) — (.*)$", line)
        if m:
            cur = {"unread": m[1] == "•", "time": m[2], "from": m[3], "title": m[4],
                   "at": f"{day or today}T{m[2]}", "account": email, "snippet": ""}
            out.append(cur)
        elif cur and line.strip().startswith("id:"):
            cur["id"] = line.strip()[3:]
            cur["url"] = f"https://mail.google.com/mail/u/{email}/#all/{cur['id']}"
        elif cur and not cur["snippet"] and line.startswith("    "):
            cur["snippet"] = line.strip()
    return out


def safely(f, *a):
    try:
        return f(*a), None
    except Exception as e:
        return [], str(e)[:200]


res, errs = {}, {}
res["jira"], errs["jira"] = safely(jira, "assignee = currentUser() AND statusCategory != Done ORDER BY updated DESC", 30)
res["activity"], errs["activity"] = safely(jira, "(reporter = currentUser() OR watcher = currentUser() OR assignee = currentUser()) AND updated >= -3d ORDER BY updated DESC", 30)
res["mail"] = []
for acc, email in MAILBOXES:
    got, err = safely(mail, acc, email, 15)
    res["mail"] += got
    if err:
        errs["mail:" + acc] = err
res["mail"].sort(key=lambda m: m["at"], reverse=True)
res["errors"] = {k: v for k, v in errs.items() if v}
json.dump(res, sys.stdout, ensure_ascii=False)
