import numpy as np, pytest
from polybot.engine import Book, Engine, K, espn_clock
from polybot.model import InPlayModel, MAXD
from polybot.sources import similarity
from polybot.strategy import Config, cost_per_share, fee, limit_price, signal, stake
M = InPlayModel()

def test_fee_matches_docs():               # Polymarket belgesindeki tablo: 100 adet
    for p, f in ((.5, 1.25), (.3, 1.05), (.7, 1.05), (.1, .45)): assert fee(100, p, .05) == pytest.approx(f, abs=.006)

def test_model_reproduces_prematch_and_terminal():
    lam = M.solve(.5, .27, .23); V = M.table(*lam); p = M.prob(V, 1, 0, 0)
    assert p == pytest.approx([.5, .27, .23], abs=1e-4) and np.allclose(V.sum(2), 1)
    assert M.prob(V, 2, 60, 1)[0] > .97

def test_model_directions():
    lam = M.solve(.4, .3, .3); V = M.table(*lam); R = M.table(*lam, 1, 0)
    assert M.prob(V, 2, 30, 1)[0] > M.prob(V, 2, 5, 1)[0] > M.prob(V, 2, 5, 0)[0]
    assert R[30, MAXD, 0] < V[30, MAXD, 0] and M.prob(V, 2, 40, 0)[1] > M.prob(V, 2, 10, 0)[1]

def test_model_against_simulation():
    lam = M.solve(.45, .28, .27); rng = np.random.default_rng(0); n = 40000; d = np.zeros(n, int); V = M.table(*lam)
    for b in M.base:
        i = np.clip(d, -8, 8) + 8; h, a = lam[0] * M.sh[i] * b, lam[1] * M.sa[i] * b; u = rng.random(n); q = 1 - np.exp(-h - a)
        d += np.where(u < q * h / (h + a), 1, np.where(u < q, -1, 0))
    assert [np.mean(d > 0), np.mean(d == 0), np.mean(d < 0)] == pytest.approx(V[0, 8], abs=.008)

def test_limit_and_signal():
    x = limit_price(.6, .05, .02); assert .6 - cost_per_share(x, .05) == pytest.approx(.02, abs=1e-6)
    c = Config(w_model=1, w_mkt=0, min_edge=.02); ok = dict(rate=.05, half=1, minute=20, since_event=999, range5=.01)
    assert signal(c, .60, .50, .51, **ok)[0] == "YES" and signal(c, .40, .50, .51, **ok)[0] == "NO"
    assert signal(c, .52, .50, .51, **ok) is None
    for bad in (dict(since_event=100), dict(range5=.2), dict(range5=None), dict(half=2, minute=44)): assert signal(c, .6, .5, .51, **{**ok, **bad}) is None
    assert signal(c, .6, .4, .5, **ok) is None

def test_stake_caps():
    c = Config(); assert stake(c, 1000, .9, .5, .05, 0, 0) == pytest.approx(10) and stake(c, 1000, .9, .5, .05, 10, 10) == 0
    assert stake(c, 1000, .4, .5, .05, 0, 0) == 0 and stake(c, 1000, .9, .5, .05, 0, 97) == pytest.approx(3)

def test_book_take():
    b = Book(); b.snapshot([dict(price=".48", size="10"), dict(price=".45", size="100")], [dict(price=".50", size="10"), dict(price=".52", size="100"), dict(price=".6", size="999")], 1)
    n, p, f = b.take("YES", .55, 1000, .05); assert n == 110 and p == pytest.approx((5 + 52) / 110)
    n, p, f = b.take("NO", .53, 1000, .05); assert n == 10 and p == pytest.approx(.52)
    b.change("SELL", ".50", "0", 2); assert b.best() == (.48, .52)

def test_names():
    assert similarity("Manchester United", "Manchester City FC") < .7 < similarity("Brighton & Hove Albion", "Brighton & Hove Albion FC")
    assert similarity("Internazionale", "FC Internazionale Milano") == 1

def espn(clock="30'", period=1, hg=0, ag=0, state="in", status="STATUS_FIRST_HALF"): return dict(state=state, status=status, period=period, display_clock=clock, hg=hg, ag=ag, reds=[])
def test_clock():
    assert espn_clock(espn("45'+2'")) == (1, 47) and espn_clock(espn("90'+4'", 2)) == (2, 49) and espn_clock(espn("61'", 2)) == (2, 16)
    assert espn_clock(espn(status="STATUS_HALFTIME")) is None and espn_clock(espn(state="post")) is None

