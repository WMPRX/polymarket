"""Halka acik veri kaynaklari: ESPN (skor/olay), Polymarket Gamma (pazarlar), Data API (islemler)."""
import json, re, unicodedata
from datetime import datetime
from difflib import SequenceMatcher
from .http import get_json

GAMMA = "https://gamma-api.polymarket.com"
DATA = "https://data-api.polymarket.com/v2"
CLOB = "https://clob.polymarket.com"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer"

# kod: (ESPN lig, Polymarket seri id, Polymarket slug on eki)
LEAGUES = {
    "epl": ("eng.1", 10188), "lal": ("esp.1", 10193), "bun": ("ger.1", 10194),
    "sea": ("ita.1", 10203), "fl1": ("fra.1", 10195),
}

def ts(iso):
    if not iso:
        return None
    return int(datetime.fromisoformat(iso.strip().replace("Z", "+00:00").replace("+00", "+00:00").replace("+00:00:00", "+00:00")).timestamp())

# ---------- isim esleme ----------
_STOP = {"fc", "cf", "afc", "sc", "ac", "as", "ssc", "us", "rc", "cd", "ud", "rcd", "sv", "vfb", "vfl", "tsg", "fsv",
         "club", "de", "calcio", "1", "04", "05", "07", "1899", "1846", "1907", "1909", "1910", "1913", "bc", "ca",
         "hsc", "ogc", "losc", "sco", "aj", "osc", "stade", "real", "deportivo", "balompie", "cfc", "acf", "bv", "and"}
_ALIAS = {"olympique lyonnais": "lyon", "olympique de marseille": "marseille", "internazionale": "inter",
          "internazionale milano": "inter", "wolverhampton wanderers": "wolves", "paris saint germain": "psg",
          "bayern munchen": "bayern munich", "koln": "cologne", "hellas verona": "verona", "brestois 29": "brest",
          "stade brestois 29": "brest", "stade rennais": "rennes", "athletic": "athletic bilbao",
          "borussia monchengladbach": "gladbach", "manchester united": "manunited", "manchester city": "mancity"}

