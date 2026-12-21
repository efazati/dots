#!/usr/bin/env python3
"""glance's opener: a link from the glance window, opened in the browser in use.

glance/ext (loaded into the glance window by bin/glance) hands every link Deputy's
page opens in a new tab here, as POST /open with the address as the body, and
closes the tab. Mail opens in Firefox and the rest in Chromium, the browsers
they are used in (the rule glance's own page had).

On 127.0.0.1 only. A request must carry X-Glance-Open: a page on any other site
cannot set that header without a preflight, which nothing here answers, so the
worst a stranger could do is nothing. GLANCE_OPEN_DRY=1 prints instead of opening.
"""
import http.server, os, re, shutil, subprocess, sys

PORT = int(os.environ.get("GLANCE_OPEN_PORT", "21950"))
DRY = os.environ.get("GLANCE_OPEN_DRY") == "1"
# The Chromium this machine has under whatever name: arch has only google-chrome-stable.
CHROMIUM = next((b for b in ("chromium", "chromium-browser", "google-chrome-stable", "google-chrome") if shutil.which(b)), "chromium")


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.path != "/open" or not self.headers.get("X-Glance-Open"):
            self.send_response(403); self.end_headers(); return
        url = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 8192)).decode("utf-8", "replace").strip()
        if not re.match(r"^https?://\S+$", url):
            self.send_response(400); self.end_headers(); return
        browser = "firefox" if url.startswith("https://mail.google.com/") else CHROMIUM
        if DRY:
            print(browser, url, flush=True)
        else:
            subprocess.Popen([browser, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        self.send_response(204); self.end_headers()


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
