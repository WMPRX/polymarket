"""Web paneli (yalnizca standart kutuphane). Tek sifre, imzali cerez. Bot ile yalnizca veritabani uzerinden konusur."""
import hashlib, hmac, json, os, pathlib, secrets, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse
from .engine import SCHEMA
from .status import checks, connect, healthy, meta, report_text, summary

STATIC = pathlib.Path(__file__).with_name("static")
FILES = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"), "/app.css": ("app.css", "text/css"), "/icon.svg": ("icon.svg", "image/svg+xml")}
DAYS = 30

def secret_file(path, make):
    """Yoksa 0600 izinle olusturur."""
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f: f.write(make() + "\n")
    except FileExistsError: pass
    return pathlib.Path(path).read_text().strip()

class Panel:
    def __init__(self, db, fixtures=True):
        self.db = db; d = pathlib.Path(db).parent; d.mkdir(parents=True, exist_ok=True)
        self.password = os.environ.get("PANEL_SIFRE") or secret_file(d / "panel-sifresi.txt", lambda: "-".join(secrets.token_hex(2) for _ in range(4)))
        # sifre degisince eski oturumlar da gecersiz olur
        self.key = hashlib.sha256((secret_file(d / ".panel-anahtar", lambda: secrets.token_hex(32)) + self.password).encode()).digest()
        c = connect(db); c.execute("pragma journal_mode=wal"); c.executescript(SCHEMA); c.commit(); c.close()
        self.fails, self.lock, self.up, self.counts, self.check_lock = {}, threading.Lock(), dict(ts=0, matches=[], error=None), (0, 0, 0), threading.Lock()
        if fixtures: threading.Thread(target=self._fixtures, daemon=True).start()

    def _fixtures(self):
        from .live import iso
        from .sources import LEAGUES, pm_events
        while True:
            now = time.time()
            try:
                r = [dict(id=p["pm_id"], league=l, home=p["home"], away=p["away"], ko=p["ko"]) for l in LEAGUES for p in pm_events(l, False, iso(now - 600), iso(now + 7 * 86400))]
                self.up = dict(ts=now, matches=sorted(r, key=lambda x: x["ko"]), error=None); wait = 1800
            except Exception as x: self.up = {**self.up, "error": repr(x)[:120]}; wait = 120
            time.sleep(wait)

    # ---- oturum ----
    def token(self, now=None):
        e = str(int((now or time.time()) + DAYS * 86400)); return e + "." + hmac.new(self.key, e.encode(), "sha256").hexdigest()
    def valid(self, tok):
        e, _, sig = (tok or "").partition(".")
        return e.isascii() and e.isdigit() and hmac.compare_digest(sig.encode(), hmac.new(self.key, e.encode(), "sha256").hexdigest().encode()) and int(e) > time.time()
    def login(self, ip, pw):
        """Donus: 200, 401 ya da 429 (15 dk'da en fazla 10 yanlis)"""
        now = time.time()
        with self.lock:
            self.fails = {k: [t for t in v if now - t < 900] for k, v in self.fails.items() if v and now - v[-1] < 900}
            if len(self.fails.get(ip, [])) >= 10: return 429
            if hmac.compare_digest(str(pw).strip().encode(), self.password.encode()): self.fails.pop(ip, None); return 200
            self.fails.setdefault(ip, []).append(now); return 401

    # ---- veri ----
    def state(self):
        c = connect(self.db)
        try:
            now = time.time(); s, rows = summary(c); live = json.loads(meta(c, "live") or "{}")
            if now - self.counts[0] > 60: self.counts = (now, c.execute("select count(*) from quotes").fetchone()[0], c.execute("select count(distinct pm_id) from quotes").fetchone()[0])
            names = {r["pm_id"]: dict(r) for r in c.execute("select * from matches")}
            pos = [dict(id=r["id"], ts=r["ts"], match=r["pm_id"], home=names.get(r["pm_id"], {}).get("home"), away=names.get(r["pm_id"], {}).get("away"), k=r["k"], side=r["side"], shares=r["shares"], price=r["price"],
                        fee=r["fee"], q=r["q"], half=r["half"], minute=r["minute"], status=r["status"], pnl=r["pnl"]) for r in rows[::-1][:100]]
            ids = {m["id"] for m in live.get("matches", []) if m["state"] != "post"}
            past = [dict(id=r["pm_id"], league=r["league"], home=r["home"], away=r["away"], ko=r["ko"], score=[r["hg"], r["ag"]] if r["hg"] is not None else None) for r in c.execute(
                """select m.*, (select hg from feed f where f.pm_id=m.pm_id and src='espn' order by ts desc limit 1) hg, (select ag from feed f where f.pm_id=m.pm_id and src='espn' order by ts desc limit 1) ag
                   from matches m where exists(select 1 from quotes q where q.pm_id=m.pm_id) order by ko desc limit 40""") if r["pm_id"] not in ids]
            log = [dict(ts=r["ts"], match=f"{r['home']} – {r['away']}" if r["home"] else "", msg=r["msg"]) for r in c.execute("select l.ts, l.msg, m.home, m.away from log l left join matches m using(pm_id) order by l.ts desc, l.rowid desc limit 60")]
            return dict(now=now, alive=bool(live) and now - live["ts"] < 90, seen=live.get("ts"), paused=meta(c, "paused") == "1", feed_ok=live.get("feed_ok"), matches=live.get("matches", []), upcoming=self.up,
                        summary=s, positions=pos, past=past, log=log, quotes=self.counts[1], recorded=self.counts[2])
        finally: c.close()
    def series(self, pid):
        """Dakikada bir nokta: model ve piyasa orta fiyati."""
        c = connect(self.db)
        try:
            pts = {}
            for r in c.execute("select cast(ts/60 as int)*60 t, k, avg(p) p, avg(case when ask-bid<=0.1 then (bid+ask)/2 end) m from quotes where pm_id=? group by 1, 2 order by 1", (pid,)):
                pts.setdefault(r["t"], [[None, None] for _ in range(3)])[r["k"]] = [r["p"], r["m"]]
            f = [dict(r) for r in c.execute("select ts, half, minute, hg, ag from feed where pm_id=? and src='espn' order by ts", (pid,))]
            goals = [dict(ts=b["ts"], score=[b["hg"], b["ag"]]) for a, b in zip(f, f[1:]) if (a["hg"], a["ag"]) != (b["hg"], b["ag"])]
            clock = [[x["ts"], x["half"], x["minute"]] for x in f if x["half"]]
            tr = [dict(r) for r in c.execute("select ts, k, side, price from positions where pm_id=?", (pid,))]
            return dict(points=[[t, *v] for t, v in pts.items()], goals=goals, clock=clock, trades=tr)
        finally: c.close()
    def pause(self, on):
        c = connect(self.db); c.execute("insert or replace into meta values('paused', ?)", ("1" if on else "0",))
        c.execute("insert into log values(?,?,?)", (time.time(), "", "panelden duraklatıldı" if on else "panelden devam ettirildi")); c.commit(); c.close()

