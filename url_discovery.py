"""
Unlimited URL discovery engine for low-resource language content.
Discovers URLs through search engines, Wikipedia API, Wayback Machine,
RSS feeds, and cross-domain link mining.
"""
import asyncio
import aiohttp
import random
from typing import List, Dict, Set, Optional, Tuple
from urllib.parse import urlparse, urljoin, quote
from bs4 import BeautifulSoup
import re
import json
from pathlib import Path
from datetime import datetime
import logging

logger = logging.getLogger(__name__)

# User agents for different search engines
SEARCH_BROWSERS = [
    # Chrome on Windows
    {
        'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'accept_language': 'en-US,en;q=0.9',
    },
    # Chrome on macOS
    {
        'user_agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'accept_language': 'en-US,en;q=0.9',
    },
    # Firefox on Windows
    {
        'user_agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0',
        'accept_language': 'en-US,en;q=0.5',
    },
]

# Wikipedia API endpoints for different languages
WIKIPEDIA_API_TEMPLATES = {
    'random': "https://{lang}.wikipedia.org/w/api.php?action=query&list=random&rnlimit=50&format=json",
    'category': "https://{lang}.wikipedia.org/w/api.php?action=query&list=categorymembers&cmtitle={category}&cmlimit=max&format=json",
    'search': "https://{lang}.wikipedia.org/w/api.php?action=query&list=search&srsearch={query}&srlimit=50&format=json",
    'all_pages': "https://{lang}.wikipedia.org/w/api.php?action=query&list=allpages&aplimit=max&format=json",
    'links': "https://{lang}.wikipedia.org/w/api.php?action=query&prop=links&titles={title}&pllimit=max&format=json",
    'categories': "https://{lang}.wikipedia.org/w/api.php?action=query&prop=categories&titles={title}&cllimit=max&format=json",
    'langlinks': "https://{lang}.wikipedia.org/w/api.php?action=query&prop=langlinks&titles={title}&lllimit=max&format=json",
    'page_info': "https://{lang}.wikipedia.org/w/api.php?action=query&prop=info|extracts&exintro&explaintext&titles={title}&format=json",
}


