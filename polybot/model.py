"""Canli mac modeli: zamana, skor durumuna ve kirmizi karta bagli Poisson gol sureci.

Saat ekseni 'oynanan dakika': ilk yari 0..45+A1, ikinci yari 45..90+A2. A1/A2 beklenen uzatma sureleridir.
Kazanma olasiliklari skor farki uzerinde geriye dogru dinamik programlama ile hesaplanir (simulasyon yok).
"""
import json, pathlib
import numpy as np

MAXD = 8
D = np.arange(-MAXD, MAXD + 1)
BINS = ["b0", "b15", "b30", "s1", "b45", "b60", "b75", "s2"]     # s1, s2: uzatmalar
STATE = ["trail1", "trail2", "lead1", "lead2"]
FEATS = BINS + STATE + ["red_own", "red_opp", "home"]
PARAMS = pathlib.Path(__file__).with_name("params.json")

def bin_of(half, m):
    """half: 1/2, m: yaridaki dakika (0'dan)."""
    if half == 1:
        return 3 if m >= 45 else int(m // 15)
    return 7 if m >= 45 else 4 + int(m // 15)

def state_idx(diff):
    return None if diff == 0 else (0 if diff == -1 else 1 if diff < 0 else 2 if diff == 1 else 3)

class InPlayModel:
    def __init__(self, params=None):
        p = params or json.load(open(PARAMS))
        self.c = p["coef"]; self.a1, self.a2 = p["a1"], p["a2"]
        self.resid2 = p["resid2"]                   # 90+s aninda beklenen kalan uzatma (dk)
        # her adim: (yari, baslangic dakikasi, sure)
        n1, n2 = int(np.ceil(self.a1)), int(np.ceil(self.a2))
        self.steps = [(1, m, 1.0) for m in range(45)] + [(1, 45 + i, self.a1 / n1) for i in range(n1)] \
                   + [(2, m, 1.0) for m in range(45)] + [(2, 45 + i, self.a2 / n2) for i in range(n2)]
        self.n1 = 45 + n1; self.ns2 = n2
        self.base = np.array([np.exp(self.c[BINS[bin_of(h, m)]]) * dt for h, m, dt in self.steps])
        s = np.array([0 if state_idx(d) is None else self.c[STATE[state_idx(d)]] for d in D])
        self.sh = np.exp(s + self.c["home"]); self.sa = np.exp(s[::-1])

    def table(self, lh, la, rh=0, ra=0):
        """V[k, d, sonuc]: k. adimin basinda, fark d iken P(ev, ber, dep)."""
        rh, ra = min(rh, 3), min(ra, 3)
        mh = lh * np.exp(self.c["red_own"] * rh + self.c["red_opp"] * ra) * self.sh
        ma = la * np.exp(self.c["red_own"] * ra + self.c["red_opp"] * rh) * self.sa
        n = len(self.steps)
        V = np.zeros((n + 1, len(D), 3))
        V[n, D > 0, 0] = 1; V[n, D == 0, 1] = 1; V[n, D < 0, 2] = 1
        for k in range(n - 1, -1, -1):
            r = self.base[k]; h, a = mh * r, ma * r
            q = -np.expm1(-(h + a)); w = h / (h + a)
            nx = V[k + 1]
            up = np.vstack([nx[1:], nx[-1:]]); dn = np.vstack([nx[:1], nx[:-1]])
            V[k] = nx * (1 - q)[:, None] + up * (q * w)[:, None] + dn * (q * (1 - w))[:, None]
        return V

    def solve(self, ph, pd, pa, tol=1e-6):
        """Mac oncesi (marjsiz) 1X2 olasiligini birebir ureten gol beklentileri."""
        s = ph + pd + pa; ph, pa = ph / s, pa / s
        x = np.log([1.5 * (ph / pa) ** 0.3, 1.2 * (pa / ph) ** 0.3])
        f = lambda x: self.table(*np.exp(x))[0, MAXD][[0, 2]] - (ph, pa)
        y = f(x)
        for _ in range(25):
            if np.abs(y).max() < tol: break
            J = np.column_stack([(f(x + e) - y) / 1e-4 for e in (np.array([1e-4, 0]), np.array([0, 1e-4]))])
            step = np.linalg.solve(J, -y); step *= min(1, 0.5 / np.abs(step).max())
            x = x + step; y = f(x)
        if np.abs(y).max() > 1e-3 or not (0.05 < np.exp(x).min() and np.exp(x).max() < 8):
            raise ValueError("lambda cozulemedi")
        return tuple(np.exp(x))

    def pos(self, half, m):
        """(yari, yaridaki dakika) -> kesirli adim konumu."""
        if half == 1:
            return min(m, 45) if m <= 45 else min(45 + (m - 45) / self.a1 * (self.n1 - 45), self.n1 - 0.25)
        if m <= 45:
            return self.n1 + max(m, 0)
        s = m - 45                                   # uzatmada kalan beklenen sure deneyseldir
        left = float(np.interp(s, range(len(self.resid2)), self.resid2))
        return len(self.steps) - min(left / self.a2, 1.0) * self.ns2

    def prob(self, V, half, m, diff):
        k = self.pos(half, m); i = min(int(k), len(self.steps) - 1); w = min(k - i, 1.0)
        d = int(np.clip(diff, -MAXD, MAXD)) + MAXD
        return (1 - w) * V[i, d] + w * V[i + 1, d]
