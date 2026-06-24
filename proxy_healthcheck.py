"""Check proxies listed in config/crawler.json or PROXY_LIST env var and report healthy ones."""
import json
from pathlib import Path
import os
import httpx

def load_proxies():
    env = os.environ.get('PROXY_LIST')
    if env:
        return [p.strip() for p in env.split(',') if p.strip()]
    cfgp = Path('config/crawler.json')
    if cfgp.exists():
        try:
            j = json.loads(cfgp.read_text(encoding='utf-8'))
            return j.get('proxies', []) or []
        except Exception:
            return []
    return []

def check_proxy(proxy: str, timeout: float = 8.0) -> bool:
    # proxy expected http://host:port or host:port
    if not proxy.startswith('http'):
        proxy_uri = 'http://' + proxy
    else:
        proxy_uri = proxy
    try:
        with httpx.Client(proxies={"http://": proxy_uri, "https://": proxy_uri}, timeout=timeout) as c:
            r = c.get('https://httpbin.org/ip')
            return r.status_code == 200
    except Exception:
        return False

def main():
    proxies = load_proxies()
    if not proxies:
        print('No proxies found in env or config')
        return
    healthy = []
    for p in proxies:
        ok = check_proxy(p)
        print(p, 'OK' if ok else 'FAIL')
        if ok:
            healthy.append(p)
    print('\nHealthy proxies:', healthy)

if __name__ == '__main__':
    main()