class SearchEngineDiscoverer:
    """Discover URLs via search engines with language-specific queries"""
    
    def __init__(self):
        self.session = None
        self.seen_urls: Set[str] = set()
    
    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=20, ttl_dns_cache=300)
        timeout = aiohttp.ClientTimeout(total=30)
        self.session = aiohttp.ClientSession(connector=connector, timeout=timeout)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    def _get_random_browser(self) -> dict:
        return random.choice(SEARCH_BROWSERS)
    
    def _build_google_query(self, lang_name: str, site_type: str = None) -> str:
        """Build targeted Google search query for language content"""
        # Language-specific search terms
        lang_terms = {
            'ace_Arab': 'بهسا اچيه', 'ace_Latn': 'bahasa Aceh',
            'aka_Latn': 'Akan kasa', 'amh_Ethi': 'አማርኛ',
            'arb_Latn': 'al-arabiyyah', 'ayr_Latn': 'aymar aru',
            'azb_Arab': 'آذربایجان دیلی', 'bam_Latn': 'bamanankan',
            'bem_Latn': 'Ichibemba', 'bjn_Arab': 'بهاس بنجر',
            'bod_Tibt': 'བོད་ཡིག', 'bug_Latn': 'Basa Ugi',
            'cjk_Latn': 'Chokwe', 'ckb_Arab': 'کوردیی ناوەندی',
            'crh_Latn': 'Qırım tili', 'dik_Latn': 'Thuɔŋjaŋ',
            'dyu_Latn': 'Dyula', 'dzo_Tibt': 'རྫོང་ཁ',
            'epo_Latn': 'Esperanto', 'ewe_Latn': 'Eʋegbe',
            'fij_Latn': 'Na vosa vaka-Viti', 'fon_Latn': 'Fon gbè',
            'fuv_Latn': 'Fulfulde', 'gla_Latn': 'Gàidhlig',
            'grn_Latn': 'Avañe\'ẽ', 'hat_Latn': 'Kreyòl Ayisyen',
            'hau_Latn': 'Harshen Hausa', 'ibo_Latn': 'Asụsụ Igbo',
            'kab_Latn': 'Taqbaylit', 'kac_Latn': 'Jinghpaw',
            'kam_Latn': 'Kikamba', 'kas_Arab': 'کٲشُر',
            'knc_Arab': 'Yerwa Kanuri', 'kbp_Latn': 'Kabiyè',
            'kik_Latn': 'Gĩkũyũ', 'kin_Latn': 'Ikinyarwanda',
            'kir_Cyrl': 'Кыргыз тили', 'kmb_Latn': 'Kimbundu',
            'kmr_Latn': 'Kurmancî', 'kon_Latn': 'Kikongo',
            'lin_Latn': 'Lingála', 'ltg_Latn': 'Latgaļu',
            'lua_Latn': 'Tshiluba', 'lug_Latn': 'Luganda',
            'luo_Latn': 'Dholuo', 'lus_Latn': 'Mizo ṭawng',
            'min_Arab': 'باسو مينڠكاباو', 'plt_Latn': 'Malagasy',
            'khk_Cyrl': 'Монгол хэл', 'mos_Latn': 'Mooré',
            'mri_Latn': 'Te Reo Māori', 'nso_Latn': 'Sesotho sa Leboa',
            'nus_Latn': 'Thok Naath', 'nya_Latn': 'Chichewa',
            'gaz_Latn': 'Afaan Oromoo', 'pap_Latn': 'Papiamentu',
            'pbt_Arab': 'پښتو', 'quy_Latn': 'Runasimi',
            'run_Latn': 'Ikirundi', 'sag_Latn': 'Sängö',
            'san_Deva': 'संस्कृतम्', 'sat_Olck': 'ᱥᱟᱱᱛᱟᱲᱤ',
            'shn_Mymr': 'ၵႂၢမ်းတႆး', 'smo_Latn': 'Gagana Samoa',
            'sna_Latn': 'chiShona', 'som_Latn': 'Soomaali',
            'sot_Latn': 'Sesotho', 'ssw_Latn': 'SiSwati',
            'tir_Ethi': 'ትግርኛ', 'taq_Latn': 'Tamasheq',
            'tsn_Latn': 'Setswana', 'tso_Latn': 'Xitsonga',
            'tuk_Latn': 'Türkmen dili', 'tum_Latn': 'chiTumbuka',
            'twi_Latn': 'Twi', 'tzm_Tfng': 'ⵜⴰⵎⴰⵣⵉⵖⵜ',
            'uig_Arab': 'ئۇيغۇر تىلى', 'umb_Latn': 'Umbundu',
            'wol_Latn': 'Wolof', 'xho_Latn': 'isiXhosa',
            'yor_Latn': 'Yorùbá', 'zul_Latn': 'isiZulu',
        }
        
        # Get language name in its own language
        lang_term = lang_terms.get(lang_name, lang_name.split('_')[0])
        
        # Build query based on site type
        if site_type == 'news':
            return f'"{lang_term}" news'
        elif site_type == 'government':
            return f'"{lang_term}" .gov OR .go'
        elif site_type == 'education':
            return f'"{lang_term}" .edu OR .ac'
        elif site_type == 'wiki':
            return f'"{lang_term}" site:wikipedia.org'
        elif site_type == 'dictionary':
            return f'"{lang_term}" dictionary OR lexicon'
        else:
            # General: look for pages primarily in this language
            return f'"{lang_term}" language'
    
    async def search_google(self, query: str, max_results: int = 100) -> List[str]:
        """Scrape Google search results"""
        urls = []
        headers = {
            'User-Agent': self._get_random_browser()['user_agent'],
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
        }
        
        for start in range(0, min(max_results, 100), 10):
            try:
                url = f"https://www.google.com/search?q={quote(query)}&start={start}&num=10"
                async with self.session.get(url, headers=headers) as response:
                    if response.status == 200:
                        html = await response.text()
                        soup = BeautifulSoup(html, 'html.parser')
                        
                        for link in soup.find_all('a', href=True):
                            href = link['href']
                            if href.startswith('/url?q='):
                                actual_url = href.split('/url?q=')[1].split('&')[0]
                                if actual_url.startswith('http') and actual_url not in self.seen_urls:
                                    urls.append(actual_url)
                                    self.seen_urls.add(actual_url)
                        
                        await asyncio.sleep(random.uniform(1.0, 3.0))
            except Exception as e:
                logger.warning(f"Google search error: {e}")
                continue
        
        return urls
    
    async def search_bing(self, query: str, max_results: int = 100) -> List[str]:
        """Scrape Bing search results"""
        urls = []
        headers = {
            'User-Agent': self._get_random_browser()['user_agent'],
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.5',
            'Ocp-Apim-Subscription-Key': 'placeholder',  # Would need actual API key
        }
        
        for offset in range(0, min(max_results, 200), 10):
            try:
                url = f"https://www.bing.com/search?q={quote(query)}&first={offset + 1}"
                async with self.session.get(url, headers=headers) as response:
                    if response.status == 200:
                        html = await response.text()
                        soup = BeautifulSoup(html, 'html.parser')
                        
                        for link in soup.find_all('a', href=True):
                            href = link['href']
                            if href.startswith('http') and href not in self.seen_urls:
                                urls.append(href)
                                self.seen_urls.add(href)
                        
                        await asyncio.sleep(random.uniform(1.0, 2.0))
            except Exception as e:
                logger.warning(f"Bing search error: {e}")
                continue
        
        return urls
    
    async def discover(self, lang_code: str, max_urls: int = 500) -> List[str]:
        """Discover URLs for a specific language"""
        all_urls = []
        
        # 1. Search for Wikipedia content
        wiki_query = self._build_google_query(lang_code, 'wiki')
        wiki_urls = await self.search_google(wiki_query, 50)
        all_urls.extend(wiki_urls)
        logger.info(f"Found {len(wiki_urls)} Wikipedia URLs for {lang_code}")
        
        # 2. Search for news content
        news_query = self._build_google_query(lang_code, 'news')
        news_urls = await self.search_google(news_query, 50)
        all_urls.extend(news_urls)
        logger.info(f"Found {len(news_urls)} news URLs for {lang_code}")
        
        # 3. Search for government/educational content
        gov_query = self._build_google_query(lang_code, 'government')
        gov_urls = await self.search_google(gov_query, 50)
        all_urls.extend(gov_urls)
        
        edu_query = self._build_google_query(lang_code, 'education')
        edu_urls = await self.search_google(edu_query, 50)
        all_urls.extend(edu_urls)
        
        # 4. General search
        general_query = self._build_google_query(lang_code)
        general_urls = await self.search_google(general_query, 100)
        all_urls.extend(general_urls)
        
        # Remove duplicates while preserving order
        seen = set()
        unique_urls = []
        for url in all_urls:
            if url not in seen:
                seen.add(url)
                unique_urls.append(url)
        
        logger.info(f"Total discovered URLs for {lang_code}: {len(unique_urls)}")
        return unique_urls[:max_urls]


