import argparse, asyncio, json, pathlib
from .status import checks, healthy, report_text
from .strategy import Config
R = pathlib.Path(__file__).resolve().parents[1]

a = argparse.ArgumentParser(prog="polybot", description="Polymarket futbol - SANAL islem botu"); s = a.add_subparsers(dest="cmd", required=True)
l = s.add_parser("live"); l.add_argument("--bankroll", type=float, default=1000); l.add_argument("--leagues", default="epl,lal,bun,sea,fl1"); l.add_argument("--db", default=str(R / "data/live.db"))
l.add_argument("--before", type=int, default=1800, help="mactan kac saniye once izlemeye baslasin"); l.add_argument("--hours", type=float, default=None, help="bu kadar saat sonra dur"); r = s.add_parser("report"); r.add_argument("--db", default=str(R / "data/live.db"))
s.add_parser("check", help="veri kaynaklarina erisimi dene"); h = s.add_parser("health"); h.add_argument("--db", default=str(R / "data/live.db"))
w = s.add_parser("web", help="web paneli"); w.add_argument("--db", default=str(R / "data/live.db")); w.add_argument("--port", type=int, default=8080)
o = a.parse_args()
if o.cmd == "check":
    r = checks()
    for n, ok, e in r: print("TAMAM " if ok else "HATA  ", n, "->" if e else "", e)
    raise SystemExit(sum(not x[1] for x in r))
elif o.cmd == "health": raise SystemExit(0 if healthy(o.db) else 1)
elif o.cmd == "report": print(report_text(o.db))
elif o.cmd == "web":
    from .web import serve
    serve(o.db, o.port)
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
