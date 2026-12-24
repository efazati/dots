"""The foot of the notifications panel: today at a glance.

  the next meeting, with a Join button when it has a call, and the rest of
  today's calendar, from Deputy's /api/deck/calendar (the deck's own feed)
  the weather in Tullamore now, and the next hours with their chance of rain
  the clocks of polybar's bottom bar, Dublin first, day or night at a look

Everything shows from its cache at once and is fetched again on a thread
when old, so the panel never waits on the net.
"""
import datetime, json, os, subprocess, threading, time, urllib.request
from zoneinfo import ZoneInfo
import gi
gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk, Pango
from side import label

DOTS = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
CACHE = os.path.expanduser("~/.cache")
LOCAL = datetime.datetime.now().astimezone().tzinfo

CSS = b"""
.foot { padding: 4px 0 4px 0; }
.clock { margin: 2px 14px 10px 14px; }
.clock-time { color: #F2F4F8; font-size: 30pt; font-weight: 300; font-feature-settings: "tnum"; }
.clock-date { color: #E6E9EF; font-weight: bold; }
.clock-sub { color: #8B93A1; font-size: 9pt; }
.sect { color: #8B93A1; font-size: 8pt; font-weight: bold; letter-spacing: 1px; margin: 4px 14px 6px 14px; }

.next { background-image: linear-gradient(135deg, #24304a, #1C1F26 70%); border: 1px solid #34466b;
        border-radius: 12px; padding: 12px 14px; margin: 0 12px 8px 12px; }
.next.now { background-image: linear-gradient(135deg, #3a2a20, #1C1F26 70%); border-color: #8a5a3a; }
.next-when { color: #6CB6FF; font-size: 8pt; font-weight: bold; }
.next.now .next-when { color: #F5A65B; }
.next-title { color: #E6E9EF; font-weight: bold; font-size: 11pt; }
.next-time { color: #8B93A1; font-size: 9pt; }
.join { background: #6CB6FF; color: #0E1420; border: none; border-radius: 8px; padding: 2px 12px;
        font-weight: bold; box-shadow: none; text-shadow: none; }
.join:hover { background: #8CC8FF; }
.ev { margin: 0 14px 3px 14px; }
.ev-time { color: #8B93A1; font-size: 9pt; font-feature-settings: "tnum"; }
.ev-title { color: #B8BFCC; font-size: 9pt; }
.ev-dot { color: #6CB6FF; }
.chip { background: #232833; color: #B8BFCC; border-radius: 6px; padding: 1px 8px; font-size: 8pt; margin-right: 4px; }

.wx { border-radius: 12px; padding: 12px 14px 10px 14px; margin: 0 12px 8px 12px; border: 1px solid #2E333D;
      background-image: linear-gradient(160deg, #223047, #1C1F26 75%); }
.wx.night { background-image: linear-gradient(160deg, #1f2137, #1C1F26 75%); }
.wx.wet { background-image: linear-gradient(160deg, #1d3343, #1C1F26 75%); }
.wx-temp { color: #F2F4F8; font-size: 26pt; font-weight: 300; }
.wx-what { color: #E6E9EF; font-weight: bold; }
.wx-sub { color: #8B93A1; font-size: 9pt; }
.wx-rain { color: #6CB6FF; font-size: 9pt; margin-top: 6px; }
.hr { color: #8B93A1; font-size: 8pt; font-feature-settings: "tnum"; }
.hr-t { color: #E6E9EF; font-size: 9pt; }
.hr-p { color: #6CB6FF; font-size: 7pt; }
.hr-p.dry { color: #4a5160; }

.tz { border-radius: 10px; padding: 7px 0 6px 0; margin: 0 3px; border: 1px solid #2E333D; }
.tz.day { background-image: linear-gradient(180deg, #2f2a1c, #1C1F26); }
.tz.night { background-image: linear-gradient(180deg, #1e2135, #1C1F26); }
.tz.here { border-color: #F0C674; }
.tz-city { color: #8B93A1; font-size: 7pt; font-weight: bold; letter-spacing: 1px; }
.tz-time { color: #F2F4F8; font-size: 12pt; font-weight: bold; font-feature-settings: "tnum"; }
.tz-sub { color: #6b7385; font-size: 7pt; }
.tz-row { margin: 0 9px 10px 9px; }
"""

