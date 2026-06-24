from .fetcher import fetch_many
from .extractor import extract_text
from pathlib import Path
import json
import re
import asyncio
from datetime import datetime
from typing import List, Set, Optional
from urllib.parse import urljoin, urlparse


def is_wikipedia_url(url: str) -> bool:
    """Check if URL is a Wikipedia page"""
    parsed = urlparse(url)
    return parsed.netloc.endswith('wikipedia.org') and '/wiki/' in parsed.path


def get_wikipedia_api_url(url: str) -> Optional[str]:
    """Convert Wikipedia page URL to API URL for structured content extraction"""
    parsed = urlparse(url)
    if not is_wikipedia_url(url):
        return None
    lang = parsed.netloc.split('.')[0]
    title = parsed.path.split('/wiki/')[-1]
    return f"https://{lang}.wikipedia.org/w/api.php?action=query&prop=extracts&explaintext=1&redirects=1&titles={title}&format=json"


def extract_wikipedia_links(html: str, base_url: str) -> List[str]:
    """Extract internal Wikipedia links from a page with rate limiting"""
    links = set()
    pattern = r'href="(/wiki/[^"#:]+)"'
    for match in re.finditer(pattern, html):
        full_url = urljoin(base_url, match.group(1))
        if is_wikipedia_url(full_url) and ':' not in full_url.split('/')[-1]:
            links.add(full_url)
    return list(links)[:20]


async def deep_crawl_wikipedia(seed_urls: List[str], cfg: dict, target_lang: str = None, max_pages: int = 50) -> dict:
    """Deep crawl Wikipedia pages starting from seed URLs with API-first approach"""
    visited: Set[str] = set()
    to_visit: List[str] = list(seed_urls)
    results = {}
    
    # Adjust rate limiting for Wikipedia API (strict: max 3 concurrent, min 1s delay)
    wikipedia_cfg = cfg.copy()
    wikipedia_cfg.update({
        "concurrency": min(cfg.get("concurrency", 5), 3),
        "per_domain_delay": max(cfg.get("per_domain_delay", 2.0), 1.0)
    })
    
    while to_visit and len(visited) < max_pages:
        batch = to_visit[:wikipedia_cfg.get("concurrency", 3)]
        to_visit = to_visit[len(batch):]
        
        # Use API URLs for structured content extraction
        api_urls = [get_wikipedia_api_url(url) for url in batch]
        api_urls = [u for u in api_urls if u]
        
        fetched = await fetch_many(api_urls + batch, cfg=wikipedia_cfg)
        
        for url, content in fetched.items():
            if content is None or url in visited:
                continue
            
            visited.add(url)
            
            # Handle API response
            if 'api.php' in url:
                try:
                    data = json.loads(content)
                    pages = data.get('query', {}).get('pages', {})
                    for page in pages.values():
                        text = page.get('extract')
                        filename = page.get('title', 'unknown')
                        if text:
                            extracted = extract_text(text, target_lang=target_lang)
                            if extracted:
                                results[url] = extracted
                except Exception as e:
                    print(f"Error parsing Wikipedia API response: {str(e)}")
                    continue
            else:
                extracted = extract_text(content, target_lang=target_lang)
                if extracted:
                    results[url] = extracted
            
            # Discover new links from Wikipedia pages
            if is_wikipedia_url(url) and len(visited) < max_pages:
                new_links = extract_wikipedia_links(content, url)
                for link in new_links:
                    if link not in visited and link not in to_visit:
                        to_visit.append(link)
        
        # Strict rate limiting for Wikipedia
        await asyncio.sleep(1.0)
    
    return results


def crawl_seeds(seeds: List[str], out_dir: str = "data/raw", cfg: dict = None, target_lang: str = None, deep_crawl: bool = True):
    """Crawl given seed URLs and save raw extracted text as JSON files.
    
    Supports deep crawling of Wikipedia pages for richer content collection.
    Uses Wikipedia API by default for more reliable and efficient content extraction.

    Each output file contains:
    {
        "url": ...,
        "text": ...,
        "lang": ...,
        "source": ...,
        "timestamp": ...
    }
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    
    results = {}
    
    if deep_crawl and any(is_wikipedia_url(s) for s in seeds):
        # Deep crawl Wikipedia for richer content
        loop = asyncio.get_event_loop()
        results = loop.run_until_complete(
            deep_crawl_wikipedia(seeds, cfg=cfg, target_lang=target_lang, max_pages=50)
        )
    else:
        # Standard single-page crawl
        loop = asyncio.get_event_loop()
        fetched = loop.run_until_complete(fetch_many(seeds, cfg=cfg))
        
        for url, html in fetched.items():
            extracted = extract_text(html, target_lang=target_lang)
            if extracted:
                results[url] = extracted

    for url, extracted in results.items():
        if not extracted:
            continue
        
        extracted["timestamp"] = datetime.utcnow().isoformat()
        
        fname = out / (str(abs(hash(url))) + ".json")
        with open(fname, "w", encoding="utf-8") as f:
            json.dump(extracted, f, ensure_ascii=False)
    
    return len(results)


def crawl_all_languages(lang_map: dict, seeds_map: dict, out_dir: str = "data/raw", cfg: dict = None):
    """Crawl for all configured languages"""
    total_saved = 0
    for lang_code, seeds in seeds_map.items():
        if lang_code == "default":
            continue
        lang_info = lang_map.get(lang_code, {})
        print(f"Crawling {lang_code} - {lang_info.get('name', '')}")
        saved = crawl_seeds(seeds, out_dir=out_dir, cfg=cfg, target_lang=lang_code)
        total_saved += saved
        print(f"  Saved {saved} documents")
    return total_saved


if __name__ == "__main__":
    import sys
    
    cfg_path = Path("config/crawler.json")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    
    target_lang = cfg.get("target_lang")
    
    seeds = sys.argv[1:]
    if not seeds:
        seeds_path = Path("config/seeds.json")
        if seeds_path.exists():
            seeds_data = json.loads(seeds_path.read_text(encoding="utf-8"))
            seeds = seeds_data.get("urls", [])
            if not target_lang:
                target_lang = seeds_data.get("target_lang")
    
    if not seeds:
        print("Provide seed URLs as args or edit config/seeds.json")
    else:
        crawl_seeds(seeds, cfg=cfg, target_lang=target_lang)
