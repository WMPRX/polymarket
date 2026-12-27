"""Piyasa golu, ESPN kaydindan kac saniye once/sonra fiyatliyor?"""
import json, sys, pathlib, numpy as np
D = pathlib.Path(__file__).resolve().parents[1] / "data"
pm = {p["espn_id"]: p for p in json.load(open(D / "pm.json")) if p["espn_id"]}; E = {e["espn_id"]: e for e in json.load(open(D / "espn.json"))}
import pandas as pd
ok = set(pd.read_pickle(D / "snap2025.pkl").id); lag = []; path = []
for eid, p in pm.items():
    if p["pm_id"] not in ok: continue
    a = np.load(D / f"trades/{p['pm_id']}.npz")["a"]; e = E[eid]
    for z in json.load(open(D / f"events/{eid}.json")):
        if not z["scoring"] or z["clock"] > 80 * 60: continue
        i = 0 if z["team"] == e["home_id"] else 2; m = a[a[:, 1] == i]
        t = m[:, 0] - z["wall"]; y = np.where(m[:, 2] == 1, 1 - m[:, 4], m[:, 4])
        A, B = y[(t > -300) & (t < -90)], y[(t > 150) & (t < 330)]
        if len(A) < 8 or len(B) < 8 or np.median(B) - np.median(A) < .1: continue
        mid = (np.median(A) + np.median(B)) / 2; w = (t > -90) & (t < 150); tt, yy = t[w], y[w]
        c = [(tt[j]) for j in range(len(tt) - 2) if (yy[j:j + 3] > mid).all()]
        if c: lag.append(c[0]); path.append([np.median(yy[(tt >= s) & (tt < s + 10)]) if ((tt >= s) & (tt < s + 10)).any() else np.nan for s in range(-60, 120, 10)] - np.median(A)); path[-1] = path[-1] / (np.median(B) - np.median(A))
print("gol", len(lag), "| piyasa sicramasi - ESPN saati (sn), %10/25/50/75/90:", np.percentile(lag, [10, 25, 50, 75, 90]))
print("tepkinin tamamlanma orani:", dict(zip(range(-60, 120, 10), np.round(np.nanmedian(np.array(path), 0), 2))))