# ---------------------------------------------------------------- calendar

def deputy():
    """The first Deputy in glance's list: its web address and ssh target."""
    for path in (os.path.expanduser("~/.config/glance/deputies"), os.path.join(DOTS, "glance/deputies")):
        try:
            for line in open(path):
                f = line.split()
                if len(f) >= 4 and not line.lstrip().startswith("#"):
                    return f[3], f[1], f[2]
        except FileNotFoundError:
            pass
    return None


def token(ssh, user):
    """The page's token, read once over ssh like bin/glance does, and kept
    (only this user can read it) so a panel does not ssh every time."""
    path = os.path.join(CACHE, "deputy-web.token")
    try:
        if time.time() - os.path.getmtime(path) < 20 * 86400:
            return open(path).read().strip()
    except FileNotFoundError:
        pass
    t = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", ssh,
                        f"cat ~/.local/share/deputy/users/{user}/state/web.token"],
                       capture_output=True, text=True, timeout=15).stdout.strip()
    if t:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.write(fd, t.encode())
        os.close(fd)
    return t


def fetch_calendar():
    d = deputy()
    if not d:
        return None
    web, ssh, user = d
    t = token(ssh, user)
    if not t:
        return None
    req = urllib.request.Request(web.rstrip("/") + "/api/deck/calendar", headers={"Cookie": f"deputy_web={t}"})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return json.load(r)["events"]
    except urllib.error.HTTPError as e:
        if e.code == 401:  # a new token on the Deputy: read it again next time
            os.remove(os.path.join(CACHE, "deputy-web.token"))
        raise


def parse(ts):
    return datetime.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(LOCAL)


# ---------------------------------------------------------------- weather

LAT, LON = 53.27, -7.49  # Tullamore, by its town centre
WEATHER = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
           "&current=temperature_2m,apparent_temperature,weather_code,wind_speed_10m,is_day"
           "&hourly=temperature_2m,weather_code,precipitation_probability,precipitation,is_day"
           "&daily=temperature_2m_max,temperature_2m_min"
           "&timezone=Europe%%2FDublin&forecast_days=2" % (LAT, LON))


def wx_icon(code, day):
    # WMO weather codes, as Open-Meteo gives them
    if code == 0:
        return "weather-clear-symbolic" if day else "weather-clear-night-symbolic"
    if code in (1, 2):
        return "weather-few-clouds-symbolic" if day else "weather-few-clouds-night-symbolic"
    if code == 3:
        return "weather-overcast-symbolic"
    if code in (45, 48):
        return "weather-fog-symbolic"
    if code in (51, 53, 55, 56, 57, 80):
        return "weather-showers-scattered-symbolic"
    if code in (61, 63, 65, 66, 67, 81, 82):
        return "weather-showers-symbolic"
    if code in (71, 73, 75, 77, 85, 86):
        return "weather-snow-symbolic"
    if code in (95, 96, 99):
        return "weather-storm-symbolic"
    return "weather-overcast-symbolic"


WX_WORDS = {0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
            51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 61: "Light rain", 63: "Rain",
            65: "Heavy rain", 71: "Light snow", 73: "Snow", 75: "Heavy snow", 80: "Showers",
            81: "Showers", 82: "Heavy showers", 95: "Thunderstorm"}


