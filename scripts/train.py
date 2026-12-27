"""2023-25 sezonlarindan gol yogunlugu; uzatma sureleri 2025-26 olay saatlerinden (2026-27'ye HIC dokunulmaz)."""
import os
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import json, sys, pathlib, re, glob, datetime as dt
from multiprocessing import Pool
import numpy as np, pandas as pd
from scipy.optimize import minimize
from scipy.stats import poisson
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from polybot.model import BINS, FEATS, STATE, bin_of, state_idx, PARAMS
from polybot.sources import similarity
R = pathlib.Path(__file__).resolve().parents[1]; D = R / "data"
season = lambda t: (lambda x: x.year if x.month >= 7 else x.year - 1)(dt.datetime.fromtimestamp(t, dt.timezone.utc))
espn = json.load(open(D / "espn.json"))
LG = dict(epl="E0", lal="SP1", bun="D1", sea="I1", fl1="F1")

def odds(seas):
    out = {}
    for lg, c in LG.items():
        f = pd.read_csv(D / f"fd/{seas%100:02d}{seas%100+1:02d}_{c}.csv", encoding="latin1").dropna(subset=["HomeTeam"]).copy()
        f["d"] = pd.to_datetime(f["Date"], dayfirst=True)
        out[lg] = f
    return out

def lam_from_odds(h, d, a, o, u):
    p = np.array([1 / h, 1 / d, 1 / a]); p /= p.sum(); po = (1 / o) / (1 / o + 1 / u); g = np.arange(11)
    def loss(x):
        m = np.outer(poisson.pmf(g, np.exp(x[0])), poisson.pmf(g, np.exp(x[1])))
        tot = np.add.outer(g, g)
        return (np.tril(m, -1).sum() - p[0]) ** 2 + (np.triu(m, 1).sum() - p[2]) ** 2 + (m[tot > 2].sum() - po) ** 2
    return np.exp(minimize(loss, [0.4, 0.1], method="Nelder-Mead", options=dict(xatol=1e-4, fatol=1e-9)).x)

def half_min(value, disp):
    n = re.findall(r"\d+", disp); m, add = int(n[0]), int(n[1]) if len(n) > 1 else 0
    if m <= 45: return 1, (45 + add - .5 if add else min(value / 60, 44.99))
    return 2, (45 + add - .5 if add else min(max(value / 60 - 45, 0), 44.99))

X, y, off, expo, n, miss, matched = [], [], [], [], 0, 0, []
for seas in (2023, 2024):
    od = odds(seas)
    for e in espn:
        if season(e["ko"]) != seas or e["status"] != "STATUS_FULL_TIME": continue
        if (sum(g[0] == "home" for g in e["goals"]), sum(g[0] == "away" for g in e["goals"])) != (e["hg"], e["ag"]): continue
        f = od[e["league"]]; day = pd.Timestamp(e["ko"], unit="s").normalize()
        c = f[(f.d - day).abs() <= pd.Timedelta(days=1)]
        c = c[(c.FTHG == e["hg"]) & (c.FTAG == e["ag"])]
        sc = [(min(similarity(e["home"], r.HomeTeam), similarity(e["away"], r.AwayTeam)), i) for i, r in c.iterrows()]
        if not sc or max(sc)[0] < 0.5: miss += 1; continue
        r = f.loc[max(sc)[1]]
        q = [r.AvgCH, r.AvgCD, r.AvgCA, r["AvgC>2.5"], r["AvgC<2.5"]]
        if not np.isfinite(q).all(): miss += 1; continue
        matched.append((e, q)); n += 1
