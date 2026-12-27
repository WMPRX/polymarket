"""Model mi piyasa mi daha iyi tahmin ediyor? Kullanim: evaluate.py 2025"""
import sys, pathlib, json
import numpy as np, pandas as pd
from scipy.optimize import minimize
D = pathlib.Path(__file__).resolve().parents[1] / "data"
df = pd.read_pickle(D / f"snap{sys.argv[1]}.pkl")
df["mid"] = (df.bid + df.ask) / 2
df = df[df.mid.notna() & ((df.ask - df.bid).abs() <= .06)].copy()
if 'temiz' in sys.argv: df = df[(df.rng <= .05) & (df.since >= 300)].copy()
ll = lambda p, y: -(y * np.log(p) + (1 - y) * np.log(1 - p))
cl = lambda p: np.clip(p, .003, .997); lg = lambda p: np.log(cl(p) / (1 - cl(p)))
def boot(d, w):        # mac bazinda bootstrap (ayni macin satirlari bagimsiz degildir)
    g = d.groupby("id")[w].agg(["sum", "size"]).values; r = np.random.default_rng(0)
    ix = r.integers(0, len(g), (2000, len(g))); s = g[ix].sum(1); return np.percentile(s[:, 0] / s[:, 1], [2.5, 97.5])
print(f"{df.id.nunique()} mac, {len(df)} gozlem")
for c in ("pre", "p0", "p30", "p60", "p120", "mid"):
    print(f"  {c:5s} logloss {ll(cl(df[c]), df.y).mean():.4f}  brier {((df[c]-df.y)**2).mean():.4f}")
for c in ("p0", "p30", "p60"):
    df["x"] = ll(cl(df[c]), df.y) - ll(cl(df.mid), df.y); a, b = boot(df, "x")
    print(f"  {c} - piyasa logloss farki {df.x.mean():+.4f}  %95 [{a:+.4f}, {b:+.4f}]  (eksi = model iyi)")
print("kalibrasyon p30:"); b = pd.cut(df.p30, np.linspace(0, 1, 11))
print(df.groupby(b, observed=True).agg(n=("y", "size"), model=("p30", "mean"), piyasa=("mid", "mean"), gercek=("y", "mean")).round(3).to_string())
def fit(d, c):
    X = np.column_stack([lg(d[c]), lg(d.mid)]); y = d.y.values
    f = lambda w: np.logaddexp(0, X @ w).sum() - (y * (X @ w)).sum()
    return minimize(f, [.3, .7]).x
ids = df.id.unique(); r = np.random.default_rng(1); grp = {i: g for i, g in df[df.t % 300 < 60].groupby("id")}
print("karisim agirligi (model, piyasa); mac bazinda bootstrap:")
for c in ("p0", "p30", "p60"):
    w = fit(df, c); bs = np.array([fit(pd.concat([grp[i] for i in r.choice(list(grp), len(grp))]), c) for _ in range(40)])
    print(f"  {c}: model {w[0]:+.3f} ± {bs[:,0].std():.3f}   piyasa {w[1]:+.3f} ± {bs[:,1].std():.3f}")
