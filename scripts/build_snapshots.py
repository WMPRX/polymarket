"""Mac basina dakikalik anlik goruntuler: model olasiligi (farkli veri gecikmeleriyle) + gercek Polymarket fiyatlari.
Kullanim: build_snapshots.py 2025 | 2026"""
import json, sys, pathlib, datetime as dt, os
from multiprocessing import Pool
os.environ.setdefault("OMP_NUM_THREADS", "1"); os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np, pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from polybot.model import InPlayModel
R = pathlib.Path(__file__).resolve().parents[1]; D = R / "data"
season = lambda t: (lambda x: x.year if x.month >= 7 else x.year - 1)(dt.datetime.fromtimestamp(t, dt.timezone.utc))
DELAYS = (0, 30, 60, 120)
EXEC = 3            # sinyal -> eslesme: 1 sn Polymarket beklemesi + ag/islem payi
FILL_WINDOW = 15    # bu sure icinde karsi islem yoksa emir dolmamis sayilir
M = InPlayModel(); E = {e["espn_id"]: e for e in json.load(open(D / "espn.json"))}

def one(p):
    e = E[p["espn_id"]]
    fe, ft = D / f"events/{p['espn_id']}.json", D / f"trades/{p['pm_id']}.npz"
    if e["status"] != "STATUS_FULL_TIME": return "bitmemis", None
    if not fe.exists() or not ft.exists(): return "eksik dosya", None
    ev = json.load(open(fe)); k = {z["type"]: z["wall"] for z in ev if z["wall"]}
    try: t1, ht, t2, end = (k[x] for x in ("kickoff", "halftime", "start-2nd-half", "end-regular-time"))
    except KeyError: return "saat yok", None
    if not (-300 < t1 - e["ko"] < 1200 and 44 * 60 < ht - t1 < 62 * 60 and 10 * 60 < t2 - ht < 30 * 60 and 44 * 60 < end - t2 < 66 * 60):
        return "saat guvenilmez", None
    side = {e["home_id"]: "home", e["away_id"]: "away"}; G, Rr = [], []
    for z in ev:
        if z["scoring"] or z["type"] == "red-card":
            if z["wall"] is None or z["team"] not in side: return "gol saati yok", None
            st, base = (t1, 0) if z["period"] == 1 else (t2, 2700)
            if abs((z["wall"] - st) - (z["clock"] - base)) > 180 and z["clock"] not in (2700, 5400): return "gol saati tutarsiz", None
            (G if z["scoring"] else Rr).append((z["wall"], side[z["team"]]))
    if (sum(s == "home" for _, s in G), sum(s == "away" for _, s in G)) != (e["hg"], e["ag"]): return "VAR/skor tutarsiz", None
    a = np.load(ft)["a"]
    if len(a) < 50: return "islem az", None
    # her islemi YES cinsine cevir. ask: YES alan ya da NO satan taker; bid: YES satan ya da NO alan taker
    t, mk, no, buy, pr, sz = a.T
    yes = np.where(no == 1, 1 - pr, pr); isask = (buy == 1) ^ (no == 1)
    T = {(i, s): (lambda m: (t[m], yes[m], sz[m]))((mk == i) & (isask == bool(s)) & (sz >= 5)) for i in range(3) for s in (0, 1)}
    pre = []
    for i in range(3):
        m = (mk == i) & (t >= t1 - 2400) & (t < t1 - 30)
        if m.sum() < 3: return "mac oncesi fiyat yok", None
        pre.append(np.median(yes[m]))
    if not 0.93 < sum(pre) < 1.07: return "mac oncesi fiyat tutarsiz", None
    pre = np.array(pre) / sum(pre)
    try: lam = M.solve(*pre)
    except (ValueError, np.linalg.LinAlgError): return "lambda", None
    tabs = {}
    def model(tt, dl):
        g = [s for w, s in G if w <= tt - dl]; r = [s for w, s in Rr if w <= tt - dl]
        rk = (r.count("home"), r.count("away"))
        if rk not in tabs: tabs[rk] = M.table(*lam, *rk)
        half, mn = (1, (tt - t1) / 60) if tt < t2 else (2, (tt - t2) / 60)
        d = g.count("home") - g.count("away")
        return half, mn, d, rk, M.prob(tabs[rk], half, mn, d)
    res = 0 if e["hg"] > e["ag"] else 1 if e["hg"] == e["ag"] else 2
    rows = []
    for tt in list(range(t1 + 60, ht, 60)) + list(range(t2 + 60, end, 60)):
        ms = [model(tt, dl) for dl in DELAYS]
        half, mn, d0, rk, _ = ms[0]
        lastev = max([w for w, _ in G + Rr if w <= tt], default=0)
        rs = []                                                     # VAR/bilinmeyen olay korumasi: mac duzeyinde en genis aralik
        for i in range(3):
            w = (mk == i) & (t >= tt - 300) & (t <= tt) & (sz >= 5)
            if w.sum() >= 4: rs.append(np.subtract(*np.percentile(yes[w], [98, 2])))
        rng = max(rs) if len(rs) >= 2 else np.nan
        nextev = min([w for w, _ in G + Rr if w > tt], default=10 ** 11)
        for i in range(3):
            q = {}
            for s, nme in ((1, "ask"), (0, "bid")):
                tm, y_, z_ = T[i, s]; j = np.searchsorted(tm, tt, "right") - 1
                ok = j >= 0 and tt - tm[j] <= 90
                q[nme] = y_[j] if ok else np.nan
                j = np.searchsorted(tm, tt + EXEC, "left")
                ok = j < len(tm) and tm[j] - tt <= EXEC + FILL_WINDOW
                q["f" + nme] = y_[j] if ok else np.nan; q["z" + nme] = z_[j] if ok else 0
            # maker: 60 sn defterde bekleyen emir; yalnizca fiyat seviyemizin OTESINE gecerse doldu say (muhafazakar)
            for s, nme, sg in ((0, "bid", 1), (1, "ask", -1)):
                tm, y_, z_ = T[i, s]; a0, a1 = np.searchsorted(tm, [tt + EXEC, tt + EXEC + 60])
                q["m" + nme] = bool(a1 > a0 and (sg * (q[nme] - y_[a0:a1]) > 1e-9).any())
            rows.append((p["pm_id"], p["league"], p["ko"], tt, half, mn, d0, rk[0], rk[1], i, *[m[4][i] for m in ms], *[m[2] for m in ms[1:]], pre[i],
                         q["bid"], q["ask"], q["fbid"], q["zbid"], q["fask"], q["zask"], tt - lastev, nextev - tt, int(res == i),
                         p["markets"][("home", "draw", "away")[i]]["fee_rate"], rng, q["mbid"], q["mask"]))
    return "ok", rows

COL = ["id", "lg", "ko", "t", "half", "min", "diff", "rh", "ra", "k"] + [f"p{d}" for d in DELAYS] + [f"d{d}" for d in DELAYS[1:]] + \
      ["pre", "bid", "ask", "fbid", "zbid", "fask", "zask", "since", "tonext", "y", "fee_now", "rng", "mbid", "mask"]
if __name__ == "__main__":
    s = int(sys.argv[1]); pm = [p for p in json.load(open(D / "pm.json")) if p["espn_id"] and season(p["ko"]) == s]
    with Pool() as po: out = po.map(one, pm, chunksize=8)
    print(s, pd.Series([o[0] for o in out]).value_counts().to_dict())
    df = pd.DataFrame([r for o in out if o[1] for r in o[1]], columns=COL); df.to_pickle(D / f"snap{s}.pkl"); print(df.shape, df.id.nunique())
