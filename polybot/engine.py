"""Sanal islem motoru. Ag kodu icermez; canli dongu ve testler ayni motoru kullanir. GERCEK EMIR GONDERMEZ."""
import json, re, sqlite3, time
from collections import deque
from .model import InPlayModel
from .strategy import signal, stake, fee, cost_per_share

K = ("home", "draw", "away")
TR = dict(home="ev", draw="beraberlik", away="deplasman", YES="EVET", NO="HAYIR")
SCHEMA = """
create table if not exists quotes(ts real, pm_id text, k int, bid real, ask real, bid_sz real, ask_sz real, p real);
create table if not exists feed(ts real, src text, pm_id text, half int, minute real, hg int, ag int, rh int, ra int, status text);
create table if not exists positions(id integer primary key, ts real, pm_id text, slug text, k int, side text, shares real, price real, fee real,
  q real, mid real, half int, minute real, diff int, mark1 real, mark10 real, status text default 'open', pnl real);
create table if not exists log(ts real, pm_id text, msg text);
create table if not exists matches(pm_id text primary key, slug text, league text, home text, away text, ko real);
create table if not exists meta(key text primary key, val text);
create index if not exists iq on quotes(pm_id, ts);
create index if not exists ifd on feed(pm_id, src, ts);
"""

class Book:
    def __init__(self): self.bids, self.asks, self.ts = {}, {}, 0.0
    def snapshot(self, bids, asks, now):
        self.bids = {float(x["price"]): float(x["size"]) for x in bids}
        self.asks = {float(x["price"]): float(x["size"]) for x in asks}; self.ts = now
    def change(self, side, price, size, now):
        d = self.bids if side == "BUY" else self.asks; p = float(price); s = float(size)
        if s <= 0: d.pop(p, None)
        else: d[p] = s
        self.ts = now
    def best(self): return (max(self.bids) if self.bids else None, min(self.asks) if self.asks else None)
    def take(self, side, limit, budget, rate):
        """YES alimi ask'lardan, NO alimi YES bid'lerinden (1-p) dolar. Donus: (adet, ort. fiyat, komisyon)"""
        lv = sorted(self.asks.items()) if side == "YES" else sorted((round(1 - p, 6), s) for p, s in self.bids.items())
        n = val = fe = 0.0
        for p, s in lv:
            if p > limit + 1e-9 or budget <= 1e-9: break
            x = min(s, budget / cost_per_share(p, rate)); n += x; val += x * p; fe += fee(x, p, rate); budget -= x * cost_per_share(p, rate)
        return n, (val / n if n else 0.0), fe

def espn_clock(e):
    """ESPN maci -> (yari, yaridaki dakika) ya da None (devre arasi, bitmis vb.)"""
    if e["state"] != "in" or e["period"] not in (1, 2) or "HALFTIME" in e["status"] or "DELAY" in e["status"]: return None
    n = re.findall(r"\d+", e.get("display_clock") or "")
    if not n: return None
    m, add = int(n[0]), int(n[1]) if len(n) > 1 else 0
    return (1, min(m, 45) + add) if e["period"] == 1 else (2, max(min(m, 90) - 45, 0) + add)

class Match:
    def __init__(self, pm):
        self.pm = pm; self.books = {k: Book() for k in K}; self.mids = {k: deque() for k in K}
        self.espn = None; self.espn_ts = 0; self.ws_score = None; self.last_event = 0.0; self.state = None
        self.lam = None; self.tabs = {}; self.pending = None; self.done = False

