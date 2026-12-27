"""Kullanim: download_history.py trades | events   Kaldigi yerden devam eder (mac basina bir dosya)."""
import json, sys, pathlib
from concurrent.futures import ThreadPoolExecutor
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from polybot.sources import pm_trades, espn_key_events
D = pathlib.Path(__file__).resolve().parents[1] / "data"
kind = sys.argv[1]; O = D / kind; O.mkdir(exist_ok=True)
pm = [p for p in json.load(open(D / "pm.json")) if p["espn_id"]]

def trades(p):
    f = O / f"{p['pm_id']}.npz"
    if f.exists(): return
    lut = {}
    for i, k in enumerate(("home", "draw", "away")):
        lut[p["markets"][k]["yes"]] = (i, 0); lut[p["markets"][k]["no"]] = (i, 1)
    rows = [(t, *lut[tok], sd == "BUY", pr, sz) for t, tok, sd, pr, sz in pm_trades(p["pm_id"], p["ko"] - 3 * 3600)
            if tok in lut and p["ko"] - 3 * 3600 <= t <= p["ko"] + 9000]
    a = np.array(rows[::-1], dtype=float).reshape(-1, 6)   # t, pazar, no?, alis?, fiyat, adet  (eskiden yeniye)
    tmp = f.with_suffix(".tmp.npz"); np.savez_compressed(tmp, a=a); tmp.rename(f)

def events(p):
    f = O / f"{p['espn_id']}.json"
    if f.exists(): return
    r = espn_key_events(p["league"], p["espn_id"])
    tmp = f.with_suffix(".tmp"); json.dump(r, open(tmp, "w")); tmp.rename(f)

def safe(p):
    try: (trades if kind == "trades" else events)(p); return 0
    except Exception as e: print("HATA", p["slug"], str(e)[:150], flush=True); return 1

with ThreadPoolExecutor(20 if kind == "trades" else 6) as ex:
    bad = sum(ex.map(safe, pm))
print(kind, "bitti, hata:", bad)
