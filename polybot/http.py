import time, threading
import requests

_local = threading.local()
_lock = threading.Lock()
_next = {}
# saniyedeki en fazla istek (nazik kullanim); ESPN resmi olmayan bir uc noktadir
RATE = {"site.api.espn.com": 4.0, "gamma-api.polymarket.com": 10.0, "data-api.polymarket.com": 24.0}

def _throttle(url):
    host = url.split("/")[2]
    gap = 1.0 / RATE.get(host, 5.0)
    with _lock:
        t = max(time.monotonic(), _next.get(host, 0.0))
        _next[host] = t + gap
    time.sleep(max(0.0, t - time.monotonic()))

def session():
    if not hasattr(_local, "s"):
        _local.s = requests.Session()
    return _local.s

def get_json(url, params=None, tries=6, timeout=30):
    """GET + ustel geri cekilme. 4xx (429 haric) hemen hata verir."""
    err = None
    for i in range(tries):
        _throttle(url)
        try:
            r = session().get(url, params=params, timeout=timeout)
            if r.ok:
                return r.json()
            err = f"HTTP {r.status_code}: {r.text[:200]}"
            if 400 <= r.status_code < 500 and r.status_code not in (408, 425, 429):
                raise ValueError(f"{url} {params} -> {err}")
        except (requests.RequestException, requests.JSONDecodeError) as e:
            err = repr(e)
        time.sleep(min(30, 0.7 * 2 ** i))
    raise RuntimeError(f"{url} {params} -> {err}")
