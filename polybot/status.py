"""Rapor ve erisim kontrolu: hem komut satiri hem web paneli kullanir."""
import asyncio, json, sqlite3, time
K_TR = ("ev", "beraberlik", "deplasman")

def connect(db):
    c = sqlite3.connect(db, timeout=15); c.row_factory = sqlite3.Row; return c

def meta(c, key):
    r = c.execute("select val from meta where key=?", (key,)).fetchone(); return r[0] if r else None

def summary(c):
    rows = [dict(r) for r in c.execute("select * from positions order by ts")]; cl = [r for r in rows if r["status"] == "closed"]
    st = sum(r["shares"] * r["price"] + r["fee"] for r in cl); pnl = sum(r["pnl"] for r in cl)
    m = [r["mark10"] - r["price"] - r["fee"] / r["shares"] for r in rows if r["mark10"] is not None]; edge = None
    if len(m) > 1:
        a = sum(m) / len(m); s = (sum((x - a) ** 2 for x in m) / (len(m) - 1) / len(m)) ** .5; edge = dict(n=len(m), cent=100 * a, pm=196 * s, ok=len(m) >= 200 and a > 1.96 * s)
    b0 = float(meta(c, "bankroll") or 0)
    return dict(start=b0, equity=b0 + pnl, pnl=pnl, closed=len(cl), total=len(rows), roi=pnl / st if st else None, edge=edge), rows

def goal_lags(c):
    """Ayni skoru iki kaynagin gorme farki (sn): arti = ESPN daha gec."""
    seen, first = {}, set()
    for r in c.execute("select ts,src,pm_id,hg,ag from feed order by ts"):
        k = (r["pm_id"], r["src"])
        if k not in first: first.add(k); seen.setdefault((r["pm_id"], r["hg"], r["ag"]), {})[r["src"]] = None; continue   # ilk gorulen skorun zamani bilinmez
        seen.setdefault((r["pm_id"], r["hg"], r["ag"]), {}).setdefault(r["src"], r["ts"])
    return [v["espn"] - v["pm"] for v in seen.values() if v.get("espn") and v.get("pm")]

def report_text(db):
    c = connect(db); s, rows = summary(c); f = lambda t: time.strftime("%d.%m %H:%M:%S", time.gmtime(t)); out = [f"Polymarket botu raporu (sanal para), {f(time.time())} UTC"]
    hb = float(meta(c, "heartbeat") or 0); out.append(f"son yaşam işareti {time.time() - hb:.0f} sn önce, duraklatıldı: {'evet' if meta(c, 'paused') == '1' else 'hayır'}")
    out.append(f"işlem {s['total']} (kapanan {s['closed']}), kasa {s['equity']:.2f}, K/Z {s['pnl']:+.2f}" + (f", getiri %{100 * s['roi']:.1f}" if s["roi"] is not None else ""))
    if s["edge"]: out.append(f"10 dk sonraki fiyata göre net avantaj: hisse başına {s['edge']['cent']:+.2f} ± {s['edge']['pm']:.2f} sent (%95), {'umut verici' if s['edge']['ok'] else 'KANITLANMADI'}")
    out.append("\nİŞLEMLER")
    for r in rows[-40:]: out.append(f"{f(r['ts'])} {r['slug']} {r['side']} {K_TR[r['k']]} {r['shares']:.1f} @ {r['price']:.3f} q={r['q']:.3f} 1dk={r['mark1']} 10dk={r['mark10']} {r['status']} {'' if r['pnl'] is None else format(r['pnl'], '+.2f')}")
    out.append("\nMAÇ KAYITLARI (fiyat satırı, olasılığı dolu, defteri dolu, ilk-son)")
    for r in c.execute("select q.pm_id, m.slug, count(*) n, count(q.p) p, sum(q.bid is not null and q.ask is not null) b, min(q.ts) a, max(q.ts) z from quotes q left join matches m using(pm_id) group by q.pm_id order by a desc limit 30"):
        out.append(f"{r['slug'] or r['pm_id']}: {r['n']}, %{100 * r['p'] / r['n']:.0f}, %{100 * r['b'] / r['n']:.0f}, {f(r['a'])} - {f(r['z'])}")
    lg = sorted(goal_lags(c)); out.append(f"\nGOL GECİKMESİ (ESPN eksi Polymarket, sn): {[round(x) for x in lg] or 'veri yok'}")
    out.append("\nSKOR AKIŞI"); out += [f"{f(r['ts'])} {r['src']} {r['pm_id']} {r['half']}/{r['minute']} {r['hg']}-{r['ag']} kk {r['rh']}-{r['ra']} {r['status']}" for r in
             c.execute("select * from feed f where not exists(select 1 from feed g where g.pm_id=f.pm_id and g.src=f.src and g.hg=f.hg and g.ag=f.ag and g.status is f.status and g.ts<f.ts) order by ts desc limit 60")][::-1]
    out.append("\nGÜNLÜK"); out += [f"{f(r['ts'])} {r['slug'] or ''} {r['msg']}" for r in c.execute("select l.ts, m.slug, l.msg from log l left join matches m using(pm_id) order by l.ts desc limit 200")][::-1]
    c.close(); return "\n".join(out)

def checks():
    """Yalnizca okur. Donus: [(ad, tamam, hata)]"""
    import websockets
    from .http import get_json
    from .live import WS_MK, WS_SP
    from .sources import CLOB, DATA, ESPN, GAMMA
    async def ws(u):
        async with websockets.connect(u, open_timeout=15): pass
    def clock():
        d = abs(time.time() - float(get_json(f"{CLOB}/time", tries=2, timeout=15)))
        if d > 5: raise ValueError(f"sunucu saati {d:.0f} sn sapmış; NTP'yi aç")
    out = []
    for n, f in (("Polymarket pazarlar", lambda: get_json(f"{GAMMA}/events", {"limit": 1}, tries=2, timeout=15)), ("Polymarket veri", lambda: get_json(f"{DATA}/trades", {"limit": 1}, tries=2, timeout=15)),
                 ("ESPN skor", lambda: get_json(f"{ESPN}/eng.1/scoreboard", tries=2, timeout=15)), ("Emir defteri akışı", lambda: asyncio.run(ws(WS_MK))), ("Skor akışı", lambda: asyncio.run(ws(WS_SP))), ("Sunucu saati", clock)):
        try: f(); out.append((n, True, ""))
        except Exception as x: out.append((n, False, repr(x)[:160]))
    return out

def healthy(db):
    try: c = connect(db); v = meta(c, "heartbeat"); c.close()
    except sqlite3.Error: return False
    return bool(v) and time.time() - float(v) < 300