def rain_line(w):
    """When it rains next today, from the hourly chances: what a look at the
    sky cannot tell."""
    now = datetime.datetime.now().strftime("%Y-%m-%dT%H:00")
    today = now[:10]
    h = w["hourly"]
    hours = [(t, p, mm) for t, p, mm in zip(h["time"], h["precipitation_probability"], h["precipitation"])
             if t >= now and t[:10] == today]
    wet = [(t, p) for t, p, mm in hours if (p or 0) >= 50 or (mm or 0) >= 0.3]
    if not wet:
        rest = max([p or 0 for _, p, _ in hours] or [0])
        return f"Dry for the rest of today · {rest}% at most"
    first = wet[0][0][11:16]
    dry = next((t for t, p, mm in hours if t > wet[0][0] and (p or 0) < 30 and (mm or 0) < 0.1), None)
    when = "Rain now" if wet[0][0] == now else f"Rain from {first}"
    till = f" till {dry[11:16]}" if dry else ", on and off all day"
    return f"{when}{till} · {max(p for _, p in wet)}%"


# ---------------------------------------------------------------- clocks

# polybar/scripts/time.sh's zones, Dublin first since this is the whole day
ZONES = [("DUBLIN", "Europe/Dublin"), ("LA", "America/Los_Angeles"), ("NEW YORK", "America/New_York"),
         ("TEHRAN", "Asia/Tehran"), ("MUSCAT", "Asia/Muscat")]


def cached(name, fresh, fetch, show):
    """Show the cache at once; when it is older than fresh seconds, fetch on
    a thread and show again. show runs on the GTK thread."""
    path = os.path.join(CACHE, name)
    data = None
    try:
        data = json.load(open(path))
        show(data["v"])
        if time.time() - data["at"] < fresh:
            return
    except (FileNotFoundError, ValueError, KeyError):
        pass

    def get():
        try:
            v = fetch()
        except Exception:
            v = None
        if v is None:
            if data is None:
                GLib.idle_add(show, None)
            return
        with open(path + ".tmp", "w") as f:
            json.dump({"at": time.time(), "v": v}, f)
        os.replace(path + ".tmp", path)
        GLib.idle_add(show, v)
    threading.Thread(target=get, daemon=True).start()


def clear(box):
    for c in box.get_children():
        c.destroy()