class WikipediaDiscoverer:
    """Discover Wikipedia content through API mining"""
    
    def __init__(self):
        self.session = None
        self.seen_titles: Set[str] = set()
        self.seen_urls: Set[str] = set()
        
        # Wikipedia language codes for our target languages
        self.wikipedia_lang_map = {
            'ace_Arab': 'ace', 'ace_Latn': 'ace', 'aka_Latn': 'ak',
            'amh_Ethi': 'am', 'arb_Latn': 'ar', 'ayr_Latn': 'ay',
            'azb_Arab': 'azb', 'bam_Latn': 'bm',
            'bem_Latn': 'bem', 'bod_Tibt': 'bo', 'bug_Latn': 'bug',
            'ckb_Arab': 'ckb', 'crh_Latn': 'crh',
            'dik_Latn': 'din', 'dyu_Latn': 'dyu', 'dzo_Tibt': 'dz',
            'epo_Latn': 'eo', 'ewe_Latn': 'ee',
            'fij_Latn': 'fj', 'fon_Latn': 'fon', 'fuv_Latn': 'ff',
            'gla_Latn': 'gd', 'grn_Latn': 'gn',
            'hat_Latn': 'ht', 'hau_Latn': 'ha',
            'ibo_Latn': 'ig',
            'kab_Latn': 'kab', 'kac_Latn': 'kac', 'kbp_Latn': 'kbp',
            'kik_Latn': 'ki', 'kin_Latn': 'rw',
            'kir_Cyrl': 'ky', 'kmr_Latn': 'ku',
            'kon_Latn': 'kg',
            'lin_Latn': 'ln', 'ltg_Latn': 'ltg', 'lug_Latn': 'lg',
            'lus_Latn': 'lus',
            'min_Arab': 'min', 'plt_Latn': 'mg',
            'khk_Cyrl': 'mn', 'mos_Latn': 'mos', 'mri_Latn': 'mi',
            'nso_Latn': 'nso', 'nus_Latn': 'nus', 'nya_Latn': 'ny',
            'gaz_Latn': 'om', 'pap_Latn': 'pap',
            'pbt_Arab': 'ps',
            'quy_Latn': 'qu',
            'run_Latn': 'rn', 'sag_Latn': 'sg',
            'san_Deva': 'sa', 'sat_Olck': 'sat', 'shn_Mymr': 'shn',
            'smo_Latn': 'sm', 'sna_Latn': 'sn', 'som_Latn': 'so',
            'sot_Latn': 'st', 'ssw_Latn': 'ss',
            'tir_Ethi': 'ti', 'taq_Latn': 'taq',
            'tsn_Latn': 'tn', 'tso_Latn': 'ts', 'tuk_Latn': 'tk',
            'tum_Latn': 'tum', 'twi_Latn': 'tw',
            'uig_Arab': 'ug', 'umb_Latn': 'umb',
            'wol_Latn': 'wo',
            'xho_Latn': 'xh',
            'yor_Latn': 'yo',
            'zul_Latn': 'zu',
        }
    
    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300)
        timeout = aiohttp.ClientTimeout(total=30)
        self.session = aiohttp.ClientSession(connector=connector, timeout=timeout)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    def get_wikipedia_lang(self, lang_code: str) -> Optional[str]:
        """Get Wikipedia language code for our language code"""
        return self.wikipedia_lang_map.get(lang_code)
    
    async def api_call(self, url: str) -> Optional[dict]:
        """Make Wikipedia API call with retry"""
        for attempt in range(3):
            try:
                async with self.session.get(url) as response:
                    if response.status == 200:
                        return await response.json()
                    await asyncio.sleep(1.0)
            except Exception as e:
                if attempt == 2:
                    logger.warning(f"Wikipedia API error: {e}")
                    return None
                await asyncio.sleep(1.0)
        return None
    
    async def get_random_pages(self, wiki_lang: str, count: int = 500) -> List[str]:
        """Get random Wikipedia pages"""
        titles = []
        while len(titles) < count:
            url = WIKIPEDIA_API_TEMPLATES['random'].format(lang=wiki_lang)
            data = await self.api_call(url)
            if data and 'query' in data:
                for page in data['query'].get('random', []):
                    title = page.get('title')
                    if title and title not in self.seen_titles:
                        self.seen_titles.add(title)
                        titles.append(title)
            await asyncio.sleep(0.5)
        
        return titles
    
    async def get_category_members(self, wiki_lang: str, category: str) -> List[str]:
        """Get all pages in a Wikipedia category"""
        titles = []
        cmcontinue = None
        
        while True:
            url = WIKIPEDIA_API_TEMPLATES['category'].format(
                lang=wiki_lang,
                category=quote(f"Category:{category}")
            )
            if cmcontinue:
                url += f"&cmcontinue={cmcontinue}"
            
            data = await self.api_call(url)
            if not data or 'query' not in data:
                break
            
            for member in data['query'].get('categorymembers', []):
                if member.get('ns') == 0:  # Only main namespace articles
                    title = member.get('title')
                    if title and title not in self.seen_titles:
                        self.seen_titles.add(title)
                        titles.append(title)
            
            cmcontinue = data.get('continue', {}).get('cmcontinue')
            if not cmcontinue:
                break
        
        return titles
    
    async def get_all_pages(self, wiki_lang: str, max_pages: int = 10000) -> List[str]:
        """Get all Wikipedia pages for a language"""
        titles = []
        apfrom = None
        
        while len(titles) < max_pages:
            url = WIKIPEDIA_API_TEMPLATES['all_pages'].format(lang=wiki_lang)
            if apfrom:
                url += f"&apfrom={apfrom}"
            
            data = await self.api_call(url)
            if not data or 'query' not in data:
                break
            
            for page in data['query'].get('allpages', []):
                title = page.get('title')
                if title and title not in self.seen_titles:
                    self.seen_titles.add(title)
                    titles.append(title)
            
            apfrom = data.get('continue', {}).get('apcontinue')
            if not apfrom:
                break
        
        return titles
    
    async def get_linked_pages(self, wiki_lang: str, title: str) -> List[str]:
        """Get pages that link to a given page"""
        titles = []
        plcontinue = None
        
        while True:
            url = WIKIPEDIA_API_TEMPLATES['links'].format(
                lang=wiki_lang,
                title=quote(title)
            )
            if plcontinue:
                url += f"&plcontinue={plcontinue}"
            
            data = await self.api_call(url)
            if not data or 'query' not in data:
                break
            
            pages = data['query'].get('pages', {})
            for page_id, page_info in pages.items():
                for link in page_info.get('links', []):
                    link_title = link.get('title')
                    if link_title and link_title not in self.seen_titles:
                        self.seen_titles.add(link_title)
                        titles.append(link_title)
            
            plcontinue = data.get('continue', {}).get('plcontinue')
            if not plcontinue:
                break
        
        return titles
    
    async def get_cross_lang_links(self, wiki_lang: str, title: str) -> Dict[str, str]:
        """Get cross-language links for a page"""
        url = WIKIPEDIA_API_TEMPLATES['langlinks'].format(
            lang=wiki_lang,
            title=quote(title)
        )
        data = await self.api_call(url)
        
        links = {}
        if data and 'query' in data:
            pages = data['query'].get('pages', {})
            for page_id, page_info in pages.items():
                for link in page_info.get('langlinks', []):
                    lang = link.get('lang')
                    link_title = link.get('*')
                    if lang and link_title:
                        links[lang] = link_title
        
        return links
    
    async def discover(self, lang_code: str, max_pages: int = 5000) -> Dict[str, str]:
        """
        Discover Wikipedia pages for a language.
        Returns dict of {title: full_url}
        """
        wiki_lang = self.get_wikipedia_lang(lang_code)
        if not wiki_lang:
            logger.warning(f"No Wikipedia language for {lang_code}")
            return {}
        
        logger.info(f"Discovering Wikipedia content for {lang_code} (wiki: {wiki_lang})")
        discovered = {}
        
        # 1. Get random pages (breadth-first exploration)
        random_titles = await self.get_random_pages(wiki_lang, 500)
        for title in random_titles:
            url = f"https://{wiki_lang}.wikipedia.org/wiki/{quote(title)}"
            discovered[title] = url
        
        # 2. Get pages by category (focused exploration)
        common_categories = [
            'Culture', 'Geography', 'History', 'Language', 'Literature',
            'People', 'Politics', 'Science', 'Society', 'Technology',
        ]
        for category in common_categories:
            category_titles = await self.get_category_members(wiki_lang, category)
            for title in category_titles:
                url = f"https://{wiki_lang}.wikipedia.org/wiki/{quote(title)}"
                discovered[title] = url
        
        # 3. Get all pages (exhaustive exploration)
        all_titles = await self.get_all_pages(wiki_lang, max_pages - len(discovered))
        for title in all_titles:
            url = f"https://{wiki_lang}.wikipedia.org/wiki/{quote(title)}"
            discovered[title] = url
        
        # 4. Follow links from discovered pages (deep exploration)
        depth_titles = list(discovered.keys())[:100]  # Start with first 100
        for title in depth_titles:
            linked = await self.get_linked_pages(wiki_lang, title)
            for link_title in linked:
                if link_title not in discovered:
                    url = f"https://{wiki_lang}.wikipedia.org/wiki/{quote(link_title)}"
                    discovered[link_title] = url
        
        logger.info(f"Discovered {len(discovered)} Wikipedia pages for {lang_code}")
        return discovered


