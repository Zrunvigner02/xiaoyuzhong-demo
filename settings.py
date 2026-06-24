import os
import json
from pathlib import Path
BASE_DIR = os.path.dirname(os.path.dirname(__file__))

BOT_NAME = 'scrapy_project'

SPIDER_MODULES = ['scrapy_project.spiders']
NEWSPIDER_MODULE = 'scrapy_project.spiders'

# Obey robots.txt - disabled to access multilingual content freely
ROBOTSTXT_OBEY = False

# Configure maximum concurrent requests - reduce to avoid anti-crawl
CONCURRENT_REQUESTS = 4

# Configure a delay for requests for the same website - add jitter
DOWNLOAD_DELAY = 3
RANDOMIZE_DOWNLOAD_DELAY = True

# Disable cookies (enabled by default)
COOKIES_ENABLED = True

# Retry configuration
RETRY_ENABLED = True
RETRY_TIMES = 5
RETRY_HTTP_CODES = [429, 500, 502, 503, 504, 408, 403, 302, 301]

# Timeout configuration
DOWNLOAD_TIMEOUT = 30

# Default request headers - mimic real browser
DEFAULT_REQUEST_HEADERS = {
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
    'Accept-Encoding': 'gzip, deflate, br',
    'Accept-Language': 'en-US,en;q=0.9,zh-CN;q=0.8,zh;q=0.7',
    'Cache-Control': 'no-cache',
    'Connection': 'keep-alive',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Sec-Fetch-User': '?1',
    'Upgrade-Insecure-Requests': '1',
}

# User-Agent list - diverse real browser agents
USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:120.0) Gecko/20100101 Firefox/120.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:120.0) Gecko/20100101 Firefox/120.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Mobile/15E148 Safari/604.1",
    "Mozilla/5.0 (Linux; Android 14; Pixel 8 Pro) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36",
]

# AutoThrottle - auto-adjust crawl speed
AUTOTHROTTLE_ENABLED = True
AUTOTHROTTLE_START_DELAY = 5
AUTOTHROTTLE_MAX_DELAY = 60
AUTOTHROTTLE_TARGET_CONCURRENCY = 1.0
AUTOTHROTTLE_DEBUG = False

# Pipelines
ITEM_PIPELINES = {
    'scrapy_project.pipelines.CleanPipeline': 300,
    'scrapy_project.pipelines.DBPipeline': 800,
}

# If using scrapy-redis, user can enable these settings
# scrapy-redis distributed scheduler and dupefilter (uncomment to enable)
SCHEDULER = "scrapy_redis.scheduler.Scheduler"
DUPEFILTER_CLASS = "scrapy_redis.dupefilter.RFPDupeFilter"
SCHEDULER_PERSIST = True

# Redis connection (override via environment variable REDIS_URL)
import os
REDIS_URL = os.environ.get("REDIS_URL", "redis://127.0.0.1:6379")

# Downloader middlewares: add UA rotation and proxy rotation
DOWNLOADER_MIDDLEWARES = {
    'scrapy_project.middlewares.UserAgentMiddleware': 400,
    'scrapy_project.middlewares.ProxyMiddleware': 410,
    'scrapy.downloadermiddlewares.retry.RetryMiddleware': 550,
    'scrapy.downloadermiddlewares.redirect.RedirectMiddleware': 600,
}

# Proxy list source: try config/proxies (list) or environment PROXY_LIST (comma-separated)
PROXY_LIST = []
try:
    cfgp = Path(__file__).resolve().parents[3] / 'config' / 'crawler.json'
    if cfgp.exists():
        j = json.loads(cfgp.read_text(encoding='utf-8'))
        PROXY_LIST = j.get('proxies', []) or []
except Exception:
    PROXY_LIST = []
env_proxies = os.environ.get('PROXY_LIST')
if env_proxies:
    PROXY_LIST = [p.strip() for p in env_proxies.split(',') if p.strip()]

# Extension: log stats
EXTENSIONS = {
    'scrapy.extensions.logstats.LogStats': 100,
}

# Log level
LOG_LEVEL = 'INFO'
