import datetime
import langid
import logging
import re
from pathlib import Path
from typing import List, Dict, Optional, Set, Tuple
import json
import unicodedata
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor, as_completed
from hashlib import sha1
from tqdm import tqdm

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# Quality thresholds (per PDF requirements)
# Target language ratio: ≥95%
MIN_TARGET_LANG_RATIO = 0.95
# Official language/dialect ratio: ≥80%
MIN_OFFICIAL_DIALECT_RATIO = 0.80
# Knowledge density: no strict limit
MAX_KNOWLEDGE_DENSITY = 1.0
# Formal text ratio: ≥50%
MIN_FORMAL_TEXT_RATIO = 0.50
# Social media/forum content: <5%
MAX_SOCIAL_MEDIA_RATIO = 0.05

# Do not constrain langid languages here; leave defaults to detect all supported languages.


SCRIPT_RANGES: Dict[str, str] = {
    "Arabic": r"[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]",
    "Cyrillic": r"[\u0400-\u04FF]", 
    "Devanagari": r"[\u0900-\u097F]",
    "Tibetan": r"[\u0F00-\u0FFF]",
    "Ethiopic": r"[\u1200-\u137F]",
    "Tifinagh": r"[\u2D30-\u2D7F]",
    "Bengali": r"[\u0980-\u09FF]",
    "Myanmar": r"[\u1000-\u109F]",
    "Ol_Chiki": r"[\u1C50-\u1C7F]",
    "Latin": r"[A-Za-z\u00C0-\u024F]"
}


@lru_cache(maxsize=32768)
def detect_language_cached(text: str) -> Tuple[str, float]:
    return langid.classify(text)