class Today(Gtk.Box):
    def __init__(self):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.get_style_context().add_class("foot")
        self.events = []
        self.agenda = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.wx = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.wx.get_style_context().add_class("wx")
        self.pack_start(self.clock(), False, False, 0)
        self.pack_start(self.agenda, False, False, 0)
        self.pack_start(self.wx, False, False, 0)
        self.pack_start(self.clocks(), False, False, 0)
        cached("panel-calendar.json", 5 * 60, fetch_calendar, self.show_events)
        cached("panel-weather.json", 20 * 60, lambda: json.load(urllib.request.urlopen(WEATHER, timeout=8)),
               self.show_weather)
        GLib.timeout_add_seconds(10, self.tick)

    # -- agenda

    def show_events(self, evs):
        if evs is not None:
            self.events = evs
        self.draw_agenda()
        return False

    def draw_agenda(self):
        clear(self.agenda)
        now = datetime.datetime.now(LOCAL)
        today = now.date()
        allday, timed = [], []
        for e in self.events:
            s, end = parse(e["start"]), parse(e["end"]) if e.get("end") else None
            if e.get("all_day"):
                # the end of an all-day event is the next midnight, not its last day
                if s.date() <= today and (end is None or end.date() > today):
                    allday.append(e)
            elif s.date() == today and (end or s) > now:
                timed.append((s, end, e))
        nxt = next(((s, end, e) for s, end, e in timed if e.get("meeting")), None)
        if not (allday or timed):
            return
        self.agenda.pack_start(label("TODAY", "sect", wrap=False), False, False, 0)
        if nxt:
            s, end, e = nxt
            card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            card.get_style_context().add_class("next")
            mins = int((s - now).total_seconds() // 60)
            if mins <= 0:
                card.get_style_context().add_class("now")
                left = int(((end or s) - now).total_seconds() // 60)
                when = f"NOW · ENDS IN {left} MIN"
            elif mins < 60:
                when = f"IN {mins} MIN"
            else:
                when = f"IN {mins // 60}H {mins % 60:02d}M"
            top = Gtk.Box()
            top.pack_start(label(when, "next-when", wrap=False), True, True, 0)
            if e.get("call"):
                join = Gtk.Button(label="Join")
                join.get_style_context().add_class("join")
                join.connect("clicked", lambda *_: (subprocess.Popen(["xdg-open", e["call"]]),
                                                    Gtk.main_quit()))
                top.pack_end(join, False, False, 0)
            card.pack_start(top, False, False, 0)
            card.pack_start(label(e["title"], "next-title", 2), False, False, 0)
            span = s.strftime("%H:%M") + (f" – {end:%H:%M}" if end else "")
            if e.get("guests"):
                span += f" · {e['guests']} guests"
            card.pack_start(label(span, "next-time", wrap=False), False, False, 0)
            self.agenda.pack_start(card, False, False, 0)
        rest = [t for t in timed if not nxt or t[2] is not nxt[2]][:4]
        for s, end, e in rest:
            row = Gtk.Box(spacing=8)
            row.get_style_context().add_class("ev")
            row.pack_start(label(s.strftime("%H:%M"), "ev-time", wrap=False), False, False, 0)
            dot = label("●" if e.get("meeting") else "○", "ev-dot", wrap=False)
            row.pack_start(dot, False, False, 0)
            row.pack_start(label(e["title"], "ev-title", wrap=False), True, True, 0)
            self.agenda.pack_start(row, False, False, 0)
        if allday:
            chips = Gtk.Box(spacing=0)
            chips.set_margin_start(14)
            chips.set_margin_end(14)
            chips.set_margin_top(4)
            for e in allday[:3]:
                chips.pack_start(label(e["title"].strip(), "chip", wrap=False), False, False, 0)
            self.agenda.pack_start(chips, False, False, 0)
        spacer = Gtk.Box()
        spacer.set_size_request(-1, 8)
        self.agenda.pack_start(spacer, False, False, 0)
        self.agenda.show_all()

    # -- weather

    def show_weather(self, w):
        clear(self.wx)
        if not w:
            self.wx.pack_start(label("Weather unavailable", "wx-sub", wrap=False), False, False, 0)
            self.wx.show_all()
            return False
        try:
            c, d, h = w["current"], w["daily"], w["hourly"]
            line = rain_line(w)
            ctx = self.wx.get_style_context()
            for k in ("night", "wet"):
                ctx.remove_class(k)
            if line.startswith("Rain"):
                ctx.add_class("wet")
            elif not c["is_day"]:
                ctx.add_class("night")
            top = Gtk.Box(spacing=12)
            img = Gtk.Image.new_from_icon_name(wx_icon(c["weather_code"], c["is_day"]), Gtk.IconSize.DIALOG)
            img.set_pixel_size(44)
            top.pack_start(img, False, False, 0)
            top.pack_start(label(f"{round(c['temperature_2m'])}°", "wx-temp", wrap=False), False, False, 0)
            right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            right.set_valign(Gtk.Align.CENTER)
            right.pack_start(label(WX_WORDS.get(c["weather_code"], "Cloudy"), "wx-what", wrap=False), False, False, 0)
            right.pack_start(label(f"Feels {round(c['apparent_temperature'])}° · "
                                   f"↓{round(d['temperature_2m_min'][0])}° ↑{round(d['temperature_2m_max'][0])}°",
                                   "wx-sub", wrap=False), False, False, 0)
            right.pack_start(label(f"Wind {round(c['wind_speed_10m'])} km/h · Tullamore", "wx-sub", wrap=False),
                             False, False, 0)
            top.pack_start(right, True, True, 0)
            self.wx.pack_start(top, False, False, 0)

            # the next six hours, every hour
            now = datetime.datetime.now().strftime("%Y-%m-%dT%H:00")
            i = next((k for k, t in enumerate(h["time"]) if t >= now), 0)
            strip = Gtk.Box(homogeneous=True)
            strip.set_margin_top(8)
            for k in range(i + 1, min(i + 7, len(h["time"]))):
                col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
                hr = label(h["time"][k][11:13], "hr", wrap=False)
                hr.set_xalign(0.5)
                col.pack_start(hr, False, False, 0)
                ic = Gtk.Image.new_from_icon_name(wx_icon(h["weather_code"][k], h["is_day"][k]), Gtk.IconSize.MENU)
                ic.set_pixel_size(18)
                col.pack_start(ic, False, False, 0)
                t = label(f"{round(h['temperature_2m'][k])}°", "hr-t", wrap=False)
                t.set_xalign(0.5)
                col.pack_start(t, False, False, 0)
                pp = h["precipitation_probability"][k] or 0
                p = label(f"{pp}%", "hr-p" + ("" if pp >= 30 else " dry"), wrap=False)
                p.set_xalign(0.5)
                col.pack_start(p, False, False, 0)
                strip.pack_start(col, True, True, 0)
            self.wx.pack_start(strip, False, False, 0)
            self.wx.pack_start(label(line, "wx-rain"), False, False, 0)
        except (KeyError, IndexError, TypeError):
            self.wx.pack_start(label("Weather unavailable", "wx-sub", wrap=False), False, False, 0)
        self.wx.show_all()
        return False

    # -- the time here, large: the bottom bar's clock is not in sight from
    # every monitor, and the tiles below are for the other places

    def clock(self):
        row = Gtk.Box(spacing=14)
        row.get_style_context().add_class("clock")
        self.clock_time = label("", "clock-time", wrap=False)
        row.pack_start(self.clock_time, False, False, 0)
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        col.set_valign(Gtk.Align.CENTER)
        self.clock_date = label("", "clock-date", wrap=False)
        self.clock_sub = label("", "clock-sub", wrap=False)
        col.pack_start(self.clock_date, False, False, 0)
        col.pack_start(self.clock_sub, False, False, 0)
        row.pack_start(col, True, True, 0)
        return row

    # -- clocks

    def clocks(self):
        row = Gtk.Box(homogeneous=True)
        row.get_style_context().add_class("tz-row")
        self.tz = []
        for city, zone in ZONES:
            tile = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
            tile.get_style_context().add_class("tz")
            if zone == "Europe/Dublin":
                tile.get_style_context().add_class("here")
            labels = []
            for cls in ("tz-city", "tz-time", "tz-sub"):
                l = label("", cls, wrap=False)
                l.set_xalign(0.5)
                tile.pack_start(l, False, False, 0)
                labels.append(l)
            labels[0].set_text(city)
            row.pack_start(tile, True, True, 0)
            self.tz.append((zone, tile, labels))
        self.tick()
        return row

    def tick(self):
        here = datetime.datetime.now(LOCAL)
        self.clock_time.set_text(here.strftime("%H:%M"))
        self.clock_date.set_text(here.strftime("%A"))
        self.clock_sub.set_text(here.strftime("%-d %B %Y") + f" · week {here.isocalendar()[1]}")
        for zone, tile, (_, t, sub) in self.tz:
            now = datetime.datetime.now(ZoneInfo(zone))
            day = 7 <= now.hour < 20
            ctx = tile.get_style_context()
            ctx.remove_class("night" if day else "day")
            ctx.add_class("day" if day else "night")
            t.set_text(now.strftime("%H:%M"))
            off = (now.utcoffset() - here.utcoffset()).total_seconds() / 3600
            offs = "" if off == 0 else (f"{off:+.1f}".rstrip("0").rstrip(".") + "h")
            wd = now.strftime("%a") if now.date() != here.date() else ""
            sub.set_text(("☀ " if day else "☾ ") + " ".join(x for x in (offs, wd) if x))
        if self.events and here.minute != getattr(self, "minute", None):
            self.minute = here.minute
            self.draw_agenda()  # the countdown moves on, once a minute
        return True