class WaybackMachineDiscoverer:
    """Discover URLs via Internet Archive Wayback Machine"""
    
    def __init__(self):
        self.session = None
    
    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300)
        self.session = aiohttp.ClientSession(connector=connector)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    async def get_cdx_records(self, domain: str, max_records: int = 500) -> List[str]:
        """Get archived URLs for a domain"""
        urls = []
        url = f"https://web.archive.org/cdx/search/cdx?url={domain}/*&output=json&limit={max_records}&fl=original"
        
        try:
            async with self.session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    for record in data[1:]:  # Skip header
                        original_url = record[2] if len(record) > 2 else record[0]
                        if original_url.startswith('http'):
                            urls.append(original_url)
        except Exception as e:
            logger.warning(f"Wayback Machine error: {e}")
        
        return urls
    
    async def discover(self, domains: List[str], max_per_domain: int = 200) -> List[str]:
        """Discover URLs from Wayback Machine archives"""
        all_urls = []
        for domain in domains:
            domain_urls = await self.get_cdx_records(domain, max_per_domain)
            all_urls.extend(domain_urls)
            await asyncio.sleep(1.0)
        
        return all_urls


class RSSDiscoverer:
    """Discover URLs via RSS/Atom feeds"""
    
    def __init__(self):
        self.session = None
        self.seen_feeds: Set[str] = set()
    
    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=10, ttl_dns_cache=300)
        self.session = aiohttp.ClientSession(connector=connector)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    async def discover_feeds(self, domain: str) -> List[str]:
        """Discover RSS feeds from a domain"""
        feed_urls = []
        
        # Common RSS feed paths
        feed_paths = [
            '/feed', '/rss', '/feed.xml', '/rss.xml', '/atom.xml',
            '/index.xml', '/feed/', '/rss/', '/news/feed',
            '/en/feed', '/fr/feed', '/de/feed',
        ]
        
        for path in feed_paths:
            url = f"https://{domain}{path}"
            try:
                async with self.session.get(url) as response:
                    if response.status == 200:
                        content = await response.text()
                        if '<?xml' in content[:100] or '<rss' in content or '<feed' in content:
                            if url not in self.seen_feeds:
                                self.seen_feeds.add(url)
                                feed_urls.append(url)
            except Exception:
                continue
        
        return feed_urls
    
    async def parse_feed(self, feed_url: str, max_articles: int = 100) -> List[str]:
        """Parse RSS feed and extract article URLs"""
        article_urls = []
        try:
            async with self.session.get(feed_url) as response:
                if response.status == 200:
                    content = await response.text()
                    soup = BeautifulSoup(content, 'xml')
                    
                    for item in soup.find_all('item') + soup.find_all('entry'):
                        link = item.find('link')
                        if link:
                            href = link.get('href') or link.text
                            if href and href.startswith('http'):
                                article_urls.append(href)
                        
                        # Check for guid as alternative URL
                        guid = item.find('guid')
                        if guid and guid.text.startswith('http'):
                            if guid.text not in article_urls:
                                article_urls.append(guid.text)
                    
                    # Limit count
                    article_urls = article_urls[:max_articles]
        except Exception as e:
            logger.warning(f"Feed parse error: {e}")
        
        return article_urls
    
    async def discover(self, domains: List[str], max_per_domain: int = 100) -> List[str]:
        """Discover URLs from RSS feeds"""
        all_urls = []
        
        for domain in domains:
            feeds = await self.discover_feeds(domain)
            for feed in feeds:
                articles = await self.parse_feed(feed, max_per_domain)
                all_urls.extend(articles)
                await asyncio.sleep(0.5)
        
        return all_urls