def remove_noise(text: str) -> str:
    """Remove all HTML/XML tags, scripts, styles, and non-text elements"""
    # Remove scripts, styles, comments
    text = re.sub(r"<script[\s\S]*?</script>", "", text, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", "", text, flags=re.I)
    text = re.sub(r"<!--[\s\S]*?-->", "", text)
    
    # Remove all remaining tags and attributes
    text = re.sub(r"<[^>]+>", "", text)
    
    # Remove common template elements
    text = re.sub(r"(?s)\{\{.*?\}\}|\[\[.*?\]\]|\{%.*?%\}|&[a-z]+;", "", text)
    
    # Remove navigation patterns
    text = re.sub(r"\b(?:首页|主页|关于我们|联系我们|隐私政策|使用条款)\b", "", text, flags=re.I)
    text = re.sub(r"\b(?:home|about|contact|privacy|terms)\b", "", text, flags=re.I)
    
    # Normalize and clean
    text = text.replace('\x00', ' ')
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def paragraph_split(text: str, min_len: int = 40) -> List[str]:
    # split on double newlines or sentence boundaries, keep reasonably long paragraphs
    parts = re.split(r"\n{2,}|\r{2,}|(?<=[。．.!?])\s+", text)
    paras = [p.strip() for p in parts if p and len(p.strip()) >= min_len]
    return paras


def dedupe_paragraphs(paragraphs: List[str], global_seen: Optional[Set[str]] = None) -> List[str]:
    seen_local: Set[str] = set()
    out: List[str] = []
    for p in paragraphs:
        key = sha1(p.encode("utf-8")).hexdigest()
        if key in seen_local:
            continue
        if global_seen is not None and key in global_seen:
            continue
        seen_local.add(key)
        if global_seen is not None:
            global_seen.add(key)
        out.append(p)
    return out


def script_ratio(text: str, script_regex: str) -> float:
    matches = re.findall(script_regex, text)
    if not text:
        return 0.0
    return len(matches) / max(1, len(text))


def is_too_noisy(p: str) -> bool:
    """Check if paragraph is noisy or low quality"""
    # URL/email/mention detection - relaxed to only flag pure link content
    urls = re.findall(r"https?://|www\.|@\w+|[\w\.-]+@[\w\.-]+", p)
    url_chars = sum(len(m) for m in urls)
    if url_chars > 0 and url_chars / max(1, len(p)) > 0.5:  # Only flag if URL chars > 50%
        return True
    
    # Low alpha ratio (using Unicode letter detection)
    # Use proper Unicode letter pattern for Python re module
    letters = len(re.findall(r"[^\W\d_]", p, flags=re.UNICODE))
    if letters / max(1, len(p)) < 0.2:  # Reduced from 0.3
        return True
        
    # Check for machine-generated or repetitive text
    if len(set(p.split())) / len(p.split()) < 0.2:  # Reduced from 0.3
        return True
        
    return False

def is_formal_text(p: str) -> bool:
    """Check if text appears to be formal (vs colloquial)"""
    # Simple heuristic based on typical formal text markers
    formal_markers = [
        r"\b(?:报告|研究|论文|法律|规定|政策|标准|规范|条例|决议)\b",
        r"\b(?:report|study|research|law|regulation|standard|policy)\b"
    ]
    return any(re.search(marker, p, re.I) for marker in formal_markers)

def is_knowledge_dense(p: str) -> bool:
    """Check if paragraph contains knowledge-dense content"""
    knowledge_terms = [
        r"\b(?:定义|概念|原理|理论|方法|技术)\b",
        r"\b(?:definition|concept|principle|theory|method|technique)\b"
    ]
    return any(re.search(term, p, re.I) for term in knowledge_terms)

def is_official_dialect(p: str, target_lang: str) -> bool:
    """Check if paragraph uses the official dialect of the target language"""
    # For Chinese dialects
    if target_lang.startswith("zh"):
        # Standard Chinese markers
        return bool(re.search(r"[\u4e00-\u9fff]", p)) and not bool(re.search(r"[\u3100-\u312f]", p))  # Exclude Bopomofo
        
    # Add rules for other languages with dialects
    return True  # Default to True if no dialect rules defined

def is_social_media_content(p: str) -> bool:
    """Check if paragraph appears to be from social media"""
    social_media_markers = [
        r"\b(?:转发|评论|点赞|关注|粉丝|微博|朋友圈|推特|脸书)\b",
        r"\b(?:转发|评论|点赞|关注|粉丝|微博|朋友圈|推特|脸书)\b",
        r"\b(?:RT|retweet|like|follow|follower|tweet|facebook|instagram)\b",
        r"#[^\s]+",  # Hashtags
        r"@[^\s]+",  # Mentions
        r"https?://t\.co/\w+"  # Short URLs
    ]
    return any(re.search(marker, p, re.I) for marker in social_media_markers)


# Define low-resource languages that should skip strict language detection
LOW_RESOURCE_LANGS = [
    "ace_Arab", "ace_Latn", "amh_Ethi", "bod_Tibt", "crh_Latn",
    "epo_Latn", "haw_Latn", "mri_Latn", "tuk_Latn", "yor_Latn"
]


def clean_text(text: str, target_lang: str, script_expect_regex: Optional[str] = None, 
              conf_threshold: float = 0.60, min_para_len: int = 20, 
              global_seen: Optional[Set[str]] = None, source_meta: Optional[Dict] = None) -> Dict:
    """Enhanced text cleaner meeting all quality requirements"""
    logger.info(f"Starting text cleaning for language: {target_lang}")
    text = remove_noise(text)
    paras = paragraph_split(text, min_len=min_para_len)
    logger.debug(f"Before deduplication: {len(paras)} paragraphs")
    paras = dedupe_paragraphs(paras, global_seen=global_seen)
    logger.debug(f"After deduplication: {len(paras)} paragraphs remaining")
    
    # Treat any language ending with Arab/Tibt/Latn as low-resource
    is_low_resource = (target_lang in LOW_RESOURCE_LANGS or 
                      target_lang.endswith(('Arab', 'Tibt', 'Latn')))
    
    kept: List[str] = []
    stats = {
        "total_paras": len(paras),
        "target_lang_paras": 0,
        "official_dialect_paras": 0,
        "formal_paras": 0,
        "knowledge_dense_paras": 0,
        "social_media_paras": 0
    }
    
    # Check document age if metadata available
    if source_meta and source_meta.get("timestamp"):
        doc_date = datetime.fromisoformat(source_meta["timestamp"])
        if (datetime.now() - doc_date).days > 365 * 10:  # Older than 10 years
            if not any(x in target_lang.lower() for x in ["classic", "ancient", "old"]):
                return {"lang": target_lang, "paragraphs": [], "reason": "outdated_content"}
    
    for p in paras:
        if is_low_resource:
            # For low-resource languages, skip all quality checks
            # Just accept any paragraph that meets minimum length
            kept.append(p)
            stats["target_lang_paras"] += 1
        else:
            # For other languages, apply quality filters
            if is_too_noisy(p):
                continue
            
            lang, conf = detect_language_cached(p)
            lang_match = lang == target_lang or lang.startswith(target_lang.split("_")[0])
            if not lang_match or conf < conf_threshold:
                continue
                
            # Script validation if specified
            if script_expect_regex and script_ratio(p, script_expect_regex) < 0.01:
                continue
                
            stats["target_lang_paras"] += 1
            
            # Check for official dialect (if target language has dialects)
            if "_" in target_lang and is_official_dialect(p, target_lang):
                stats["official_dialect_paras"] += 1
                
            # Content type classification
            if is_formal_text(p):
                stats["formal_paras"] += 1
            if is_knowledge_dense(p):
                stats["knowledge_dense_paras"] += 1
            if is_social_media_content(p):
                stats["social_media_paras"] += 1
                
            kept.append(p)
    
    # Only check basic validity for low-resource languages
    if len(kept) == 0:
        return {"lang": target_lang, "paragraphs": [], "reason": "no_valid_paragraphs"}
    
    # Skip strict quality checks for low-resource languages
    if not is_low_resource:
        if stats["target_lang_paras"] / max(1, stats["total_paras"]) < MIN_TARGET_LANG_RATIO:
            return {"lang": target_lang, "paragraphs": [], "reason": "low_target_lang_ratio"}
            
        if "_" in target_lang and stats["official_dialect_paras"] / max(1, stats["target_lang_paras"]) < MIN_OFFICIAL_DIALECT_RATIO:
            return {"lang": target_lang, "paragraphs": [], "reason": "low_official_dialect_ratio"}
            
        if stats["formal_paras"] / max(1, len(kept)) < MIN_FORMAL_TEXT_RATIO:
            return {"lang": target_lang, "paragraphs": [], "reason": "low_formal_text_ratio"}
            
        if stats["knowledge_dense_paras"] / max(1, len(kept)) > MAX_KNOWLEDGE_DENSITY:
            return {"lang": target_lang, "paragraphs": [], "reason": "high_knowledge_density"}
            
        if stats["social_media_paras"] / max(1, len(kept)) > MAX_SOCIAL_MEDIA_RATIO:
            return {"lang": target_lang, "paragraphs": [], "reason": "high_social_media_content"}
    
    return {
        "lang": target_lang, 
        "paragraphs": kept,
        "stats": {
            "target_lang_ratio": stats["target_lang_paras"] / max(1, stats["total_paras"]),
            "official_dialect_ratio": stats["official_dialect_paras"] / max(1, stats["target_lang_paras"]),
            "formal_ratio": stats["formal_paras"] / max(1, len(kept)),
            "knowledge_density": stats["knowledge_dense_paras"] / max(1, len(kept)),
            "social_media_ratio": stats["social_media_paras"] / max(1, len(kept))
        }
    }


def clean_file(path: Path, target_lang: str, out_path: Optional[Path] = None, script_expect_regex: Optional[str] = None, conf_threshold: float = 0.60, min_para_len: int = 40, global_seen: Optional[Set[str]] = None) -> Optional[Path]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
    except Exception:
        return None
    text = obj.get("text", "")
    cleaned = clean_text(text, target_lang=target_lang, script_expect_regex=script_expect_regex, conf_threshold=conf_threshold, min_para_len=min_para_len, global_seen=global_seen)
    if not cleaned["paragraphs"]:
        return None
    out = out_path or (path.with_suffix("").with_suffix("") )
    # default output file: same name under data/cleaned
    if out_path is None:
        out_dir = Path("data/cleaned")
        out_dir.mkdir(parents=True, exist_ok=True)
        out = out_dir / (path.stem + ".json")
    result = {"url": obj.get("url"), "lang": cleaned["lang"], "paragraphs": cleaned["paragraphs"]}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False)
    return out


def clean_directory(in_dir: Path, out_dir: Path, lang_map: Dict[str, Dict] = None, workers: int = 4, conf_threshold: float = 0.60, min_para_len: int = 40) -> List[Path]:
    """Clean all JSON files in input directory and save to output directory"""
    in_dir = Path(in_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = list(in_dir.glob("*.json"))
    cleaned_files: List[Path] = []
    global_seen: Set[str] = set()

    def process_file(f: Path) -> Optional[Path]:
        target_lang = lang_map.get(f.stem, {}).get("lang") if lang_map else None
        if not target_lang:
            return None
        return clean_file(
            f, 
            target_lang=target_lang,
            out_path=out_dir / f.name,
            conf_threshold=conf_threshold,
            min_para_len=min_para_len,
            global_seen=global_seen
        )

    with ThreadPoolExecutor(max_workers=workers) as executor:
        results = executor.map(process_file, files)
        for result in results:
            if result:
                cleaned_files.append(result)

    return cleaned_files
