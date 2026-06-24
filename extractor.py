from typing import Optional, Dict, List, Tuple
import trafilatura
import re
import langid
from pathlib import Path
import json
import html
from bs4 import BeautifulSoup
import unicodedata
from urllib.parse import urljoin, urlparse
import time
import random


# Site-specific rules
SITE_RULES = {
    "wikipedia.org": {
        "main_content_selectors": ["#mw-content-text", ".mw-parser-output"],
        "min_paragraph_length": 30
    },
    "ted.com": {
        "main_content_selectors": [".Grid__GridStyled-sc-1d6wfc5-0", ".talk-transcript__body"],
        "min_paragraph_length": 20,
        "language_override": True  # Skip language check for TED talks
    },
    "default": {
        "main_content_selectors": [".article-body", ".content-main", ".entry-content"],
        "min_paragraph_length": 30
    }
}

# Define low-resource languages that should skip strict language detection
# Include all languages with Arab, Tibt, or Latn scripts
LOW_RESOURCE_LANGS = [
    "ace_Arab", "ace_Latn", "amh_Ethi", "bod_Tibt", "crh_Latn",
    "epo_Latn", "haw_Latn", "mri_Latn", "tuk_Latn", "yor_Latn",
    "aka_Latn", "ara_Arab", "fas_Arab", "urd_Arab", "uig_Arab",
    "zul_Latn", "som_Latn", "hau_Latn", "ibo_Latn", "kin_Latn",
    "lug_Latn", "nya_Latn", "sna_Latn", "swa_Latn", "tsn_Latn",
    "ven_Latn", "wol_Latn", "xho_Latn"
]

# Language-specific rules
LANG_RULES = {
    lang: {
        "min_paragraph_length": 15,  # Lower threshold for low-resource langs
        "min_total_length": 50       # Lower threshold for total content length
    } for lang in LOW_RESOURCE_LANGS
}