def mk(tmp_path, **kw):
    e = Engine(Config(w_model=1, w_mkt=0, min_edge=.02, **kw), tmp_path / "x.db", 1000, M)
    e.add(dict(pm_id="1", slug="a", game_id=5, ko=0, markets={k: dict(fee_rate=.05, delay=1, min_size=5, accepting=True) for k in K}))
    e.set_prematch("1", .5, .27, .23); return e
def quotes(e, h=.40, sz="500"):
    for k, m in zip(K, (h, .3, .24)): e.m["1"].books[k].snapshot([dict(price=str(m - .01), size=sz)], [dict(price=str(m), size=sz)], 0)
def go(e, a, b, **kw):
    for t in range(a, b, 10): e.on_espn("1", espn(**kw), t); e.tick(t)
pos = lambda e: e.db.execute("select side,k,shares,price,fee,status,pnl from positions").fetchall()

def test_engine_full_cycle(tmp_path):
    e = mk(tmp_path); quotes(e); go(e, 1000, 1260); assert not pos(e)            # 5 dk izlemeden islem yok
    go(e, 1260, 1330); p = pos(e); assert len(p) == 1 and p[0][:2] == ("YES", 0) and p[0][2] * p[0][3] + p[0][4] <= 10.001
    go(e, 1330, 2100); assert len(pos(e)) == 1                                   # mac basina tek pozisyon
    e.settle("1", dict(home=1, draw=0, away=0), 9000); r = pos(e)[0]; assert r[5] == "closed" and r[6] == pytest.approx(r[2] * (1 - r[3]) - r[4])

def test_engine_blocks_on_goal_var_and_stale(tmp_path):
    e = mk(tmp_path); quotes(e); go(e, 1000, 1250); quotes(e, .75);  go(e, 1250, 1290); quotes(e, .40); go(e, 1290, 1500); assert not pos(e)   # VAR: yalnizca ev fiyati oynasa da mac bloke
    (tmp_path / "b").mkdir(); e = mk(tmp_path / "b"); quotes(e); e.on_sports("1", dict(score="1-0"), 999); go(e, 1000, 1600); assert not pos(e)     # kaynak celiskisi
    (tmp_path / "c").mkdir(); e = mk(tmp_path / "c"); quotes(e); e.on_espn("1", espn(), 1000)
    for t in range(1050, 1700, 10): e.tick(t)
    assert not pos(e)                                                                                       # bayat skor

def test_engine_price_moves_away(tmp_path):
    e = mk(tmp_path); quotes(e); t = 1000
    while not e.m["1"].pending: e.on_espn("1", espn(), t); e.tick(t); t += 10
    quotes(e, .60); e.tick(t); assert not pos(e) and e.m["1"].pending is None

def test_daily_stop(tmp_path):
    e = mk(tmp_path); quotes(e); e.db.execute("insert into positions(ts,pm_id,k,side,shares,price,fee,status,pnl) values(1000,'z',0,'YES',1,1,0,'closed',-60)"); go(e, 1000, 1700)
    assert len(pos(e)) == 1

def test_prune_keeps_open_position_and_settles(tmp_path):
    e = mk(tmp_path); quotes(e); go(e, 1000, 1330); assert len(pos(e)) == 1
    e.prune(4 * 3600); assert "1" in e.m
    e.prune(6 * 3600); assert not e.m
    e.settle("1", dict(home=0, draw=1, away=0), 7 * 3600); assert pos(e)[0][5] == "closed" and pos(e)[0][6] < 0

def test_resubscribe_keeps_history_but_drop_clears_it(tmp_path):
    import asyncio, json, time, websockets
    import polybot.live as L
    e = mk(tmp_path); x = e.m["1"]; conns = []
    for k in K: x.pm["markets"][k]["yes"] = k
    async def srv(w):
        conns.append(w); await w.recv()
        await w.send(json.dumps([dict(event_type="book", asset_id="home", bids=[dict(price=".4", size="9")], asks=[dict(price=".41", size="9")])]))
        while True: await asyncio.sleep(.05); await w.send("PONG")
    async def until(f):
        async with asyncio.timeout(8):
            while not f(): await asyncio.sleep(.02)
    async def main():
        async with websockets.serve(srv, "127.0.0.1", 0) as s:
            old, L.WS_MK = L.WS_MK, f"ws://127.0.0.1:{s.sockets[0].getsockname()[1]}"
            l = L.Live(e, ["epl"]); t = asyncio.create_task(l.market())
            await until(lambda: x.books["home"].best() == (.4, .41)); x.mids["home"].append((time.time(), .4))
            l.resub.set(); await until(lambda: len(conns) == 2 and x.books["home"].best() == (.4, .41)); assert len(x.mids["home"]) == 1
            await conns[1].close(); await until(lambda: len(conns) == 3); assert not x.mids["home"]
            t.cancel(); await asyncio.gather(t, return_exceptions=True); L.WS_MK = old
    asyncio.run(main())