def handler(panel):
    class H(BaseHTTPRequestHandler):
        server_version, sys_version, timeout = "panel", "", 30
        def log_message(self, *a): pass
        def send(self, code, body=b"", ctype="application/json", **hd):
            if not isinstance(body, bytes): body = (body if isinstance(body, str) else json.dumps(body)).encode()
            self.send_response(code)
            for k, v in {"Content-Type": ctype + "; charset=utf-8", "Content-Length": str(len(body)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                         "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", **hd}.items(): self.send_header(k, v)
            self.end_headers(); self.wfile.write(body)
        def authed(self):
            ck = dict(x.strip().partition("=")[::2] for x in (self.headers.get("Cookie") or "").split(";")); return panel.valid(ck.get("panel"))
        def do_GET(self):
            u = urlparse(self.path)
            if u.path in FILES: n, t = FILES[u.path]; return self.send(200, (STATIC / n).read_bytes(), t)
            if u.path == "/health": return self.send(200, "ok", "text/plain")
            if not u.path.startswith("/api/"): return self.send(404, dict(error="yok"))
            if not self.authed(): return self.send(401, dict(error="giriş gerekli"))
            try:
                if u.path == "/api/state": return self.send(200, panel.state())
                if u.path == "/api/match": return self.send(200, panel.series(parse_qs(u.query).get("id", [""])[0]))
                if u.path == "/api/report.txt": return self.send(200, report_text(panel.db), "text/plain")
            except Exception as x: print("panel hatasi", u.path, repr(x), flush=True); return self.send(500, dict(error="sunucu hatası"))
            self.send(404, dict(error="yok"))
        def do_POST(self):
            # ozel baslik: baska bir site bu istegi tarayiciya yaptiramaz (CSRF)
            if self.headers.get("X-Panel") != "1": return self.send(403, dict(error="reddedildi"))
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if not 0 <= n <= 4096: raise ValueError
                j = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(j, dict): raise ValueError
            except ValueError: return self.send(400, dict(error="geçersiz istek"))
            if self.path == "/api/login":
                r = panel.login(self.client_address[0], j.get("password", ""))
                hd = {"Set-Cookie": f"panel={panel.token()}; Path=/; Max-Age={DAYS * 86400}; HttpOnly; SameSite=Strict"} if r == 200 else {}
                return self.send(r, dict(ok=r == 200), **hd)
            if not self.authed(): return self.send(401, dict(error="giriş gerekli"))
            if self.path == "/api/logout": return self.send(200, dict(ok=True), **{"Set-Cookie": "panel=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
            if self.path == "/api/pause" and isinstance(j.get("paused"), bool): panel.pause(j["paused"]); return self.send(200, dict(ok=True))
            if self.path == "/api/check":
                if not panel.check_lock.acquire(blocking=False): return self.send(409, dict(error="kontrol sürüyor"))
                try: return self.send(200, [dict(name=n, ok=ok, error=e) for n, ok, e in checks()])
                finally: panel.check_lock.release()
            self.send(404, dict(error="yok"))
    return H

def serve(db, port):
    p = Panel(db); s = ThreadingHTTPServer(("0.0.0.0", port), handler(p)); s.daemon_threads = True
    print(f"Panel {port} portunda. Sifre: {'PANEL_SIFRE degiskeninden' if os.environ.get('PANEL_SIFRE') else 'data/panel-sifresi.txt dosyasinda'}", flush=True); s.serve_forever()
