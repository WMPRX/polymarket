"""Kullanim: backtest.py 2025 [w_model w_mkt esik gecikme]  - gercek islemlerle, guncel komisyonla (%5) sanal strateji."""
import sys, pathlib
import numpy as np, pandas as pd
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
D = pathlib.Path(__file__).resolve().parents[1] / "data"
RATE = .05
lg = lambda p: np.log(np.clip(p, .003, .997) / (1 - np.clip(p, .003, .997)))

def load(s):
    df = pd.read_pickle(D / f"snap{s}.pkl"); m = df.set_index(["id", "k", "t"]); m = ((m.bid + m.ask) / 2).dropna(); m = m[~m.index.duplicated()]
    v = np.full(len(df), np.nan)                              # girisden ~10 dk sonraki orta fiyat (avantajin dusuk gurultulu olcusu)
    for h in (600, 660, 540, 720):
        x = m.reindex(pd.MultiIndex.from_arrays([df.id, df.k, df.t + h])).values; v = np.where(np.isnan(v), x, v)
    df["m10"] = v; return df

def run(df, wm, wk, edge, dl, quiet=300, spread=.04, guard=.05, lo=.08, hi=.92, cooldown=600, mx=1, rate=RATE):
    d = df[(df.ask - df.bid <= spread + 1e-9) & (df.ask >= df.bid - 1e-9) & (df["min"] >= 2) & ~((df.half == 2) & (df["min"] > 43)) & ~((df.half == 1) & (df["min"] > 45))
           & ((df.since - dl) >= quiet) & (df.rng <= guard)]
    p = 1 / (1 + np.exp(-(wm * lg(d[f"p{dl}"]) + wk * lg((d.bid + d.ask) / 2))))
    out = []
    for side, q, px, f, z, win in (("YES", p, d.ask, d.fask, d.zask, d.y), ("NO", 1 - p, 1 - d.bid, 1 - d.fbid, d.zbid, 1 - d.y)):
        e = q - px - rate * px * (1 - px)
        ef = q - f - rate * f * (1 - f)                      # limit emir: dolum fiyati hala esigi sagliyorsa dolar
        m = (px >= lo) & (px <= hi) & (e >= edge)
        x = d.loc[m, ["id", "lg", "ko", "t", "k", "half", "min", "tonext"]].copy(); x["m10"] = d.m10[m] if side == "YES" else 1 - d.m10[m]
        x["side"], x["px"], x["f"], x["z"], x["win"], x["e"], x["filled"] = side, px[m], f[m], z[m], win[m], e[m], (ef[m] >= edge)
        out.append(x)
    s = pd.concat(out).sort_values(["t", "e"], ascending=[True, False])
    keep, last, cnt = [], {}, {}
    for r in s.itertuples():                                 # mac basina bekleme ve en fazla mx pozisyon
        if not r.filled or r.t - last.get(r.id, -10 ** 9) < cooldown or cnt.get(r.id, 0) >= mx: continue
        last[r.id] = r.t; cnt[r.id] = cnt.get(r.id, 0) + 1; keep.append(r.Index)
    b = s.loc[s.index.isin(keep)].drop_duplicates(["id", "t"]) if keep else s.iloc[:0]
    c = b.f + rate * b.f * (1 - b.f)
    b = b.assign(cost=c, roi=b.win / c - 1, mk=b.m10 - c)
    return b, len(s)

def summ(b):
    if len(b) < 5: return dict(n=len(b))
    g = b.groupby("id").roi.agg(["sum", "size"]).values; r = np.random.default_rng(0); ix = r.integers(0, len(g), (3000, len(g))); s = g[ix].sum(1); q = s[:, 0] / s[:, 1]
    return dict(n=len(b), mac=b.id.nunique(), roi=round(b.roi.mean() * 100, 1), lo=round(np.percentile(q, 2.5) * 100, 1), hi=round(np.percentile(q, 97.5) * 100, 1),
                isabet=round(b.win.mean() * 100, 1), ort_maliyet=round(b.cost.mean(), 3), beklenen=round(100 * (b.e / b.cost).mean(), 1), mk_n=int(b.mk.notna().sum()), mk_sent=round(100 * b.mk.mean(), 2), mk_pm=round(196 * b.mk.std() / max(b.mk.notna().sum(), 1) ** .5, 2), dolar=round((b.z * b.f).median()))

if __name__ == "__main__":
    df = load(sys.argv[1])
    if len(sys.argv) > 2:
        a = [float(x) for x in sys.argv[2:6]]; b, _ = run(df, a[0], a[1], a[2], int(a[3])); print(summ(b)); print(b.groupby("lg").roi.agg(["size", "mean"]).round(3)); sys.exit()
    rows = []
    for w in ((1, 0), (.5, .5), (.3, .7), (0, 1)):
        for dl in (30, 60):
            for e in (.01, .02, .03, .05): rows.append(dict(w=w, gecikme=dl, esik=e, **summ(run(df, *w, e, dl)[0])))
    print(pd.DataFrame(rows).to_string(index=False))
