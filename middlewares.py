import random
import logging
from typing import Optional
from scrapy import signals
from scrapy.http import HtmlResponse
import json
from pathlib import Path
import time
import os

try:
    from src.crawler.proxy_manager import get_proxy
except Exception:
    # proxy_manager may not be available in all runtimes; fall back to settings.PROXY_LIST
    get_proxy = None

try:
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT_AVAILABLE = True
except Exception:
    PLAYWRIGHT_AVAILABLE = False

logger = logging.getLogger(__name__)


class UserAgentMiddleware:
    """Rotate User-Agent from crawler config or a small default list."""
    def __init__(self, user_agents=None):
        self.user_agents = user_agents or [
            "LLM-Corpus-Crawler/1.0 (+https://example.org)",
            "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/115.0 Safari/537.36",
        ]

    @classmethod
    def from_crawler(cls, crawler):
        cfg_agents = crawler.settings.get('USER_AGENTS') or crawler.settings.get('USER_AGENT')
        inst = cls(user_agents=cfg_agents if isinstance(cfg_agents, list) else None)
        return inst

    def process_request(self, request, spider):
        ua = random.choice(self.user_agents)
        request.headers.setdefault(b'User-Agent', ua)
        # ensure Accept-Language to hint language preference from spider if set
        lang_pref = getattr(spider, 'preferred_language', None)
        if lang_pref:
            request.headers.setdefault(b'Accept-Language', lang_pref)


class ProxyMiddleware:
    """Rotate proxies from settings.PROXY_LIST. Supports basic http://host:port format."""
    def __init__(self, proxy_list=None):
        self.proxy_list = proxy_list or []

    @classmethod
    def from_crawler(cls, crawler):
        proxy_list = crawler.settings.get('PROXY_LIST', [])
        inst = cls(proxy_list=proxy_list)
        return inst

    def process_request(self, request, spider):
        proxy = None
        # prefer an external proxy manager if available
        try:
            if get_proxy:
                proxy = get_proxy()
        except Exception:
            proxy = None
        if not proxy:
            if not self.proxy_list:
                return
            proxy = random.choice(self.proxy_list)
        # support proxy with scheme
        if proxy.startswith('http://') or proxy.startswith('https://'):
            request.meta['proxy'] = proxy
        else:
            request.meta['proxy'] = 'http://' + proxy


class CookieMiddleware:
    """Very small cookie jar persistence middleware."""
    def __init__(self, path: Optional[str] = None):
        self.path = Path(path or (Path.cwd() / 'data' / 'cookies.json'))
        self.jar = {}
        if self.path.exists():
            try:
                self.jar = json.loads(self.path.read_text(encoding='utf-8'))
            except Exception:
                self.jar = {}

    @classmethod
    def from_crawler(cls, crawler):
        p = Path(crawler.settings.get('COOKIES_PERSIST_PATH', 'data/cookies.json'))
        return cls(path=str(p))

    def process_request(self, request, spider):
        domain = request.url.split('/')[2] if '://' in request.url else None
        if domain and domain in self.jar:
            # set Cookie header if exists
            cookies = self.jar.get(domain, {})
            cookie_str = '; '.join(f"{k}={v}" for k, v in cookies.items())
            if cookie_str:
                request.headers.setdefault(b'Cookie', cookie_str)

    def process_response(self, request, response, spider):
        domain = request.url.split('/')[2] if '://' in request.url else None
        if domain:
            sc = response.headers.get('Set-Cookie')
            if sc:
                # naive parse: split on ; and take first k=v
                try:
                    if isinstance(sc, (list, tuple)):
                        sc = sc[0]
                    sc = sc.decode() if isinstance(sc, bytes) else sc
                    parts = sc.split(';')
                    kv = parts[0].split('=', 1)
                    if len(kv) == 2:
                        self.jar.setdefault(domain, {})[kv[0]] = kv[1]
                        # persist
                        self.path.parent.mkdir(parents=True, exist_ok=True)
                        self.path.write_text(json.dumps(self.jar, ensure_ascii=False), encoding='utf-8')
                except Exception:
                    pass
        return response


class CaptchaMiddleware:
    """Detect simple captcha/challenge pages and attempt remediation (placeholder for solver integration)."""
    def __init__(self, solver_api_key: Optional[str] = None):
        self.solver_api_key = solver_api_key

    @classmethod
    def from_crawler(cls, crawler):
        key = crawler.settings.get('CAPTCHA_API_KEY')
        return cls(solver_api_key=key)

    def process_response(self, request, response, spider):
        try:
            text = response.text.lower()
        except Exception:
            text = ''
        # heuristic checks
        if any(k in text for k in ('captcha', 'verify you are human', 'please enable javascript', 'access denied')) or response.status in (403, 429):
            logger.warning('可能遇到反爬挑战: %s %s', request.url, response.status)
            # If Playwright available, try rendering as a retry
            if PLAYWRIGHT_AVAILABLE:
                logger.info('尝试使用 Playwright 渲染页面以通过挑战')
                req = request.copy()
                req.meta['render_js'] = True
                return req
            # else, log and drop or retry later
            return request
        return response


class JSRendererMiddleware:
    """Use Playwright to render JS-heavy pages when request.meta['render_js'] is True."""
    def process_request(self, request, spider):
        if not PLAYWRIGHT_AVAILABLE:
            return None
        if not request.meta.get('render_js'):
            return None
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
                page.goto(request.url, timeout=30000)
                page.wait_for_load_state('networkidle', timeout=30000)
                content = page.content()
                response = HtmlResponse(url=request.url, body=content.encode('utf-8'), encoding='utf-8', request=request)
                browser.close()
                return response
        except Exception as e:
            logger.exception('Playwright 渲染失败: %s', e)
            return None
