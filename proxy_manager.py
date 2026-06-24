"""Manage proxy pool: load proxies, health-check, and provide a random healthy proxy."""
import json
from pathlib import Path
import random
import httpx
import time

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / 'config' / 'crawler.json'
HEALTHY_FILE = ROOT / 'data' / 'proxies' / 'healthy.txt'

def load_proxies():
    if CFG.exists():
        try:
            j = json.loads(CFG.read_text(encoding='utf-8'))
            return j.get('proxies', []) or []
        except Exception:
            return []
    return []

def health_check_proxy(proxy, timeout=8.0):
    try:
        proxy_uri = proxy if proxy.startswith('http') else 'http://' + proxy
        with httpx.Client(proxies={"http://": proxy_uri, "https://": proxy_uri}, timeout=timeout) as c:
            r = c.get('https://httpbin.org/ip')
            return r.status_code == 200
    except Exception:
        return False

def refresh_healthy_proxies():
    proxies = load_proxies()
    healthy = []
    for p in proxies:
        if health_check_proxy(p):
            healthy.append(p)
        time.sleep(0.1)
    HEALTHY_FILE.parent.mkdir(parents=True, exist_ok=True)
    HEALTHY_FILE.write_text('\n'.join(healthy), encoding='utf-8')
    return healthy

def get_proxy():
    # return random proxy from healthy file, refresh if missing
    if not HEALTHY_FILE.exists():
        healthy = refresh_healthy_proxies()
    else:
        healthy = [l.strip() for l in HEALTHY_FILE.read_text(encoding='utf-8').splitlines() if l.strip()]
        if not healthy:
            healthy = refresh_healthy_proxies()
    return random.choice(healthy) if healthy else None

if __name__ == '__main__':
    print('Refreshing healthy proxies...')
    print(refresh_healthy_proxies())
