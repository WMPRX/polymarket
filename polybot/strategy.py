"""Backtest ve canli sanal bot AYNI karar kodunu kullanir."""
from dataclasses import dataclass
import math

def fee(shares, price, rate):
    """Polymarket taker komisyonu (USDC): C * oran * p * (1-p)"""
    return round(shares * rate * price * (1 - price), 5)

def cost_per_share(price, rate):
    return price + rate * price * (1 - price)

def blend(p_model, mid, w_model, w_mkt):
    lg = lambda p: math.log(min(max(p, .003), .997) / (1 - min(max(p, .003), .997)))
    return 1 / (1 + math.exp(-(w_model * lg(p_model) + w_mkt * lg(mid))))

@dataclass
class Config:
    w_model: float = 0.5
    w_mkt: float = 0.5
    min_edge: float = 0.03         # komisyon SONRASI hisse basina en az beklenen kazanc
    max_spread: float = 0.04
    min_price: float = 0.08
    max_price: float = 0.92
    quiet_s: int = 300             # gol/kirmizi karttan sonra bu kadar bekle (VAR)
    max_range: float = 0.05        # son 5 dk fiyat araligi bundan genisse girme (VAR / feed'in gormedigi olay)
    min_minute: float = 2          # yari icinde
    max_minute2: float = 43        # ikinci yari bitimine dogru girme
    kelly: float = 0.25
    max_match: float = 0.01        # mac basina kasa payi
    max_open: float = 0.10         # ayni anda toplam acik risk
    daily_stop: float = 0.05       # gunluk zarar siniri
    cooldown_s: int = 600

def signal(cfg, p_model, bid, ask, rate, half, minute, since_event, range5):
    """Donus: None ya da (taraf 'YES'/'NO', olasilik, limit fiyat, avantaj). NO alis fiyati = 1 - bid."""
    if bid is None or ask is None or not (0 < bid <= ask + 1e-9 < 1) or ask - bid > cfg.max_spread + 1e-9: return None
    if range5 is None or range5 > cfg.max_range: return None
    if since_event < cfg.quiet_s or minute < cfg.min_minute or (half == 2 and minute > cfg.max_minute2) or (half == 1 and minute > 45): return None
    p = blend(p_model, (bid + ask) / 2, cfg.w_model, cfg.w_mkt)
    best = None
    for side, q, px in (("YES", p, ask), ("NO", 1 - p, 1 - bid)):
        e = q - cost_per_share(px, rate)
        if cfg.min_price <= px <= cfg.max_price and e >= cfg.min_edge and (best is None or e > best[3]):
            best = (side, q, limit_price(q, rate, cfg.min_edge), e)
    return best

def limit_price(q, rate, edge):
    """q - (x + rate*x*(1-x)) = edge denklemini saglayan en yuksek fiyat."""
    lo, hi = 0.0, 1.0
    for _ in range(40):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if q - cost_per_share(m, rate) >= edge else (lo, m)
    return lo

def stake(cfg, bankroll, q, price, rate, match_used, open_total):
    """Ceyrek Kelly + mac ve toplam risk siniri. Donus: USDC (komisyon dahil)."""
    c = cost_per_share(price, rate)
    f = max(0.0, (q - c) / (1 - c)) * cfg.kelly
    return max(0.0, min(f * bankroll, cfg.max_match * bankroll - match_used, cfg.max_open * bankroll - open_total))