def norm(name):
    s = unicodedata.normalize("NFKD", name.replace("ø", "o").replace("ß", "ss")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    s = " ".join(s.split())
    toks = [t for t in s.split() if t not in _STOP] or s.split()
    core = " ".join(toks)
    return _ALIAS.get(core, _ALIAS.get(s, core))

def similarity(a, b):
    a, b = norm(a), norm(b)
    if a == b:
        return 1.0
    A, B = set(a.split()), set(b.split())
    tok = len(A & B) / min(len(A), len(B))
    return max(0.95 * tok, SequenceMatcher(None, a, b).ratio())

# ---------- ESPN ----------
def parse_espn_event(ev, league):
    c = ev["competitions"][0]
    side = {t["homeAway"]: t for t in c["competitors"]}
    if "home" not in side or "away" not in side:
        return None
    ids = {str(side[s]["id"]): s for s in side}
    goals, reds = [], []
    for d in c.get("details") or []:
        s = ids.get(str((d.get("team") or {}).get("id")))
        disp = (d.get("clock") or {}).get("displayValue", "")
        row = [s, (d.get("clock") or {}).get("value", 0.0), disp]
        if d.get("shootout"):
            continue
        if d.get("scoringPlay"):
            goals.append(row)          # ESPN 'team' = golu kazanan takim
        elif d.get("redCard"):
            reds.append(row)
    st = ev["status"]
    return dict(league=league, espn_id=ev["id"], ko=ts(ev["date"]), status=st["type"]["name"], state=st["type"]["state"],
                clock=st.get("clock"), display_clock=st.get("displayClock"), period=st.get("period"),
                home=side["home"]["team"]["displayName"], away=side["away"]["team"]["displayName"],
                hg=int(side["home"].get("score") or 0), ag=int(side["away"].get("score") or 0),
                home_id=str(side["home"]["id"]), away_id=str(side["away"]["id"]), goals=goals, reds=reds)

def espn_scoreboard(league, dates=None):
    p = {"limit": 300}
    if dates:
        p["dates"] = dates
    j = get_json(f"{ESPN}/{LEAGUES[league][0]}/scoreboard", p)
    out = (parse_espn_event(e, league) for e in j.get("events", []))
    return [x for x in out if x]

def espn_key_events(league, espn_id):
    j = get_json(f"{ESPN}/{LEAGUES[league][0]}/summary", {"event": espn_id})
    out = []
    for k in j.get("keyEvents") or []:
        out.append(dict(type=k["type"]["type"], scoring=bool(k.get("scoringPlay")), team=str((k.get("team") or {}).get("id")),
                        clock=(k.get("clock") or {}).get("value"), disp=(k.get("clock") or {}).get("displayValue"),
                        period=(k.get("period") or {}).get("number"), wall=ts(k.get("wallclock"))))
    return out

# ---------- Polymarket ----------
def parse_pm_event(e, league):
    """Uc yollu mac sonucu etkinligi -> {home,draw,away} token'lari."""
    if not re.fullmatch(rf"{league}-[a-z0-9]+-[a-z0-9]+-\d{{4}}-\d\d-\d\d", e.get("slug", "")) or len(e.get("markets", [])) != 3:
        return None
    if " vs" not in e["title"]:
        return None
    home, away = [x.strip() for x in re.split(r"\s+vs\.?\s+", e["title"], maxsplit=1)]
    mk = {}
    for m in e["markets"]:
        g = m.get("groupItemTitle") or m["question"]
        if g.lower().startswith("draw"):
            k = "draw"
        else:
            k = "home" if similarity(g, home) >= similarity(g, away) else "away"
        if k in mk:
            return None
        toks = json.loads(m["clobTokenIds"]) if m.get("clobTokenIds") else []
        if len(toks) != 2:
            return None
        fee = m.get("feeSchedule") or {}
        pr = json.loads(m["outcomePrices"]) if m.get("outcomePrices") else [None, None]
        mk[k] = dict(condition=m["conditionId"], yes=toks[0], no=toks[1], fee_rate=fee.get("rate", 0.0) if m.get("feesEnabled") else 0.0,
                     delay=m.get("secondsDelay") or 0, tick=float(m.get("orderPriceMinTickSize") or 0.01),
                     min_size=float(m.get("orderMinSize") or 5), final_yes=pr[0], volume=float(m.get("volume") or 0),
                     closed=bool(m.get("closed")), accepting=bool(m.get("acceptingOrders")))
    if set(mk) != {"home", "draw", "away"}:
        return None
    return dict(league=league, pm_id=str(e["id"]), slug=e["slug"], ko=ts(e["startTime"]), home=home, away=away,
                game_id=e.get("gameId"), score=e.get("score"), live=e.get("live"), ended=e.get("ended"),
                volume=float(e.get("volume") or 0), markets=mk)

def pm_events(league, closed, start_min=None, start_max=None):
    out, off = [], 0
    while True:
        p = dict(series_id=LEAGUES[league][1], closed=str(closed).lower(), limit=100, offset=off, order="startTime", ascending="true")
        if start_min: p["start_time_min"] = start_min
        if start_max: p["start_time_max"] = start_max
        j = get_json(f"{GAMMA}/events", p)
        out += [x for x in (parse_pm_event(e, league) for e in j) if x]
        if len(j) < 100:
            return out
        off += 100

def pm_trades(pm_id, since):
    """Etkinligin tum islemleri, yeniden eskiye; `since` oncesine gelince durur."""
    rows, p = [], dict(event_id=pm_id, limit=1000)
    while True:
        j = get_json(f"{DATA}/trades", p)
        rows += [(x["timestamp"], x["token_id"], x["side"], x["price"], x["size"]) for x in j["data"]]
        if not j["pagination"]["has_more"] or not j["data"] or j["data"][-1]["timestamp"] < since:
            return rows
        p = dict(event_id=pm_id, cursor=j["pagination"]["next_cursor"])

def link(espn, pms, max_dt=4 * 3600, min_sim=0.6):
    """ESPN ve Polymarket maclarini lig + zaman + iki takim adi ile esler. Donus: {pm_id: espn}"""
    out = {}
    for p in pms:
        best, bs = None, 0
        for e in espn:
            if e["league"] == p["league"] and abs(e["ko"] - p["ko"]) <= max_dt:
                s = min(similarity(e["home"], p["home"]), similarity(e["away"], p["away"]))
                if s > bs:
                    best, bs = e, s
        if bs >= min_sim:
            out[p["pm_id"]] = best
    return out