class CrossDomainLinkMiner:
    """Mine URLs from cross-domain links in already crawled content"""
    
    def __init__(self):
        self.session = None
    
    async def __aenter__(self):
        connector = aiohttp.TCPConnector(limit=20, ttl_dns_cache=300)
        self.session = aiohttp.ClientSession(connector=connector)
        return self
    
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        if self.session:
            await self.session.close()
    
    def extract_links(self, html: str, base_url: str) -> List[str]:
        """Extract all hyperlinks from HTML"""
        links = []
        try:
            soup = BeautifulSoup(html, 'html.parser')
            for a_tag in soup.find_all('a', href=True):
                href = a_tag['href']
                full_url = urljoin(base_url, href)
                parsed = urlparse(full_url)
                
                # Filter valid URLs
                if parsed.scheme in ('http', 'https') and parsed.netloc:
                    links.append(full_url)
        except Exception:
            pass
        
        return links
    
    def classify_url(self, url: str) -> str:
        """Classify URL by content type"""
        parsed = urlparse(url)
        path = parsed.path.lower()
        
        if any(ext in path for ext in ['.pdf', '.doc', '.docx', '.txt']):
            return 'document'
        elif any(kw in path for kw in ['/news/', '/article/', '/story']):
            return 'news'
        elif any(kw in path for kw in ['/wiki/', '/encyclopedia']):
            return 'encyclopedia'
        elif any(kw in path for kw in ['/blog/', '/post/']):
            return 'blog'
        elif any(ext in path for ext in ['.jpg', '.png', '.gif']):
            return 'image'
        else:
            return 'other'
    
    async def mine(self, seed_urls: List[str], fetcher, max_discover: int = 1000) -> List[str]:
        """Mine URLs by crawling seed pages and extracting links"""
        discovered = []
        crawled = set()
        to_crawl = list(seed_urls[:50])  # Start with up to 50 seeds
        
        while to_crawl and len(discovered) < max_discover:
            url = to_crawl.pop(0)
            if url in crawled:
                continue
            
            crawled.add(url)
            html = await fetcher.fetch_with_retry(url)
            
            if html:
                links = self.extract_links(html, url)
                for link in links:
                    if link not in crawled and link not in to_crawl:
                        url_type = self.classify_url(link)
                        if url_type in ('document', 'news', 'encyclopedia', 'blog'):
                            discovered.append((link, url_type))
                            if len(discovered) >= max_discover:
                                break
            
            await asyncio.sleep(random.uniform(0.5, 1.5))
        
        return [url for url, _ in discovered]


