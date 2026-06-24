"""
Advanced crawler components for low-resource language corpus collection.
Implements anti-detection, deep crawling, language filtering, and data cleaning.
"""
import asyncio
import aiohttp
import random
import time
from typing import List, Dict, Optional, Set
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
import re
import langid
from pathlib import Path
import json
from datetime import datetime
from hashlib import sha1

from streamlit import logger


class AntiDetectionCrawler:
    """Advanced crawler with anti-detection, proxy rotation, and browser simulation"""
    
    def __init__(self, config: dict = None):
        self.config = config or {}
        from .proxy_manager import AdvancedProxyManager, BrowserSimulator, RetryStrategy
        
        # Initialize components
        self.proxy_manager = AdvancedProxyManager(config)
        self.browser_sim = BrowserSimulator()
        self.retry_strategy = RetryStrategy(
            max_retries=5,
            base_delay=2.0,
            max_delay=120.0
        )
        
        self.session = None
        self.domain_sessions: Dict[str, aiohttp.ClientSession] = {}
        
    async def __aenter__(self):
        """Async context manager entry with proxy and browser simulation"""
        # Get proxy configuration
        proxy_config = self.proxy_manager.get_proxy_config(strategy='most_reliable')
        
        # Create connector with proxy
        connector = aiohttp.TCPConnector(
            limit=20,
            ttl_dns_cache=300,
            enable_cleanup_closed=True,
            keepalive_timeout=30
        )
        
        timeout = aiohttp.ClientTimeout(
            total=60,
            connect=15,
            sock_read=15
        )
        
        # Get browser headers
        headers = self.browser_sim.get_headers()
        
        self.session = aiohttp.ClientSession(
            connector=connector,
            timeout=timeout,
            headers=headers,
            proxy=proxy_config.get('http') if proxy_config else None
        )
        return self
        
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit"""
        if self.session:
            await self.session.close()
    
    def get_headers(self, url: str = None) -> dict:
        """Generate realistic browser headers using BrowserSimulator"""
        return self.browser_sim.get_headers(url)
    
    async def fetch_with_retry(self, url: str, max_retries: int = 3) -> Optional[str]:
        """Fetch URL with retry logic and anti-detection"""
        if not self.session:
            async with AntiDetectionCrawler(self.config) as crawler:
                return await crawler._fetch(url, max_retries)
        else:
            return await self._fetch(url, max_retries)
    
    async def _fetch(self, url: str, max_retries: int) -> Optional[str]:
        """Internal fetch method with advanced anti-detection"""
        # Use retry strategy
        try:
            return await self.retry_strategy.retry(self._fetch_single, url)
        except Exception as e:
            logger.error(f"Failed to fetch {url} after {max_retries} retries: {e}")
            return None
    
    async def _fetch_single(self, url: str) -> Optional[str]:
        """Single fetch attempt with full anti-detection"""
        # Human-like delay
        await self.browser_sim.human_like_delay(0.5, 3.0)
        
        # Get fresh headers for this request
        headers = self.get_headers(url)
        
        # Rotate proxy if needed
        if not self.session or not self.session.proxy:
            # Session needs new proxy
            pass
        
        async with self.session.get(
            url,
            headers=headers,
            allow_redirects=True,
            ssl=False,
            timeout=aiohttp.ClientTimeout(total=60)
        ) as response:
            if response.status == 200:
                content = await response.text()
                
                # Validate content
                if '<html' in content.lower() or '<body' in content.lower():
                    # Mark proxy success
                    if self.session.proxy:
                        self.proxy_manager.mark_proxy_success(
                            self.session.proxy, 
                            0.5  # Placeholder, could measure actual time
                        )
                    return content
                elif len(content) > 1000:
                    if self.session.proxy:
                        self.proxy_manager.mark_proxy_success(
                            self.session.proxy, 
                            0.5
                        )
                    return content
                    
            elif response.status == 403:
                # Mark proxy as potentially blocked
                if self.session.proxy:
                    self.proxy_manager.mark_proxy_failed(self.session.proxy)
                # Trigger proxy rotation
                await self._rotate_proxy()
                raise Exception(f"403 Forbidden - possible blocking")
                
            elif response.status == 429:
                # Rate limited - mark proxy and wait
                if self.session.proxy:
                    self.proxy_manager.mark_proxy_failed(self.session.proxy)
                await asyncio.sleep(random.uniform(30, 60))
                raise Exception(f"429 Rate Limited")
            
            return None
    
    async def _rotate_proxy(self):
        """Rotate to a new proxy"""
        try:
            if self.session:
                await self.session.close()
            
            # Get new proxy
            proxy_config = self.proxy_manager.get_proxy_config(strategy='most_reliable')
            
            # Create new session with new proxy
            connector = aiohttp.TCPConnector(
                limit=20,
                ttl_dns_cache=300,
                enable_cleanup_closed=True
            )
            
            timeout = aiohttp.ClientTimeout(
                total=60,
                connect=15,
                sock_read=15
            )
            
            headers = self.browser_sim.get_headers()
            
            self.session = aiohttp.ClientSession(
                connector=connector,
                timeout=timeout,
                headers=headers,
                proxy=proxy_config.get('http') if proxy_config else None
            )
        except Exception as e:
            logger.error(f"Proxy rotation failed: {e}")


class DeepCrawler:
    """Deep crawler for discovering and crawling related pages"""
    
    def __init__(self, max_pages_per_site: int = 5, max_depth: int = 1):
        self.max_pages_per_site = max_pages_per_site
        self.max_depth = max_depth
        self.visited: Set[str] = set()
        
    def extract_links(self, html: str, base_url: str) -> List[str]:
        """Extract internal links from HTML"""
        links = set()
        try:
            soup = BeautifulSoup(html, 'html.parser')
            for a_tag in soup.find_all('a', href=True):
                href = a_tag['href']
                full_url = urljoin(base_url, href)
                parsed = urlparse(full_url)
                
                # Only include same-domain links
                base_domain = urlparse(base_url).netloc
                if parsed.netloc == base_domain:
                    # Filter out common non-content URLs
                    path = parsed.path.lower()
                    if not any(skip in path for skip in [
                        'index', 'home', 'about', 'contact', 'privacy', 'terms',
                        'login', 'register', 'search', 'tag', 'category', 'archive'
                    ]):
                        links.add(full_url)
        except Exception:
            pass
        
        return list(links)[:self.max_pages_per_site]
    
    async def deep_crawl(self, seed_urls: List[str], fetcher) -> Dict[str, str]:
        """Deep crawl from seed URLs"""
        results = {}
        to_visit = list(seed_urls)
        
        while to_visit and len(results) < self.max_pages_per_site * len(seed_urls):
            url = to_visit.pop(0)
            if url in self.visited:
                continue
            
            self.visited.add(url)
            html = await fetcher.fetch_with_retry(url)
            
            if html:
                results[url] = html
                
                # Extract and add new links if we haven't reached limit
                if len(results) < self.max_pages_per_site * len(seed_urls):
                    new_links = self.extract_links(html, url)
                    for link in new_links:
                        if link not in self.visited and link not in to_visit:
                            to_visit.append(link)
        
        return results


class LanguageFilter:
    """Filter content to ensure high target language ratio"""
    
    def __init__(self, target_lang: str, threshold: float = 0.95):
        self.target_lang = target_lang
        self.threshold = threshold
        self.seen_hashes: Set[str] = set()
        
    def detect_language(self, text: str) -> tuple:
        """Detect language with confidence"""
        try:
            lang, conf = langid.classify(text)
            return lang, conf
        except Exception:
            return None, 0.0
    
    def is_target_language(self, text: str) -> bool:
        """Check if text is in target language"""
        if not text or len(text.strip()) < 20:
            return False
            
        lang, conf = self.detect_language(text)
        
        # Check if detected language matches target
        if lang:
            # Exact match or base language match
            if lang == self.target_lang or lang.startswith(self.target_lang.split('_')[0]):
                return conf >= self.threshold
        
        return False
    
    def filter_paragraphs(self, paragraphs: List[str]) -> List[str]:
        """Filter paragraphs to ensure high target language ratio"""
        filtered = []
        target_count = 0
        total_count = 0
        
        for p in paragraphs:
            # Skip duplicates
            p_hash = sha1(p.encode('utf-8')).hexdigest()
            if p_hash in self.seen_hashes:
                continue
            self.seen_hashes.add(p_hash)
            
            # Check language
            if self.is_target_language(p):
                filtered.append(p)
                target_count += 1
            total_count += 1
        
        # If we have results, check ratio
        if filtered and total_count > 0:
            ratio = target_count / total_count
            # For low-resource languages, be more lenient
            if self.target_lang.endswith(('Arab', 'Tibt', 'Latn', 'Ethi', 'Cyrl')):
                return filtered
            # For other languages, ensure high ratio
            elif ratio >= self.threshold:
                return filtered
        
        return filtered


class DataCleaner:
    """Advanced data cleaning with deduplication and quality checks"""
    
    def __init__(self, target_lang: str):
        self.target_lang = target_lang
        self.global_seen: Set[str] = set()
        
    def clean_documents(self, documents: List[Dict]) -> List[Dict]:
        """Clean and deduplicate documents"""
        cleaned_docs = []
        
        for doc in documents:
            paragraphs = doc.get('paragraphs', [])
            if not paragraphs:
                continue
            
            # Extract text from paragraphs
            texts = [p.get('text', '') if isinstance(p, dict) else p for p in paragraphs]
            texts = [t for t in texts if t and len(t.strip()) > 30]
            
            if not texts:
                continue
            
            # Deduplicate
            unique_texts = []
            for text in texts:
                text_hash = sha1(text.encode('utf-8')).hexdigest()
                if text_hash not in self.global_seen:
                    self.global_seen.add(text_hash)
                    unique_texts.append(text)
            
            if unique_texts:
                cleaned_doc = {
                    'url': doc.get('url', ''),
                    'paragraphs': [{'text': t} for t in unique_texts],
                    'lang': self.target_lang,
                    'cleaned_at': datetime.now().isoformat()
                }
                cleaned_docs.append(cleaned_doc)
        
        return cleaned_docs
    
    def calculate_quality_metrics(self, documents: List[Dict]) -> Dict:
        """Calculate quality metrics for cleaned documents"""
        total_paras = 0
        total_chars = 0
        avg_para_len = 0
        
        for doc in documents:
            paras = doc.get('paragraphs', [])
            total_paras += len(paras)
            for p in paras:
                text = p.get('text', '') if isinstance(p, dict) else p
                total_chars += len(text)
        
        if total_paras > 0:
            avg_para_len = total_chars / total_paras
        
        return {
            'total_documents': len(documents),
            'total_paragraphs': total_paras,
            'total_characters': total_chars,
            'avg_paragraph_length': avg_para_len,
            'duplicates_removed': len(self.global_seen) - total_paras if len(self.global_seen) > total_paras else 0
        }


class CorpusBuilder:
    """Build and manage corpus from crawled data"""
    
    def __init__(self, output_dir: Path):
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.global_dedup: Set[str] = set()
        
    def add_document(self, lang_code: str, url: str, paragraphs: List[str]) -> bool:
        """Add a document to the corpus"""
        if not paragraphs:
            return False
        
        # Deduplicate paragraphs
        unique_paras = []
        for p in paragraphs:
            p_hash = sha1(p.encode('utf-8')).hexdigest()
            if p_hash not in self.global_dedup:
                self.global_dedup.add(p_hash)
                unique_paras.append(p)
        
        if not unique_paras:
            return False
        
        # Save to language-specific directory
        lang_dir = self.output_dir / lang_code
        lang_dir.mkdir(parents=True, exist_ok=True)
        
        doc_data = {
            'url': url,
            'lang': lang_code,
            'paragraphs': [{'text': p} for p in unique_paras],
            'timestamp': datetime.now().isoformat()
        }
        
        # Use URL hash as filename
        filename = f"{abs(hash(url))}.json"
        filepath = lang_dir / filename
        
        try:
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(doc_data, f, ensure_ascii=False, indent=2)
            return True
        except Exception:
            return False
    
    def build_corpus_file(self, lang_code: str, output_file: Path) -> bool:
        """Build a single corpus file for a language"""
        lang_dir = self.output_dir / lang_code
        if not lang_dir.exists():
            return False
        
        all_texts = []
        for json_file in lang_dir.glob('*.json'):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    paras = data.get('paragraphs', [])
                    for p in paras:
                        text = p.get('text', '') if isinstance(p, dict) else p
                        if text:
                            all_texts.append(text)
            except Exception:
                continue
        
        if not all_texts:
            return False
        
        # Write corpus file
        try:
            with open(output_file, 'w', encoding='utf-8') as f:
                f.write(f"# {lang_code} Corpus\n")
                f.write(f"# Generated: {datetime.now().isoformat()}\n")
                f.write(f"# Total paragraphs: {len(all_texts)}\n\n")
                f.write('\n\n'.join(all_texts))
            return True
        except Exception:
            return False