# ---- web paneli ----
import json as J, threading, time as T, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from polybot import web

@pytest.fixture
def panel(tmp_path, monkeypatch):
    monkeypatch.delenv("PANEL_SIFRE", raising=False); e = mk(tmp_path); e.db.commit()
    p = web.Panel(str(tmp_path / "x.db"), fixtures=False); s = ThreadingHTTPServer(("127.0.0.1", 0), web.handler(p)); threading.Thread(target=s.serve_forever, daemon=True).start()
    def req(path, body=None, cookie=None, xp="1"):
        r = urllib.request.Request(f"http://127.0.0.1:{s.server_port}{path}", None if body is None else (body if isinstance(body, bytes) else J.dumps(body).encode()), {"X-Panel": xp, "Cookie": cookie or ""})
        try:
            with urllib.request.urlopen(r) as x: return x.status, x.read().decode(), x.headers
        except urllib.error.HTTPError as x: return x.code, x.read().decode(), x.headers
    yield e, p, req; s.shutdown()

def test_panel_requires_login(panel):
    e, p, req = panel
    for u in ("/api/state", "/api/report.txt", "/api/match?id=1"): assert req(u)[0] == 401
    assert req("/api/pause", {"paused": True})[0] == 401 and not e.paused() and req("/api/check", {})[0] == 401
    bad = str(int(T.time()) + 9999) + "." + "0" * 64; old = p.token(T.time() - 31 * 86400)
    for ck in (bad, old, "", "x", "é.ü"): assert not p.valid(ck)
    assert p.valid(p.token()) and req("/../data/panel-sifresi.txt")[0] == 404 and req("/panel-sifresi.txt")[0] == 404

def test_panel_login_pause_state(panel, tmp_path):
    import os
    e, p, req = panel; assert req("/api/login", {"password": "yanlis"})[0] == 401
    c, _, h = req("/api/login", {"password": p.password}); assert c == 200 and "HttpOnly" in h["Set-Cookie"] and "SameSite=Strict" in h["Set-Cookie"]
    ck = h["Set-Cookie"].split(";")[0]; assert os.stat(tmp_path / "panel-sifresi.txt").st_mode & 0o077 == 0
    assert req("/api/pause", {"paused": True}, ck, xp="")[0] == 403 and not e.paused()                 # CSRF
    assert req("/api/pause", {"paused": True}, ck)[0] == 200 and e.paused()
    now = T.time(); quotes(e); go(e, int(now) - 900, int(now), hg=1); assert not pos(e); e.publish(now, True)              # duraklatilmisken islem yok, kayit var
    s = J.loads(req("/api/state", None, ck)[1]); assert s["alive"] and s["paused"] and s["matches"][0]["why"] == "bot duraklatıldı" and s["quotes"] > 100
    assert req("/api/pause", {"paused": False}, ck)[0] == 200; go(e, int(now), int(now) + 60, hg=1); assert len(pos(e)) == 1
    d = J.loads(req("/api/match?id=1", None, ck)[1]); assert len(d["points"]) > 10 and d["points"][3][1][0] is not None and len(d["trades"]) == 1
    assert "İŞLEMLER" in req("/api/report.txt", None, ck)[1]
    for b in (b"[1]", b"{", b"x" * 5000): assert req("/api/login", b)[0] == 400

def test_panel_rate_limit(panel):
    _, p, req = panel; assert [req("/api/login", {"password": "a"})[0] for _ in range(11)] == [401] * 10 + [429] and req("/api/login", {"password": p.password})[0] == 429

def test_goal_lag(tmp_path):
    from polybot.status import connect, goal_lags
    e = mk(tmp_path); e.on_sports("1", dict(score="0-0"), 10); e.on_espn("1", espn(), 12); e.on_sports("1", dict(score="1-0"), 100); e.on_espn("1", espn(hg=1), 125); e.db.commit()
    assert goal_lags(connect(tmp_path / "x.db")) == [25]
