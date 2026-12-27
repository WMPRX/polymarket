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

a = argparse.ArgumentParser(prog="polybot", description="Polymarket futbol - SANAL islem botu"); s = a.add_subparsers(dest="cmd", required=True)
l = s.add_parser("live"); l.add_argument("--bankroll", type=float, default=1000); l.add_argument("--leagues", default="epl,lal,bun,sea,fl1"); l.add_argument("--db", default=str(R / "data/live.db"))
l.add_argument("--before", type=int, default=1800, help="mactan kac saniye once izlemeye baslasin"); l.add_argument("--hours", type=float, default=None, help="bu kadar saat sonra dur"); r = s.add_parser("report"); r.add_argument("--db", default=str(R / "data/live.db"))
o = a.parse_args()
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
