import argparse, asyncio, json, pathlib, sqlite3
from .strategy import Config
R = pathlib.Path(__file__).resolve().parents[1]

def report(db):
    c = sqlite3.connect(db); K = ("ev", "beraberlik", "dep"); b0 = float(c.execute("select val from meta where key='bankroll'").fetchone()[0])
    rows = c.execute("select slug,k,side,shares,price,fee,q,mark1,mark10,status,pnl from positions order by ts").fetchall()
    cl = [r for r in rows if r[9] == "closed"]; st = sum(r[3] * r[4] + r[5] for r in cl); pnl = sum(r[10] for r in cl)
    for r in rows[-20:]: print(f"{r[0]:28s} {r[2]:3s} {K[r[1]]:10s} {r[3]:7.1f} @ {r[4]:.3f}  q={r[6]:.3f}  10dk={r[8] if r[8] is not None else '-'}  {r[9]}  {'' if r[10] is None else f'{r[10]:+.2f}'}")
    print(f"\nislem {len(rows)} (kapanan {len(cl)}) | kasa {b0 + pnl:.2f} | K/Z {pnl:+.2f}" + (f" | getiri %{100 * pnl / st:.1f}" if st else ""))
    m = [r[8] - r[4] - r[5] / r[3] for r in rows if r[8] is not None]
    if len(m) > 1:
        a = sum(m) / len(m); s = (sum((x - a) ** 2 for x in m) / (len(m) - 1) / len(m)) ** .5
        print(f"10 dk sonraki fiyata gore net avantaj: hisse basina {100 * a:+.2f} ± {196 * s:.2f} sent (%95) -> {'umut verici' if a > 1.96 * s else 'KANITLANMADI'}")
    print(f"kayit: {c.execute('select count(*) from quotes').fetchone()[0]} fiyat, {c.execute('select count(*) from feed').fetchone()[0]} skor satiri")

def check():
    """Sunucudan veri kaynaklarina erisim. Hicbir sey gonderilmez, yalnizca okunur."""
    import time, websockets
    from .http import get_json
    from .live import WS_MK, WS_SP
    from .sources import CLOB, DATA, ESPN, GAMMA
    bad = 0
    def show(n, f):
        nonlocal bad
        try: f(); print("TAMAM ", n)
        except Exception as x: bad += 1; print("HATA  ", n, "->", repr(x)[:160])
    async def ws(u):
        async with websockets.connect(u, open_timeout=15): pass
    show("Polymarket pazarlar", lambda: get_json(f"{GAMMA}/events", {"limit": 1}, tries=2, timeout=15))
    show("Polymarket veri", lambda: get_json(f"{DATA}/trades", {"limit": 1}, tries=2, timeout=15))
    show("ESPN skor", lambda: get_json(f"{ESPN}/eng.1/scoreboard", tries=2, timeout=15))
    show("Emir defteri akisi", lambda: asyncio.run(ws(WS_MK))); show("Skor akisi", lambda: asyncio.run(ws(WS_SP)))
    def clock():
        d = abs(time.time() - float(get_json(f"{CLOB}/time", tries=2, timeout=15)))
        if d > 5: raise ValueError(f"sunucu saati {d:.0f} sn sapmis; NTP'yi ac")
    show("Sunucu saati", clock)
    return bad

def health(db):
    import time
    r = sqlite3.connect(db).execute("select val from meta where key='heartbeat'").fetchone()
    return 0 if r and time.time() - float(r[0]) < 300 else 1

a = argparse.ArgumentParser(prog="polybot", description="Polymarket futbol - SANAL islem botu"); s = a.add_subparsers(dest="cmd", required=True)
l = s.add_parser("live"); l.add_argument("--bankroll", type=float, default=1000); l.add_argument("--leagues", default="epl,lal,bun,sea,fl1"); l.add_argument("--db", default=str(R / "data/live.db"))
l.add_argument("--before", type=int, default=1800, help="mactan kac saniye once izlemeye baslasin"); l.add_argument("--hours", type=float, default=None, help="bu kadar saat sonra dur"); r = s.add_parser("report"); r.add_argument("--db", default=str(R / "data/live.db"))
s.add_parser("check", help="veri kaynaklarina erisimi dene"); h = s.add_parser("health"); h.add_argument("--db", default=str(R / "data/live.db"))
o = a.parse_args()
if o.cmd == "check": raise SystemExit(check())
if o.cmd == "health": raise SystemExit(health(o.db))
if o.cmd == "report": report(o.db)
else:
    from .engine import Engine
    from .live import Live
    cfg = Config(**json.load(open(R / "config.json"))); print("SANAL MOD. Gercek emir gonderilmez.", cfg, flush=True)
    pathlib.Path(o.db).parent.mkdir(parents=True, exist_ok=True); eng = Engine(cfg, o.db, o.bankroll)
    async def main():
        async with asyncio.timeout(o.hours * 3600 if o.hours else None): await Live(eng, o.leagues.split(","), o.before).run()
    try: asyncio.run(main())
    except (KeyboardInterrupt, TimeoutError): print("durduruldu", flush=True)
    finally: eng.db.commit(); eng.db.close()