class Engine:
    def __init__(self, cfg, db, bankroll=1000.0, model=None, extra_latency=1.0):
        self.cfg, self.model, self.lat = cfg, model or InPlayModel(), extra_latency
        self.db = sqlite3.connect(db, timeout=30); self.db.execute("pragma journal_mode=wal"); self.db.executescript(SCHEMA); self.m = {}; self._noted = {}
        self.db.execute("insert or ignore into meta values('bankroll', ?)", (str(bankroll),)); self.db.commit()
        self.start = float(self.db.execute("select val from meta where key='bankroll'").fetchone()[0])

    # ---- veri girisi ----
    def add(self, pm):
        if pm["pm_id"] not in self.m: self.m[pm["pm_id"]] = Match(pm)
        else: self.m[pm["pm_id"]].pm = pm
        self.db.execute("insert or replace into matches values(?,?,?,?,?,?)", (pm["pm_id"], pm["slug"], pm.get("league"), pm.get("home"), pm.get("away"), pm["ko"]))
    def set_prematch(self, pid, ph, pd, pa): self.m[pid].lam = self.model.solve(ph, pd, pa)
    def log(self, now, pid, msg):
        self.db.execute("insert into log values(?,?,?)", (now, pid, msg)); print(time.strftime("%H:%M:%S", time.gmtime(now)), self.m[pid].pm["slug"] if pid in self.m else pid, msg, flush=True)
    def note(self, now, msg):
        """Mac disi olay/hata kaydi; ayni mesaj 30 dk icinde yinelenmez."""
        if now - self._noted.get(msg, 0) < 1800: return
        self._noted = {m: t for m, t in self._noted.items() if now - t < 1800}; self._noted[msg] = now
        self.db.execute("insert into log values(?,?,?)", (now, "", msg)); self.db.commit(); print(msg, flush=True)
    def on_espn(self, pid, e, now):
        x = self.m[pid]; st = (e["hg"], e["ag"], sum(r[0] == "home" for r in e["reds"]), sum(r[0] == "away" for r in e["reds"]))
        if x.state is not None and st != x.state: x.last_event = now; self.log(now, pid, f"ESPN {x.state} -> {st}")
        c = espn_clock(e) or (None, None)
        if st != x.state or x.espn is None or e["status"] != x.espn["status"] or e.get("display_clock") != x.espn.get("display_clock"):
            self.db.execute("insert into feed values(?,?,?,?,?,?,?,?,?,?)", (now, "espn", pid, *c, *st, e["status"]))
        x.state, x.espn, x.espn_ts = st, e, now
    def on_sports(self, pid, msg, now):
        x = self.m[pid]; n = re.fullmatch(r"\s*(\d+)-(\d+)\s*", msg.get("score") or "")
        if not n: return
        s = (int(n[1]), int(n[2]))
        if s != x.ws_score:
            if x.ws_score is not None: x.last_event = now; self.log(now, pid, f"PM-spor skoru {x.ws_score} -> {s}")
            self.db.execute("insert into feed values(?,?,?,?,?,?,?,?,?,?)", (now, "pm", pid, None, None, *s, None, None, msg.get("status")))
        x.ws_score = s

    def heartbeat(self, now):
        self.db.execute("insert or replace into meta values('heartbeat', ?)", (str(now),)); self.db.commit()
    def prune(self, now):
        """Biten ya da ertelenen maclari bellekten atar; acik pozisyonlar veritabanindan sonuclanmaya devam eder."""
        for pid in [p for p, x in self.m.items() if now > x.pm["ko"] + 5 * 3600]: del self.m[pid]

    # ---- risk ----
    def realized(self, since=0): return self.db.execute("select coalesce(sum(pnl),0) from positions where status='closed' and ts>=?", (since,)).fetchone()[0]
    def open_cost(self, pid=None):
        q = "select coalesce(sum(shares*price+fee),0) from positions where status='open'" + (" and pm_id=?" if pid else "")
        return self.db.execute(q, (pid,) if pid else ()).fetchone()[0]
    def equity(self): return self.start + self.realized()

    # ---- karar ----
    def prob(self, x):
        c = espn_clock(x.espn) if x.espn else None
        if c is None or x.lam is None: return None
        hg, ag, rh, ra = x.state
        if (rh, ra) not in x.tabs: x.tabs[rh, ra] = self.model.table(*x.lam, rh, ra)
        return c, self.model.prob(x.tabs[rh, ra], *c, hg - ag)

    def tick(self, now, feed_ok=True):
        for pid, x in self.m.items():
            if x.done or x.state is None or x.espn["state"] != "in": continue
            pr = self.prob(x)
            for i, k in enumerate(K):
                b = x.books[k]; bid, ask = b.best(); q = x.mids[k]
                if bid is not None and ask is not None: q.append((now, (bid + ask) / 2))
                while q and q[0][0] < now - 300: q.popleft()
                self.db.execute("insert into quotes values(?,?,?,?,?,?,?,?)", (now, pid, i, bid, ask, b.bids.get(bid), b.asks.get(ask), float(pr[1][i]) if pr else None))
            self._marks(pid, x, now)
            if x.pending and now >= x.pending["due"]: self._fill(pid, x, now)
            if pr and feed_ok and not x.pending: self._decide(pid, x, pr, now)
        self.db.commit()

    def paused(self):
        r = self.db.execute("select val from meta where key='paused'").fetchone(); return bool(r and r[0] == "1")

    def blocked(self, pid, x, now):
        """Guvenlik kosullari; metin donerse islem yok."""
        if self.paused(): return "bot duraklatıldı"
        if now - x.espn_ts > 45: return "skor verisi gecikti"
        if x.ws_score is not None and x.ws_score != x.state[:2]: return "iki skor kaynağı uyuşmuyor"
        if self.db.execute("select 1 from positions where pm_id=?", (pid,)).fetchone(): return "bu maçta zaten işlem yapıldı"
        day = now - now % 86400
        if self.realized(day) <= -self.cfg.daily_stop * self.start: return "günlük zarar sınırına ulaşıldı"
        return None

    def _ranges(self, x):
        return [max(a[1] for a in q) - min(a[1] for a in q) if q and q[-1][0] - q[0][0] >= 270 else None for q in x.mids.values()]

    def why(self, pid, x, now, feed_ok):
        """Panel icin: bu an neden (yeni) islem yok?"""
        if x.espn is None or x.espn["state"] == "pre": return "maç başlamadı"
        if x.espn["state"] == "post": return "maç bitti"
        if x.lam is None: return "maç öncesi fiyat bekleniyor"
        c = espn_clock(x.espn)
        if c is None: return "oyun durdu ya da devre arası"
        if not feed_ok: return "Polymarket fiyat akışı kesik"
        b = self.blocked(pid, x, now)
        if b: return b
        if x.pending: return "emir gönderildi, dolum bekleniyor"
        if now - x.last_event < self.cfg.quiet_s: return "gol veya kırmızı kart sonrası bekleniyor"
        if c[1] < self.cfg.min_minute or (c[0] == 2 and c[1] > self.cfg.max_minute2) or (c[0] == 1 and c[1] > 45): return "bu dakikalarda işlem yapılmıyor"
        r = self._ranges(x)
        if None in r: return "5 dakikalık fiyat geçmişi toplanıyor"
        if max(r) > self.cfg.max_range: return "fiyat çok oynak"
        return "yeterli fiyat avantajı yok"

    def publish(self, now, feed_ok):
        """Anlik durum; web paneli yalnizca bunu ve tablolari okur."""
        out = []
        for pid, x in self.m.items():
            pr = self.prob(x) if x.state else None; e = x.espn or {}
            out.append(dict(id=pid, league=x.pm.get("league"), home=x.pm.get("home"), away=x.pm.get("away"), ko=x.pm["ko"], state=e.get("state", "pre"),
                status=e.get("status"), clock=e.get("display_clock"), score=x.state, p=[float(v) for v in pr[1]] if pr else None,
                quotes=[x.books[k].best() for k in K], why=self.why(pid, x, now, feed_ok)))
        self.db.execute("insert or replace into meta values('live', ?)", (json.dumps(dict(ts=now, feed_ok=feed_ok, matches=out)),)); self.db.commit()

    def _decide(self, pid, x, pr, now):
        if self.blocked(pid, x, now): return
        (half, mn), p = pr; best = None
        # VAR / kacirilan olay korumasi MAC duzeyindedir: uc sonuctan biri bile oynadiysa girme
        rng = self._ranges(x)
        if None in rng: return
        for i, k in enumerate(K):
            if not x.pm["markets"][k]["accepting"]: continue
            bid, ask = x.books[k].best()
            s = signal(self.cfg, float(p[i]), bid, ask, x.pm["markets"][k]["fee_rate"], half, mn, now - x.last_event, max(rng))
            if s and (best is None or s[3] > best[1][3]): best = (i, s)
        if best:
            i, (side, q, lim, e) = best; mk = x.pm["markets"][K[i]]
            x.pending = dict(k=i, side=side, q=q, lim=lim, due=now + mk["delay"] + self.lat, state=x.state, half=half, minute=mn, mid=x.mids[K[i]][-1][1])
            self.log(now, pid, f"SİNYAL {TR[side]} {TR[K[i]]} q={q:.3f} limit={lim:.3f} avantaj={e:.3f} dk={half}/{mn}")

    def _fill(self, pid, x, now):
        o, x.pending = x.pending, None; b = x.books[K[o["k"]]]; mk = x.pm["markets"][K[o["k"]]]; rate = mk["fee_rate"]
        bid, ask = b.best(); px = ask if o["side"] == "YES" else (1 - bid if bid is not None else None)
        if px is None or px > o["lim"]: return self.log(now, pid, "DOLMADI (fiyat limitin üstünde)")
        eq = self.equity(); usd = stake(self.cfg, eq, o["q"], px, rate, self.open_cost(pid), self.open_cost())
        n, avg, fe = b.take(o["side"], o["lim"], usd, rate)
        if n < mk["min_size"]: return self.log(now, pid, f"DOLMADI (adet {n:.1f} < en az {mk['min_size']})")
        self.db.execute("insert into positions(ts,pm_id,slug,k,side,shares,price,fee,q,mid,half,minute,diff) values(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (now, pid, x.pm["slug"], o["k"], o["side"], n, avg, fe, o["q"], o["mid"], o["half"], o["minute"], o["state"][0] - o["state"][1]))
        self.log(now, pid, f"SANAL ALIŞ {TR[o['side']]} {TR[K[o['k']]]} {n:.1f} adet @ {avg:.3f} komisyon {fe:.3f}")

    def _marks(self, pid, x, now):
        """Giristen 1 ve 10 dk sonraki orta fiyat: avantaji sonuc beklemeden olcer."""
        for i, k, side, t, m1, m10 in self.db.execute("select id,k,side,ts,mark1,mark10 from positions where pm_id=? and status='open' and mark10 is null", (pid,)).fetchall():
            if not x.mids[K[k]]: continue
            mid = x.mids[K[k]][-1][1]; v = mid if side == "YES" else 1 - mid
            if m1 is None and now - t >= 60: self.db.execute("update positions set mark1=? where id=?", (v, i))
            if now - t >= 600: self.db.execute("update positions set mark10=? where id=?", (v, i))

    def settle(self, pid, final_yes, now):
        """final_yes: {'home': 0..1, ...} - Polymarket'in resmi sonucu."""
        for i, k, side, n, p, fe in self.db.execute("select id,k,side,shares,price,fee from positions where pm_id=? and status='open'", (pid,)).fetchall():
            v = final_yes[K[k]]; v = v if side == "YES" else 1 - v; pnl = n * v - n * p - fe
            self.db.execute("update positions set status='closed', pnl=? where id=?", (pnl, i)); self.log(now, pid, f"SONUÇ {TR[side]} {TR[K[k]]} K/Z {pnl:+.2f}")
        if pid in self.m: self.m[pid].done = True
        self.db.commit()