with Pool() as po: lams = po.starmap(lam_from_odds, [q for _, q in matched], chunksize=64)
for (e, _), lam in zip(matched, lams):
    # mac icinde sabit durumlu araliklar
    ev = [(*half_min(g[1], g[2]), "g", g[0]) for g in e["goals"]] + [(*half_min(g[1], g[2]), "r", g[0]) for g in e["reds"]]
    ev.sort(key=lambda z: z[:2])
    diff, red = 0, dict(home=0, away=0)
    edges = [(1, 0), (1, 15), (1, 30), (1, 45), (2, 0), (2, 15), (2, 30), (2, 45)]
    def add(half, m0, m1, scorer):
        b = bin_of(half, m0)
        ex = (m1 - m0) if b not in (3, 7) else (m1 - m0) / (4.0 if b == 3 else 7.0)    # uzatma: mac basina 1 birim
        for s, lm, sg in (("home", lam[0], 1), ("away", lam[1], -1)):
            v = np.zeros(len(FEATS)); v[b] = 1
            si = state_idx(diff * sg)
            if si is not None: v[len(BINS) + si] = 1
            o = "away" if s == "home" else "home"
            v[-3], v[-2], v[-1] = min(red[s], 3), min(red[o], 3), s == "home"
            X.append(v); y.append(float(scorer == s)); off.append(np.log(lm)); expo.append(max(ex, 0))
    for i, (h, m0) in enumerate(edges):
        end = m0 + 15 if m0 < 45 else 45 + (4.0 if h == 1 else 7.0); cur = m0
        for (eh, em, k, s) in [z for z in ev if z[0] == h and (m0 <= z[1] < m0 + 15 if m0 < 45 else z[1] >= 45)]:
            em = min(max(em, cur + 1e-3), end - 1e-3) if end - cur > 2e-3 else cur
            add(h, cur, em, s if k == "g" else None); cur = em
            if k == "g": diff += 1 if s == "home" else -1
            elif s: red[s] += 1
        add(h, cur, end, None)
X, y, off, expo = map(np.array, (X, y, off, expo)); expo = np.maximum(expo, 1e-9)
pen = np.array([0.] * 8 + [2.] * 7)
def nll(b):
    eta = X @ b + off; mu = np.exp(eta) * expo
    return mu.sum() - (y * eta).sum() + (pen * b * b).sum(), X.T @ (mu - y) + 2 * pen * b
b = minimize(nll, [-4.5] * 8 + [0.] * 7, jac=True, method="BFGS").x
mu = np.exp(X @ b + off) * expo; se = np.sqrt(np.diag(np.linalg.inv((X.T * mu) @ X + 2 * np.diag(pen))))
print(f"egitim maci {n}, eslesmeyen {miss}, gol {int(y.sum())}")
coef = dict(zip(FEATS, b))
for k, v, s in zip(FEATS, b, se): print(f"  {k:8s} {v:+.3f} ± {s:.3f}   x{np.exp(v):.3f}")

# uzatma sureleri
L1, L2 = [], []
S = {e["espn_id"]: e for e in espn}
for f in glob.glob(str(D / "events/*.json")):
    e = S[pathlib.Path(f).stem]
    if season(e["ko"]) != 2025: continue
    k = {z["type"]: z["wall"] for z in json.load(open(f)) if z["type"] in ("kickoff", "halftime", "start-2nd-half", "end-regular-time") and z["wall"]}
    if len(k) < 4 or not -300 < k["kickoff"] - e["ko"] < 1200: continue
    a, c = (k["halftime"] - k["kickoff"]) / 60 - 45, (k["end-regular-time"] - k["start-2nd-half"]) / 60 - 45
    if 0 <= a < 15 and 0 <= c < 20: L1.append(a); L2.append(c)
L2 = np.array(L2); a1, a2 = float(np.mean(L1)), float(L2.mean())
resid = [float((L2[L2 > s] - s).mean()) if (L2 > s).sum() >= 15 else 1.0 for s in range(15)]
print(f"uzatma ornegi {len(L2)}: ilk yari {a1:.1f} dk, ikinci yari {a2:.1f} dk; kalan:", np.round(resid, 1))
coef["s1"] -= np.log(a1); coef["s2"] -= np.log(a2)       # mac basina -> dakika basina
json.dump(dict(coef=coef, a1=a1, a2=a2, resid2=resid, n_train=n), open(PARAMS, "w"), indent=1)
