"""Kullanim: download_fixtures.py espn | pm | link   (espn ve pm ayni anda calistirilabilir; ay bazinda onbellekli)"""
import json, sys, pathlib, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from polybot.sources import LEAGUES, espn_scoreboard, pm_events, link
D = pathlib.Path(__file__).resolve().parents[1] / "data"
C = D / "cache"; C.mkdir(parents=True, exist_ok=True)
now = time.strftime("%Y%m", time.gmtime())

def months(first):
    y, m = int(first[:4]), int(first[4:])
    while f"{y}{m:02d}" <= now:
        yield f"{y}{m:02d}"
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)

def nxt(ym):
    y, m = int(ym[:4]), int(ym[4:])
    return f"{y+1}-01" if m == 12 else f"{y}-{m+1:02d}"

def cached(kind, l, m, fn):
    f = C / f"{kind}_{l}_{m}.json"
    if f.exists() and m < now:
        return json.load(open(f))
    r = fn(); json.dump(r, open(f, "w")); return r

def run(kind):
    if kind == "espn":
        jobs = [(l, m) for l in LEAGUES for m in months("202308")]
        f = lambda a: cached("espn", *a, lambda: espn_scoreboard(*a))
    else:
        jobs = [(l, m) for l in LEAGUES for m in months("202508")]
        f = lambda a: cached("pm", *a, lambda: pm_events(a[0], True, f"{a[1][:4]}-{a[1][4:]}-01T00:00:00Z", f"{nxt(a[1])}-01T00:00:00Z"))
    with ThreadPoolExecutor(8) as ex:
        rows = [x for r in ex.map(f, jobs) for x in r]
    key = "espn_id" if kind == "espn" else "pm_id"
    rows = list({r[key]: r for r in rows}.values())
    json.dump(rows, open(D / f"{kind}.json", "w"))
    print(kind, len(rows))

k = sys.argv[1]
if k in ("espn", "pm"):
    run(k)
else:
    e, p = json.load(open(D / "espn.json")), json.load(open(D / "pm.json"))
    lk = link(e, p)
    for x in p:
        x["espn_id"] = lk[x["pm_id"]]["espn_id"] if x["pm_id"] in lk else None
    json.dump(p, open(D / "pm.json", "w"))
    print("eslesen", len(lk), "/", len(p))