def extract_text(html_content: str, target_lang: Optional[str] = None, url: Optional[str] = None) -> Optional[Dict]:
    """Enhanced text extractor with language-specific rules"""
    if not html_content:
        return None

    # Parse with BeautifulSoup using lxml if available for better performance
    try:
        soup = BeautifulSoup(html_content, "lxml")
    except:
        soup = BeautifulSoup(html_content, "html.parser")

    # Remove unwanted elements
    for element in soup(["script", "style", "nav", "footer", "header", "iframe", "noscript", "form"]):
        element.decompose()
    
    # 深度爬取：提取页面中的所有链接，用于后续爬取
    links = []
    from urllib.parse import urlparse, urljoin
    if url:
        try:
            base_domain = urlparse(url).netloc
            for a in soup.find_all('a', href=True):
                href = a['href']
                # 只收集同域名的链接
                if href.startswith('http') and urlparse(href).netloc == base_domain:
                    links.append(href)
        except Exception:
            pass

    # Get language rules if available
    lang_rules = LANG_RULES.get(target_lang or "", {})
    min_para_len = lang_rules.get("min_paragraph_length", 30)

    # Try language-specific content areas first
    if target_lang in LANG_RULES and "main_content_selectors" in lang_rules:
        for selector in lang_rules["main_content_selectors"]:
            main_content = soup.select_one(selector)
            if main_content:
                paragraphs = [
                    p.get_text().strip() 
                    for p in main_content.find_all("p")
                    if len(p.get_text().strip()) >= min_para_len
                ]
                if paragraphs:
                    break

    # Fallback to trafilatura
    text = trafilatura.extract(
        str(soup), 
        include_comments=False, 
        favor_precision=True,
        include_tables=False
    ) or ""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text).strip()

    # Extract paragraphs - with special handling for TED Talks
    paragraphs: List[str] = []
    is_ted_talk = url and 'ted.com' in url
    
    if is_ted_talk:
        # TED Talks specific extraction
        try:
            # Try transcript body first
            transcript = soup.select_one('.talk-transcript__body')
            if transcript:
                for p in transcript.find_all('p'):
                    p_text = re.sub(r'\s+', ' ', p.get_text().strip())
                    if len(p_text) > 20:  # Lower threshold for TED
                        paragraphs.append(p_text)
            
            # Fallback to general content
            if not paragraphs:
                for p in soup.find_all('p'):
                    p_text = re.sub(r'\s+', ' ', p.get_text().strip())
                    if len(p_text) > 30:
                        paragraphs.append(p_text)
        except Exception:
            paragraphs = []
    else:
        # Normal extraction for other sites
        try:
            for p in soup.find_all("p"):
                p_text = p.get_text().strip()
                p_text = re.sub(r"\s+", " ", p_text)
                if len(p_text) > 30:
                    paragraphs.append(p_text)
        except Exception:
            paragraphs = []

    # If no DOM paragraphs, try trafilatura line-splitting
    if not paragraphs and text:
        cand = [part.strip() for part in text.split("\n") if len(part.strip()) > 30]
        if cand:
            paragraphs = cand

    # If still empty, try Wikipedia-specific containers
    if not paragraphs:
        try:
            mw = soup.find(id="mw-content-text") or soup.find(class_="mw-parser-output")
            if mw:
                for p in mw.find_all("p"):
                    p_text = re.sub(r"\s+", " ", p.get_text().strip())
                    if len(p_text) > 30:
                        paragraphs.append(p_text)
        except Exception:
            pass
    
    # 专门处理维基百科：如果URL包含wikipedia.org，强制使用更宽松的提取
    if not paragraphs and url and 'wikipedia.org' in url:
        try:
            # 尝试从整个页面提取文本
            for p in soup.find_all("p"):
                p_text = re.sub(r"\s+", " ", p.get_text().strip())
                if len(p_text) > 20:  # 维基百科使用更低的阈值
                    paragraphs.append(p_text)
        except Exception:
            pass

    # Final fallback: split normalized text into larger chunks
    if not paragraphs and text:
        chunks = [c.strip() for c in re.split(r"[\.\!\?]\s+", text) if len(c.strip()) > 40]
        if chunks:
            paragraphs = chunks[:5]

    if not paragraphs:
        return None

    # Language heuristics - 改进语言检测，确保只返回目标语言的内容
    detected_lang, detected_conf = (None, 0.0)
    try:
        # 使用所有段落进行语言检测，提高准确性
        detected_lang, detected_conf = langid.classify("\n".join(paragraphs))
    except Exception:
        detected_lang, detected_conf = (None, 0.0)

    html_lang = None
    try:
        html_lang = soup.html.get("lang") if soup and soup.html else None
    except Exception:
        html_lang = None

    # Special handling for TED Talks and low-resource languages
    is_ted_talk = url and 'ted.com' in url
    is_low_resource = target_lang and target_lang in LOW_RESOURCE_LANGS
    
    if is_ted_talk:
        # Skip language check for TED Talks
        if len("\n".join(paragraphs)) < 50:  # Lower threshold for TED
            return None
    elif is_low_resource:
        # 对低资源语言进行宽松但有效的语言过滤
        # 检查 HTML lang 属性或检测语言
        expected = target_lang.split("_")[0]
        lang_match = False
        
        # 检查 HTML lang 属性
        if html_lang and html_lang.startswith(expected):
            lang_match = True
        # 检查 langid 检测结果（降低阈值）
        elif detected_lang and (detected_lang == target_lang or detected_lang.startswith(expected)):
            if detected_conf >= 0.3:  # 降低阈值从 0.6 到 0.3
                lang_match = True
        
        # 如果不匹配且内容较短，则拒绝
        if not lang_match and len("\n".join(paragraphs)) < 200:
            return None
        
        # Basic content quality check
        if len("\n".join(paragraphs)) < 30:  # 降低阈值从 50 到 30
            return None
    else:
        # Normal language detection for other languages
        if target_lang:
            expected = target_lang.split("_")[0]
            if not (html_lang and html_lang.startswith(expected)) \
               and not (detected_lang and (detected_lang == target_lang or detected_lang.startswith(expected)) and detected_conf >= 0.6) \
               and len("\n".join(paragraphs)) < 500:
                return None

        # Basic content quality check
        if len("\n".join(paragraphs)) < 100:
            return None

    return {
        "text": text,
        "paragraphs": paragraphs,
        "lang": detected_lang or target_lang,
        "source": "web",
        "timestamp": None,
    }


def save_extracted_content(content: Dict, output_dir: Path, filename: str) -> bool:
    """Save extracted content to JSON file"""
    try:
        if not output_dir.exists():
            output_dir.mkdir(parents=True)

        output_path = output_dir / f"{filename}.json"
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(content, f, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False
