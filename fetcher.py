import asyncio
import random
import httpx
from typing import Dict, List, Optional
import os
import time
from urllib.parse import urlparse
from urllib import robotparser
from pathlib import Path

# Browser-like headers pool
BROWSER_HEADERS = [
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Cache-Control": "max-age=0",
    },
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    },
    {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    },
    {
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
    },
    {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
        "Accept-Language": "en-US,en;q=0.5",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
    },
]


class CircuitBreaker:
    """Simple circuit breaker to avoid hammering failing domains"""
    def __init__(self, threshold: int = 5, cooldown: int = 300):
        self._failures: Dict[str, int] = {}
        self._paused_until: Dict[str, float] = {}
        self.threshold = threshold
        self.cooldown = cooldown

    def record_failure(self, domain: str):
        self._failures[domain] = self._failures.get(domain, 0) + 1
        if self._failures[domain] >= self.threshold:
            self._paused_until[domain] = time.monotonic() + self.cooldown

    def record_success(self, domain: str):
        self._failures.pop(domain, None)
        self._paused_until.pop(domain, None)

    def is_paused(self, domain: str) -> bool:
        until = self._paused_until.get(domain)
        if until is None:
            return False
        if until <= time.monotonic():
            self._paused_until.pop(domain, None)
            self._failures[domain] = 0
            return False
        return True


class DomainRateLimiter:
    """Rate limiter per domain"""
    def __init__(self):
        self._last_request: Dict[str, float] = {}

    async def wait(self, domain: str, delay: float):
        last = self._last_request.get(domain, 0)
        wait_time = max(0, delay - (time.monotonic() - last))
        if wait_time > 0:
            await asyncio.sleep(wait_time)
        self._last_request[domain] = time.monotonic()

import json

def load_config() -> Dict:
    """Load configuration from crawler.json"""
    config_path = Path(__file__).parent.parent.parent / "config" / "crawler.json"
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"Error loading config: {str(e)}")
        return {}

def log_debug(cfg: Dict, message: str):
    """Helper function for debug logging"""
    if cfg.get('debug', False):
        print(f"[DEBUG] {message}")

def build_random_headers(referer: bool = True) -> Dict:
    """Build random headers mimicking a real browser"""
    base = random.choice(BROWSER_HEADERS)
    headers = base.copy()
    headers["Accept-Language"] = random.choice([
        "en-US,en;q=0.9", "zh-CN,zh;q=0.9", "fr-FR,fr;q=0.9", "de-DE,de;q=0.9"
    ])
    if referer and random.random() > 0.6:
        headers["Referer"] = random.choice([
            "https://www.google.com/",
            "https://www.bing.com/",
            "https://search.yahoo.com/"
        ])
    return headers

async def test_proxy(proxy: str) -> bool:
    """Test if a proxy is working with multiple test URLs"""
    test_urls = [
        "http://www.google.com",
        "http://www.bing.com",
        "http://www.github.com"
    ]
    timeout = 3.0  # Shorter timeout for testing
    
    for test_url in test_urls:
        try:
            async with httpx.AsyncClient(
                proxies={"http://": proxy, "https://": proxy},
                timeout=timeout,
                verify=False
            ) as test_client:
                resp = await test_client.get(test_url)
                if resp.status_code in (200, 301, 302):
                    return True
        except Exception:
            continue
    return False

async def fetch_with_backoff(client: httpx.AsyncClient, url: str, cfg: Dict) -> Optional[str]:
    """Fetch URL with exponential backoff and detailed error logging"""
    max_retries = cfg.get("max_retries", 6)  # Increased max retries
    backoff = cfg.get("initial_backoff", 1.0)
    timeout = cfg.get("request_timeout", 15)  # Reduced timeout
    
    for attempt in range(max_retries + 1):
        try:
            headers = build_random_headers()
            delay = random.uniform(0.5, 3.0) * (attempt + 1)
            await asyncio.sleep(delay)
            
            print(f"[FETCH] 尝试 {attempt+1}/{max_retries+1}: {url}")
            
            resp = await client.get(
                url,
                timeout=cfg.get("request_timeout", 30),
                headers=headers,
                follow_redirects=True
            )
            
            print(f"[FETCH] 响应状态码: {resp.status_code}, 内容长度: {len(resp.text) if resp.text else 0}")
            
            if resp.status_code == 200 and resp.text:
                min_length = cfg.get('min_content_length', 50)  # Reduced from 100 to 50
                if len(resp.text) < min_length:
                    print(f"[FETCH] 内容过短 ({len(resp.text)} < {min_length})")
                    raise Exception(f"Content too short ({len(resp.text)})")
                print(f"[FETCH] 成功获取: {url} ({len(resp.text)} 字符)")
                return resp.text
            elif resp.status_code in (301, 302, 303, 307, 308):
                print(f"[FETCH] 重定向: {resp.status_code} -> {resp.headers.get('location', 'unknown')}")
                return None
            elif resp.status_code == 403:
                print(f"[FETCH] 被禁止访问: {url} (HTTP 403)")
                return None
            elif resp.status_code == 429:
                print(f"[FETCH] 请求过多: {url} (HTTP 429)")
                return None
            elif resp.status_code == 503:
                print(f"[FETCH] 服务不可用: {url} (HTTP 503)")
                return None
            else:
                print(f"[FETCH] 未知状态码: {resp.status_code} for {url}")
                return None
                
        except httpx.ConnectError as e:
            print(f"[FETCH] 连接错误: {url} - {str(e)}")
            wait_time = backoff * (2 ** attempt) * random.uniform(0.5, 1.5)
            await asyncio.sleep(wait_time)
        except httpx.TimeoutException as e:
            print(f"[FETCH] 超时: {url} - {str(e)}")
            wait_time = backoff * (2 ** attempt) * random.uniform(0.5, 1.5)
            await asyncio.sleep(wait_time)
        except Exception as e:
            print(f"[FETCH] 错误: {url} - {str(e)}")
            wait_time = backoff * (2 ** attempt) * random.uniform(0.5, 1.5)
            await asyncio.sleep(wait_time)
            if attempt == max_retries:
                return None
    
    return None

