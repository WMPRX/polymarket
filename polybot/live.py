"""Canli dongu: Polymarket emir defteri + skor WebSocket'leri, ESPN yoklamasi, sanal islem."""
import asyncio, json, time, calendar
import numpy as np, websockets
from .engine import Engine, K
from .http import get_json
from .sources import DATA, GAMMA, LEAGUES, espn_scoreboard, link, parse_pm_event, pm_events

WS_MK, WS_SP = "wss://ws-subscriptions-clob.polymarket.com/ws/market", "wss://sports-api.polymarket.com/ws"
iso = lambda t: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
day = lambda t: time.strftime("%Y%m%d", time.gmtime(t))

class Live:
    def __init__(self, engine, leagues, before=1800):
        self.e, self.lg, self.before = engine, leagues, before; self.links = {}; self.mk_ok = 0.0; self.resub = asyncio.Event()

    def _find(self):
        now = time.time(); out = []
        for l in self.lg:
            pms = [p for p in pm_events(l, False, iso(now - 4 * 3600), iso(now + self.before))]
            for d in {day(p["ko"]) for p in pms}:
                es = espn_scoreboard(l, d); out += [(p, link(es, [p]).get(p["pm_id"])) for p in pms if day(p["ko"]) == d]
        return out
    async def discover(self):
        while True:
            try:
                new = False
                for p, es in await asyncio.to_thread(self._find):
                    if es is None: self.e.note(time.time(), f"ESPN eşleşmesi yok, atlandı: {p['slug']}"); continue
                    if p["pm_id"] not in self.e.m: new = True; self.e.note(time.time(), f"izleniyor: {p['slug']}")
                    self.e.add(p); self.links[p["pm_id"]] = (p["league"], es["espn_id"])
                if new: self.resub.set()
            except Exception as x: self.e.note(time.time(), f"keşif hatası: {repr(x)[:200]}")
            await asyncio.sleep(300)

    def _prematch(self, x):
        ko = x.pm["ko"]; v = []
        for k in K:
            j = get_json(f"{DATA}/prices-history", dict(tokenId=x.pm["markets"][k]["yes"], start=ko - 2400, end=ko - 30, bucketSeconds=60))
            v.append(float(np.median([a["price"] for a in j["data"]])))
        if not .93 < sum(v) < 1.07: raise ValueError(f"mac oncesi fiyat tutarsiz {v}")
        return v
    async def scores(self):
        while True:
            now = time.time(); act = {p: x for p, x in self.e.m.items() if not x.done and x.pm["ko"] <= now + 60}
            for l, d in {(self.links[p][0], day(x.pm["ko"])) for p, x in act.items()}:
                try:
                    es = {z["espn_id"]: z for z in await asyncio.to_thread(espn_scoreboard, l, d)}
                    for p in act:
                        if self.links[p][1] in es: self.e.on_espn(p, es[self.links[p][1]], time.time())
                except Exception as x: self.e.note(time.time(), f"ESPN hatası: {repr(x)[:200]}")
            for p, x in act.items():
                if x.lam is None and now > x.pm["ko"] and now - getattr(x, "try_ts", 0) > 60:
                    x.try_ts = now
                    try: self.e.set_prematch(p, *await asyncio.to_thread(self._prematch, x))
                    except Exception as er: self.e.note(time.time(), f"maç öncesi fiyat hatası: {x.pm['slug']} {repr(er)[:150]}")
            await asyncio.sleep(12)

    async def market(self):
        while True:
            tok = {x.pm["markets"][k]["yes"]: (p, k) for p, x in self.e.m.items() if not x.done for k in K}
            if not tok: await asyncio.sleep(5); continue
            self.resub.clear()
            try:
                async with websockets.connect(WS_MK, max_size=2 ** 25, ping_interval=None) as w:
                    await w.send(json.dumps(dict(type="market", assets_ids=list(tok))))
                    async def ping():
                        while True: await asyncio.sleep(10); await w.send("PING")
                    pt = asyncio.create_task(ping())
                    try:
                        while not self.resub.is_set():
                            m = await asyncio.wait_for(w.recv(), 30); now = self.mk_ok = time.time()
                            if m == "PONG": continue
                            j = json.loads(m)
                            for z in j if isinstance(j, list) else [j]:
                                if z.get("event_type") == "book" and z["asset_id"] in tok:
                                    p, k = tok[z["asset_id"]]
                                    if p in self.e.m: self.e.m[p].books[k].snapshot(z["bids"], z["asks"], now)
                                elif z.get("event_type") == "price_change":
                                    for c in z["price_changes"]:
                                        p, k = tok.get(c["asset_id"], (None, None))
                                        if p in self.e.m: self.e.m[p].books[k].change(c["side"], c["price"], c["size"], now)
                    finally: pt.cancel()
            except Exception as x:
                self.e.note(time.time(), f"defter bağlantısı yenileniyor: {repr(x)[:150]}")
                self.mk_ok = 0.0
                for x in self.e.m.values():                  # kopukluk: 5 dk'lik izleme bastan baslar
                    for k in K: x.mids[k].clear()
                await asyncio.sleep(1)
            for x in self.e.m.values():                      # eski defterle islem yapma; yeni abonelik tam defter yollar
                for k in K: x.books[k].__init__()

    async def sports(self):
        while True:
            try:
                async with websockets.connect(WS_SP, ping_interval=None) as w:
                    while True:
                        m = await asyncio.wait_for(w.recv(), 30)
                        if m == "ping": await w.send("pong"); continue
                        j = json.loads(m)
                        for p, x in self.e.m.items():
                            if x.pm["game_id"] is not None and j.get("gameId") == x.pm["game_id"]: self.e.on_sports(p, j, time.time())
            except Exception as x: self.e.note(time.time(), f"skor bağlantısı yenileniyor: {repr(x)[:150]}")
            await asyncio.sleep(2)

    async def ticks(self):
        n = 0
        while True:
            now = time.time(); pend = any(x.pending for x in self.e.m.values())
            ok = now - self.mk_ok < 25
            if n % 10 == 0 or pend: self.e.tick(now, feed_ok=ok)
            if n % 10 == 0: self.e.publish(now, ok or not self.e.m)
            if n % 60 == 0: self.e.heartbeat(now)
            n += 1; await asyncio.sleep(1)

    async def results(self):
        while True:
            ids = {r[0] for r in self.e.db.execute("select distinct pm_id from positions where status='open'")} | {p for p, x in self.e.m.items() if not x.done and x.espn and x.espn["state"] == "post"}
            for p in ids:
                try:
                    j = await asyncio.to_thread(get_json, f"{GAMMA}/events/{p}"); q = parse_pm_event(j, j["slug"].split("-")[0])
                    if q and all(m["closed"] and m["final_yes"] is not None for m in q["markets"].values()):
                        self.e.settle(p, {k: float(m["final_yes"]) for k, m in q["markets"].items()}, time.time())
                except Exception as x: self.e.note(time.time(), f"sonuç hatası: {repr(x)[:150]}")
            self.e.prune(time.time())
            await asyncio.sleep(120)

    async def run(self):
        await asyncio.gather(self.discover(), self.scores(), self.market(), self.sports(), self.ticks(), self.results())
