"""Maker (limit emir, komisyonsuz) varyanti. Kullanim: backtest_maker.py 2025 [w_model w_mkt esik]"""
import sys
import numpy as np, pandas as pd
from backtest import load, summ, lg

def run(df, wm, wk, edge, dl=30, cooldown=600, mx=1):
    d = df[(df.ask - df.bid).between(-1e-9, .04 + 1e-9) & (df["min"] >= 2) & ~((df.half == 2) & (df["min"] > 43)) & ~((df.half == 1) & (df["min"] > 45)) & (df.since - dl >= 300) & (df.rng <= .05)]
    p = 1 / (1 + np.exp(-(wm * lg(d[f"p{dl}"]) + wk * lg((d.bid + d.ask) / 2)))); out = []
    for side, q, px, fl, win, m10 in (("YES", p, d.bid, d.mbid, d.y, d.m10), ("NO", 1 - p, 1 - d.ask, d["mask"], 1 - d.y, 1 - d.m10)):
        m = px.between(.08, .92) & (q - px >= edge); x = d.loc[m, ["id", "lg", "ko", "t", "k"]].copy()
        x["cost"], x["f"], x["filled"], x["win"], x["m10"], x["e"], x["z"] = px[m], px[m], fl[m], win[m], m10[m], (q - px)[m], 0; out.append(x)
    s = pd.concat(out).sort_values(["t", "e"], ascending=[True, False]); keep, last, cnt = [], {}, {}
    for j, r in enumerate(s.itertuples()):
        if r.t - last.get(r.id, -10 ** 9) < 60 or cnt.get(r.id, 0) >= mx: continue
        last[r.id] = r.t                                      # emir 60 sn defterde; dolmazsa yeniden denenir
        if r.filled: cnt[r.id] = cnt.get(r.id, 0) + 1; keep.append(j)
    b = s.iloc[keep]; return b.assign(roi=b.win / b.cost - 1, mk=b.m10 - b.cost)

if __name__ == "__main__":
    df = load(sys.argv[1])
    grid = [tuple(map(float, sys.argv[2:5]))] if len(sys.argv) > 4 else [(*w, e) for w in ((1, 0), (.5, .5), (0, 1)) for e in (0, .01, .02, .03, .05)]
    print(pd.DataFrame([dict(w=g[:2], esik=g[2], **summ(run(df, *g))) for g in grid]).drop(columns="dolar").to_string(index=False))