class EnhancedURLDiscovery:
    """
    Master URL discovery orchestrator that combines all discovery methods.
    """
    
    def __init__(self):
        self.discovered_urls: Dict[str, Set[str]] = {}
    
    async def discover_all(self, lang_code: str, seed_domains: List[str] = None,
                          max_urls: int = 10000) -> List[str]:
        """
        Discover URLs for a language using all available methods.
        
        Args:
            lang_code: Target language code (e.g., 'aka_Latn')
            seed_domains: Optional list of seed domains to start from
            max_urls: Maximum number of URLs to discover
            
        Returns:
            List of discovered URLs
        """
        all_urls = set()
        
        logger.info(f"Starting full URL discovery for {lang_code}")
        
        # Method 1: Wikipedia API mining
        try:
            async with WikipediaDiscoverer() as wiki:
                wiki_pages = await wiki.discover(lang_code, max_pages=5000)
                for url in wiki_pages.values():
                    all_urls.add(url)
                logger.info(f"Wikipedia: {len(wiki_pages)} URLs")
        except Exception as e:
            logger.error(f"Wikipedia discovery error: {e}")
        
        # Method 2: Search engine discovery
        try:
            async with SearchEngineDiscoverer() as search:
                search_urls = await search.discover(lang_code, max_urls=500)
                for url in search_urls:
                    all_urls.add(url)
                logger.info(f"Search engine: {len(search_urls)} URLs")
        except Exception as e:
            logger.error(f"Search engine error: {e}")
        
        # Method 3: Wayback Machine archives
        if seed_domains:
            try:
                async with WaybackMachineDiscoverer() as wb:
                    wb_urls = await wb.discover(seed_domains, max_per_domain=200)
                    for url in wb_urls:
                        all_urls.add(url)
                    logger.info(f"Wayback Machine: {len(wb_urls)} URLs")
            except Exception as e:
                logger.error(f"Wayback Machine error: {e}")
        
        # Method 4: RSS feeds
        if seed_domains:
            try:
                async with RSSDiscoverer() as rss:
                    rss_urls = await rss.discover(seed_domains, max_per_domain=100)
                    for url in rss_urls:
                        all_urls.add(url)
                    logger.info(f"RSS feeds: {len(rss_urls)} URLs")
            except Exception as e:
                logger.error(f"RSS discovery error: {e}")
        
        # Limit to max_urls
        result = list(all_urls)[:max_urls]
        
        # Store in class for reuse
        self.discovered_urls[lang_code] = set(result)
        
        logger.info(f"Total discovered for {lang_code}: {len(result)} URLs")
        return result
    
    def get_language_domains(self, lang_code: str) -> List[str]:
        """Get typical domains for a language based on seed URLs"""
        # Common CMS/domain patterns by language family
        domains = set()
        
        # Add generic news/gov domains
        lang_short = lang_code.split('_')[0]
        script = lang_code.split('_')[1] if '_' in lang_code else 'Latn'
        
        # Country-specific TLDs
        country_tlds = {
            'ace': '.id', 'aka': '.gh', 'amh': '.et', 'ayr': '.bo',
            'azb': '.ir', 'bam': '.ml', 'bem': '.zm', 'bod': '.cn',
            'bug': '.id', 'ckb': '.iq', 'crh': '.ua', 'dik': '.ss',
            'dyu': '.bf', 'dzo': '.bt', 'ewe': '.gh', 'fij': '.fj',
            'fon': '.bj', 'fuv': '.ng', 'gla': '.uk', 'grn': '.py',
            'hat': '.ht', 'hau': '.ng', 'ibo': '.ng', 'kab': '.dz',
            'kac': '.mm', 'kam': '.ke', 'kas': '.in', 'kbp': '.tg',
            'kik': '.ke', 'kin': '.rw', 'kir': '.kg', 'kmb': '.ao',
            'kmr': '.iq', 'kon': '.cd', 'lin': '.cd', 'ltg': '.lv',
            'lug': '.ug', 'luo': '.ke', 'lus': '.in', 'min': '.id',
            'plt': '.mg', 'khk': '.mn', 'mos': '.bf', 'mri': '.nz',
            'nso': '.za', 'nus': '.ss', 'nya': '.mw',
            'pap': '.cw', 'pbt': '.af', 'quy': '.pe',
            'run': '.bi', 'sag': '.cf', 'san': '.in',
            'shn': '.mm', 'smo': '.ws', 'sna': '.zw', 'som': '.so',
            'sot': '.ls', 'ssw': '.sz', 'tir': '.er',
            'tsn': '.bw', 'tso': '.za', 'tuk': '.tm',
            'twi': '.gh', 'uig': '.cn', 'umb': '.ao',
            'wol': '.sn', 'xho': '.za', 'yor': '.ng', 'zul': '.za',
        }
        
        tld = country_tlds.get(lang_short, '')
        if tld:
            domains.add(f"www{'.' if tld else ''}{lang_short}{tld}")
            domains.add(f"news{'.' if tld else ''}{lang_short}{tld}")
            domains.add(f"gov{'.' if tld else ''}{lang_short}{tld}")
        
        return list(domains)