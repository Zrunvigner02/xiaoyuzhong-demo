"""Run full pipeline: crawl -> extract -> clean -> save to MySQL"""
import asyncio
from pathlib import Path
import json
from urllib.parse import urlparse
from src.crawler.fetcher import fetch_many
from src.crawler.extractor import extract_text
from src.cleaner.cleaner import clean_text
from src.db.mysql import load_db_config, init_schema, save_document
import time


def domain_of(url: str) -> str:
    try:
        return urlparse(url).netloc
    except Exception:
        return ""


async def crawl_urls(urls, cfg=None):
    return await fetch_many(urls, cfg=cfg)


def pipeline_run(langs_cfg_path: Path = Path("config/languages.json"), seeds_path: Path = Path("config/seeds_by_lang.json"), db_cfg_path: Path = Path("config/db.json"), concurrency: int = 8):
    langs_cfg = json.loads(langs_cfg_path.read_text(encoding="utf-8"))
    seeds_cfg = json.loads(seeds_path.read_text(encoding="utf-8"))
    db_cfg = load_db_config(db_cfg_path)

    # init db
    init_schema(db_cfg)

    # prepare seeds per language
    for lang_code, meta in langs_cfg.items():
        seeds = seeds_cfg.get(lang_code) or seeds_cfg.get("default") or []
        if not seeds:
            continue
        print(f"Crawling seed list for {lang_code}: {seeds}")
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        # pass crawler config
        from pathlib import Path
        cfg_path = Path("config/crawler.json")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        fetched = loop.run_until_complete(crawl_urls(seeds, cfg=cfg))
        loop.close()

        for url, html in fetched.items():
            if not html:
                continue
            text = extract_text(html)
            if not text:
                continue
            # use short language code for detection (e.g., 'ace' from 'ace_Latn')
            short_code = lang_code.split("_")[0]
            script_name = meta.get("script")
            script_regex = None
            # map common scripts
            from src.cleaner.cleaner import SCRIPT_RANGES
            if script_name:
                script_regex = SCRIPT_RANGES.get(script_name)

            cleaned = clean_text(text, target_lang=short_code, script_expect_regex=script_regex, conf_threshold=0.8)
            paras = cleaned.get("paragraphs", [])
            if not paras:
                continue
            dom = domain_of(url)
            try:
                save_document(db_cfg, url=url, domain=dom, lang=lang_code, paragraphs=paras)
            except Exception as e:
                print(f"DB save failed for {url}: {e}")
            time.sleep(0.2)


if __name__ == "__main__":
    pipeline_run()