async def fetch_many(urls: List[str], cfg: Dict = None) -> Dict[str, Optional[str]]:
    """Fetch multiple URLs with proxy support and rate limiting"""
    cfg = cfg or load_config()
    concurrency = max(1, min(int(cfg.get("concurrency", 4)), 8))
    per_domain_delay = max(0.5, float(cfg.get("per_domain_delay", 2.0)))
    user_agents = cfg.get("user_agents", [h["User-Agent"] for h in BROWSER_HEADERS])
    proxies = cfg.get("proxies", [])
    
    print(f"[FETCH] 开始爬取 {len(urls)} 个URL")
    print(f"[FETCH] 并发数: {concurrency}, 域延迟: {per_domain_delay}s")
    print(f"[FETCH] 代理配置: {proxies}")
    
    # Proxy handling
    proxy_pool = []
    if os.environ.get("HTTP_PROXY") or os.environ.get("HTTPS_PROXY"):
        print(f"[FETCH] 使用环境变量代理: HTTP_PROXY={os.environ.get('HTTP_PROXY')}, HTTPS_PROXY={os.environ.get('HTTPS_PROXY')}")
    else:
        proxy_pool = proxies.copy() if proxies else []
        if proxy_pool:
            # Test proxies before use
            working_proxies = []
            for proxy in proxy_pool:
                if await test_proxy(proxy):
                    working_proxies.append(proxy)
                    print(f"[FETCH] 代理可用: {proxy}")
                else:
                    print(f"[FETCH] 代理不可用: {proxy}")
            
            proxy_pool = working_proxies
            if proxy_pool:
                random.shuffle(proxy_pool)
                print(f"[FETCH] 可用代理: {proxy_pool}")
            else:
                print("[FETCH] 没有可用的代理，将不使用代理")

    results: Dict[str, Optional[str]] = {}
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    domain_limiter = DomainRateLimiter()
    circuit = CircuitBreaker(
        threshold=cfg.get("circuit_breaker_threshold", 5),
        cooldown=cfg.get("circuit_breaker_cooldown", 300)
    )

    # Configure transport for socks5 support
    transport = None
    if any(p.startswith("socks5") for p in proxy_pool):
        try:
            from httpx_socks import AsyncProxyTransport
            transport = AsyncProxyTransport.from_url(proxy_pool[0])
            print(f"[FETCH] 使用socks5代理: {proxy_pool[0]}")
        except ImportError:
            print("[FETCH] httpx_socks未安装，socks5代理将无法使用")

    async with httpx.AsyncClient(
        limits=limits,
        http2=bool(cfg.get("http2", False)),
        transport=transport,
        verify=False  # Disable SSL verification globally
    ) as client:
        sem = asyncio.Semaphore(concurrency)

        async def _fetch(u: str):
            async with sem:
                domain = urlparse(u).netloc
                if circuit.is_paused(domain):
                    print(f"[FETCH] 断路器已暂停: {domain}")
                    results[u] = None
                    return
                
                # Handle proxy
                if not transport and proxy_pool and not (os.environ.get("HTTP_PROXY") or os.environ.get("HTTPS_PROXY")):
                    proxy = random.choice(proxy_pool)
                    client.proxies = {"http://": proxy, "https://": proxy}
                    print(f"[FETCH] 使用代理: {proxy} for {u}")

                await domain_limiter.wait(domain, per_domain_delay * (1 + random.random() * 0.5))
                
                # Fetch content
                txt = await fetch_with_backoff(client, u, cfg)
                if txt:
                    circuit.record_success(domain)
                    results[u] = txt
                else:
                    circuit.record_failure(domain)
                    results[u] = None

        tasks = [_fetch(u) for u in urls]
        await asyncio.gather(*tasks)

    return results

def allow_by_robots(url: str, user_agent: str) -> bool:
    """Check if URL is allowed by robots.txt"""
    parsed = urlparse(url)
    base = f"{parsed.scheme}://{parsed.netloc}"
    rp = robotparser.RobotFileParser()
    rp.set_url(base + "/robots.txt")
    try:
        rp.read()
        return rp.can_fetch(user_agent, url)
    except Exception:
        return True  # if robots cannot be fetched, be conservative: allow

async def fetch_url(url: str, cfg: Optional[Dict] = None) -> Optional[str]:
    """Fetch a single URL"""
    results = await fetch_many([url], cfg)
    return results.get(url)
