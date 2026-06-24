import scrapy
from scrapy_project.items import DocumentItem
from scrapy_redis.spiders import RedisSpider
from pathlib import Path
import json


class MultilangSpider(RedisSpider):
    name = "multilang"
    # redis key where seeds are pushed (JSON strings with url+lang)
    redis_key = 'scrapy:start_urls'

    def __init__(self, lang=None, *args, **kwargs):
        # if lang is provided, fall back to file-based start_urls (useful for local testing)
        super().__init__(*args, **kwargs)
        self.lang = lang
        if self.lang:
            repo_root = Path(__file__).resolve().parents[3]
            seeds_file = repo_root.joinpath('config/seeds_by_lang.json')
            seeds_map = {}
            if seeds_file.exists():
                try:
                    seeds_map = json.loads(seeds_file.read_text(encoding='utf-8'))
                except Exception:
                    seeds_map = {}
            self.start_urls = seeds_map.get(self.lang) or seeds_map.get('default') or []

    def make_request_from_data(self, data):
        # data is expected to be a JSON string like {'url':..., 'lang':...}
        try:
            if isinstance(data, bytes):
                data = data.decode('utf-8')
            obj = json.loads(data)
            url = obj.get('url')
            lang = obj.get('lang')
            req = scrapy.Request(url, dont_filter=True)
            req.meta['seed_lang'] = lang
            return req
        except Exception:
            return None

    def parse(self, response):
        # extract text and attach language from seed metadata if available
        from src.crawler.extractor import extract_text
        text = extract_text(response.text)
        lang_code = response.meta.get('seed_lang') or self.lang
        if text:
            item = DocumentItem()
            item['url'] = response.url
            item['text'] = text
            item['lang_code'] = lang_code
            yield item