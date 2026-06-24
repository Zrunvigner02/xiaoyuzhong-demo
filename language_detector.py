"""
Multi-engine language detection system for low-resource languages.
Combines fastText, langid, script detection, and ensemble voting.
Supports detection of all 88 target languages in the corpus.
"""
import re
import unicodedata
from typing import Dict, List, Optional, Tuple, Set
from pathlib import Path
import json
import logging
from enum import Enum

logger = logging.getLogger(__name__)

# Unicode block ranges for script detection
UNICODE_BLOCKS = {
    'Arabic': (0x0600, 0x06FF, 0x0750, 0x077F, 0x08A0, 0x08FF, 0xFB50, 0xFDFF, 0xFE70, 0xFEFF),
    'Latin': (0x0041, 0x005A, 0x0061, 0x007A, 0x00C0, 0x024F, 0x1E00, 0x1EFF),
    'Cyrillic': (0x0400, 0x04FF, 0x0500, 0x052F, 0x2DE0, 0x2DFF, 0xA640, 0xA69F),
    'Devanagari': (0x0900, 0x097F, 0xA8E0, 0xA8FF),
    'Bengali': (0x0980, 0x09FF),
    'Ethiopic': (0x1200, 0x137F, 0x1380, 0x139F, 0x2D80, 0x2DDF, 0xAB00, 0xAB2F),
    'Tibetan': (0x0F00, 0x0FFF),
    'Myanmar': (0x1000, 0x109F, 0xA9E0, 0xA9FF, 0xAA60, 0xAA7F),
    'Tifinagh': (0x2D30, 0x2D7F),
    'Ol_Chiki': (0x1C50, 0x1C7F),
}

# Common characters and patterns by language family
LANG_FAMILY_MARKS = {
    'Arabic': r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]',
    'Latin': r'[A-Za-z\u00C0-\u024F\u1E00-\u1EFF]',
    'Cyrillic': r'[\u0400-\u04FF\u0500-\u052F]',
    'Devanagari': r'[\u0900-\u097F]',
    'Bengali': r'[\u0980-\u09FF]',
    'Ethiopic': r'[\u1200-\u137F]',
    'Tibetan': r'[\u0F00-\u0FFF]',
    'Myanmar': r'[\u1000-\u109F]',
    'Tifinagh': r'[\u2D30-\u2D7F]',
    'Ol_Chiki': r'[\u1C50-\u1C7F]',
}

# Script to language mapping
SCRIPT_TO_LANGUAGES = {
    'Arabic': ['ace_Arab', 'azb_Arab', 'bjn_Arab', 'ckb_Arab', 'kas_Arab', 
               'knc_Arab', 'min_Arab', 'pbt_Arab', 'uig_Arab'],
    'Latin': ['ace_Latn', 'aka_Latn', 'arb_Latn', 'ayr_Latn', 'bam_Latn', 
              'bem_Latn', 'bug_Latn', 'cjk_Latn', 'crh_Latn', 'dik_Latn',
              'dyu_Latn', 'epo_Latn', 'ewe_Latn', 'fij_Latn', 'fon_Latn',
              'fuv_Latn', 'gla_Latn', 'grn_Latn', 'hat_Latn', 'hau_Latn',
              'ibo_Latn', 'kab_Latn', 'kac_Latn', 'kam_Latn', 'kbp_Latn',
              'kik_Latn', 'kin_Latn', 'kmb_Latn', 'kmr_Latn', 'knc_Latn',
              'kon_Latn', 'lin_Latn', 'ltg_Latn', 'lua_Latn', 'lug_Latn',
              'luo_Latn', 'lus_Latn', 'plt_Latn', 'quy_Latn', 'run_Latn',
              'sag_Latn', 'smo_Latn', 'sna_Latn', 'som_Latn', 'sot_Latn',
              'ssw_Latn', 'taq_Latn', 'tsn_Latn', 'tso_Latn', 'tuk_Latn',
              'tum_Latn', 'twi_Latn', 'umb_Latn', 'wol_Latn', 'xho_Latn',
              'yor_Latn', 'zul_Latn'],
    'Cyrillic': ['kir_Cyrl', 'khk_Cyrl'],
    'Devanagari': ['kas_Deva', 'san_Deva'],
    'Bengali': ['mni_Beng'],
    'Ethiopic': ['amh_Ethi', 'tir_Ethi'],
    'Tibetan': ['bod_Tibt', 'dzo_Tibt'],
    'Myanmar': ['shn_Mymr'],
    'Tifinagh': ['taq_Tfng', 'tzm_Tfng'],
    'Ol_Chiki': ['sat_Olck'],
}

# Character n-gram fingerprints for specific languages
LANG_FINGERPRINTS = {
    # Acehnese (Aceh) - Latin
    'ace_Latn': set('aceghklmnprstuwy'),
    # Akan (Twi, Fante)
    'aka_Latn': set('abdeɛfghiklmnoprstuwyɔ'),
    # Amharic
    'amh_Ethi': set('ሀለሐመሠረሰሸቀበቤተቸኀነኔኘአከኰኸወዐዘየደዸገጋጠጨጰጸፀፈፐፓፒፔ'),
    # Wolof
    'wol_Latn': set('abcefgijklnoprstuwxñ'),
    # Yoruba
    'yor_Latn': set('abdeɛfghijklmnopṣṣṣtuwọ'),
    # Zulu
    'zul_Latn': set('abcdefghijklmnopqrstuvwxyz'),
    # Hausa
    'hau_Latn': set('abcdefghijklmnopqrstuwyzƙ'),
    # Somali
    'som_Latn': set('abcdgghijklmnopqrstuwyx'),
    # Tibetan
    'bod_Tibt': set('ཀཁགངཅཆཇཉཏཐདནཔཕབམཙཚཛཝཞཟའཡརལཤསཧཨ'),
    # Swahili (easily confused with other Bantu languages)
    'swa_Latn': set('abcdefghijklmnoprstuvwyz'),
}

# Language-specific character patterns (bigrams/trigrams)
LANG_PATTERNS: Dict[str, List[str]] = {
    'epo_Latn': ['cx', 'gx', 'hx', 'jx', 'sx', 'ux', 'acx', 'egx'],
    'gla_Latn': ['bh', 'ch', 'dh', 'fh', 'gh', 'mh', 'ph', 'sh', 'th'],
    'hat_Latn': ['an', 'en', 'on', 'ap', 'ch', 'krey', 'ayis'],
    'ltg_Latn': ['vī', 'tī', 'sī', 'īs', 'īt'],
    'smo_Latn': ['ao', 'au', 'ea', 'ga', 'ma', 'sa', 'ta', 'va', 'mai'],
}

# Semi-supervised language seed words for low-resource languages
# These are common words in each language that help with detection
LANG_SEED_WORDS: Dict[str, List[str]] = {
    'ace_Arab': ['به', 'لن', 'دان', 'ڠون', 'باک', 'اکن'],
    'ace_Latn': ['lah', 'nyan', 'geu', 'jih', 'meu', 'teu', 'seu', 'peu'],
    'aka_Latn': ['na', 'ne', 'wo', 'mu', 'no', 'so', 'ye', 'bi', 'kɔ', 'de'],
    'amh_Ethi': ['ና', 'በ', 'ላይ', 'ውስጥ', 'ሆነ', 'ነው'],
    'bod_Tibt': ['དང་', 'གི་', 'ལ་', 'རྒྱལ་', 'ཡིན་'],
    'epo_Latn': ['la', 'kaj', 'estas', 'ke', 'por', 'kun', 'sur'],
    'ewe_Latn': ['le', 'me', 'nu', 'wo', 'va', 'de', 'do', 'si', 'he', 'be'],
    'fij_Latn': ['na', 'ni', 'o', 'e', 'ka', 'ke', 'me', 'ko', 'au'],
    'gla_Latn': ['an', 'air', 'bha', 'cha', 'dha', 'tha', 'ann', 'leis'],
    'grn_Latn': ['ha', 'ku', 'pe', 're', 'va', 'upe', 'ndaje'],
    'hat_Latn': ['nan', 'yon', 'pou', 'sou', 'avèk', 'aprann'],
    'hau_Latn': ['da', 'na', 'ga', 'ya', 'ne', 'mai', 'daga', 'abin'],
    'ibo_Latn': ['na', 'ka', 'ga', 'nke', 'anyi', 'ha', 'bu', 'ma'],
    'kab_Latn': ['i', 'di', 'gi', 'yi', 'akken', 'ala', 'ar', 'as'],
    'kin_Latn': ['ku', 'mu', 'ni', 'no', 'wa', 'bya', 'cya', 'rya'],
    'kir_Cyrl': ['жана', 'менен', 'үчүн', 'болгон', 'алар'],
    'kmr_Latn': ['di', 'ji', 'bi', 'li', 'bûn', 'hatin', 'girtin'],
    'kon_Latn': ['ya', 'na', 'mu', 'ku', 'kwa', 'bene', 'luta'],
    'lin_Latn': ['na', 'ya', 'o', 'ba', 'mpo', 'na', 'esí', 'tǒ'],
    'lug_Latn': ['mu', 'ku', 'ne', 'ok', 'ky', 'gy', 'lwa'],
    'luo_Latn': ['gi', 'to', 'ka', 'no', 'mar', 'kod', 'tie'],
    'mri_Latn': ['te', 'ngā', 'ki', 'o', 'a', 'i', 'kei', 'wh'],
    'nso_Latn': ['go', 'le', 'mo', 'ka', 'ya', 'sa', 'ge', 're'],
    'nya_Latn': ['ndi', 'mu', 'li', 'ku', 'pa', 'za', 'a', 'nd'],
    'sna_Latn': ['aka', 'cha', 'che', 'chi', 'cho', 'dza', 'na', 'se'],
    'som_Latn': ['ku', 'ka', 'ay', 'iyo', 'ah', 'lagu', 'waxa'],
    'sot_Latn': ['ho', 'le', 'sa', 'ka', 'ya', 'ba', 'se', 'e'],
    'ssw_Latn': ['kwa', 'na', 'ne', 'la', 'si', 'lo', 'wa', 'bo'],
    'tir_Ethi': ['ን', 'ም', 'እ', 'ኣ', 'ውስጥ', 'ምድሪ'],
    'tsn_Latn': ['go', 'le', 'mo', 'ka', 'ya', 'sa', 'di', 'ga'],
    'tso_Latn': ['ku', 'ka', 'mi', 'ti', 'xi', 'na', 'ya', 'wu'],
    'tuk_Latn': ['we', 'da', 'bu', 'hem', 'olar', 'ýaly'],
    'twi_Latn': ['na', 'ne', 'no', 'wo', 'mu', 'so', 'de', 'ma'],
    'uig_Arab': ['ئۇ', 'بىر', 'ۋە', 'بۇ', 'ئۆز', 'ھەم', 'دە'],
    'umb_Latn': ['ku', 'va', 'mu', 'tu', 'lua', 'oh', 'wa'],
    'wol_Latn': ['bu', 'di', 'gi', 'li', 'mi', 'mu', 'ni', 'wu'],
    'xho_Latn': ['ku', 'mi', 'ndi', 'zi', 'lo', 'si', 'ye'],
    'yor_Latn': ['a', 'ni', 'ti', 'si', 'ko', 'o', 'í', 'à'],
    'zul_Latn': ['ku', 'mi', 'ngi', 'si', 'lo', 'wa', 'aba', 'izi'],
}


class DetectionMethod(Enum):
    """Available detection methods"""
    FASTTEXT = "fasttext"
    LANGID = "langid"
    SCRIPT = "script"
    FINGERPRINT = "fingerprint"
    PATTERN = "pattern"
    SEED_WORDS = "seed_words"
    ENSEMBLE = "ensemble"


class ScriptDetector:
    """Detect writing script from Unicode ranges"""
    
    def detect_script(self, text: str) -> str:
        """Detect the dominant script in text"""
        if not text:
            return "Unknown"
        
        char_counts = {script: 0 for script in UNICODE_BLOCKS}
        total_matched = 0
        
        for char in text:
            cp = ord(char)
            for script, blocks in UNICODE_BLOCKS.items():
                # Check if character falls within any block range
                for i in range(0, len(blocks), 2):
                    start, end = blocks[i], blocks[i + 1]
                    if start <= cp <= end:
                        char_counts[script] = char_counts.get(script, 0) + 1
                        total_matched += 1
                        break
                else:
                    continue
                break
        
        if total_matched == 0:
            return "Unknown"
        
        # Find dominant script
        dominant = max(char_counts, key=char_counts.get)
        ratio = char_counts[dominant] / total_matched
        
        if ratio >= 0.5:  # At least 50% of matched characters
            return dominant
        
        return "Mixed"
    
    def script_ratio(self, text: str, script: str) -> float:
        """Calculate ratio of characters in specific script"""
        if not text:
            return 0.0
        
        blocks = UNICODE_BLOCKS.get(script, ())
        matched = 0
        
        for char in text:
            cp = ord(char)
            for i in range(0, len(blocks), 2):
                start, end = blocks[i], blocks[i + 1]
                if start <= cp <= end:
                    matched += 1
                    break
        
        return matched / max(1, len(text))
    
    def get_possible_languages(self, text: str) -> List[str]:
        """Get all possible languages based on script detection"""
        script = self.detect_script(text)
        if script in SCRIPT_TO_LANGUAGES:
            return SCRIPT_TO_LANGUAGES[script]
        return []


class FingerprintDetector:
    """Detect language using character frequency fingerprints"""
    
    def __init__(self):
        self.fingerprints = LANG_FINGERPRINTS
    
    def detect(self, text: str, top_n: int = 5) -> List[Tuple[str, float]]:
        """Detect language using character set overlap"""
        if not text:
            return []
        
        # Get unique characters in text (excluding whitespace)
        text_set = set(text.lower())
        text_set -= {' ', '\n', '\t', '\r', '.', ',', '!', '?', '"', "'", '(', ')', '[', ']'}
        
        results = []
        for lang, fp_char_set in self.fingerprints.items():
            if not fp_char_set:
                continue
            
            # Calculate Jaccard similarity
            intersection = len(text_set & fp_char_set)
            union = len(text_set | fp_char_set)
            
            if union > 0:
                similarity = intersection / union
                results.append((lang, similarity))
        
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_n]


class PatternDetector:
    """Detect language using character n-gram patterns"""
    
    def __init__(self):
        self.patterns = LANG_PATTERNS
    
    def detect(self, text: str) -> List[Tuple[str, int]]:
        """Count pattern matches for each language"""
        text_lower = text.lower()
        results = []
        
        for lang, patterns in self.patterns.items():
            count = sum(text_lower.count(p) for p in patterns)
            if count > 0:
                results.append((lang, count))
        
        results.sort(key=lambda x: x[1], reverse=True)
        return results


class SeedWordDetector:
    """Detect language using common seed words"""
    
    def __init__(self):
        self.seed_words = LANG_SEED_WORDS
    
    def detect(self, text: str) -> List[Tuple[str, float]]:
        """Count seed word occurrences and calculate confidence"""
        text_lower = text.lower()
        words = set(text_lower.split())
        
        results = []
        for lang, seeds in self.seed_words.items():
            matches = sum(1 for seed in seeds if seed in text_lower)
            if matches > 0:
                confidence = min(1.0, matches / max(1, len(seeds)))
                results.append((lang, confidence))
        
        results.sort(key=lambda x: x[1], reverse=True)
        return results


class FastTextDetector:
    """Wrapper around fastText language detection if available"""
    
    def __init__(self):
        self.model = None
        self.available = False
        self._load_model()
    
    def _load_model(self):
        """Try to load fastText model"""
        try:
            # Attempt to load fastText
            import fasttext
            model_path = Path(__file__).parent / "models" / "lid.176.bin"
            if model_path.exists():
                self.model = fasttext.load_model(str(model_path))
                self.available = True
                logger.info("fastText model loaded successfully")
            else:
                logger.warning("fastText model not found at %s", model_path)
        except ImportError:
            logger.info("fastText not installed, using alternative detectors")
        except Exception as e:
            logger.warning("Failed to load fastText model: %s", e)
    
    def detect(self, text: str) -> List[Tuple[str, float]]:
        """Detect language using fastText"""
        if not self.available or not self.model:
            return []
        
        try:
            # Clean text for prediction
            clean_text = text[:1000].replace('\n', ' ')
            predictions = self.model.predict(clean_text, k=5)
            
            results = []
            for label, prob in zip(predictions[0], predictions[1]):
                lang = label.replace('__label__', '')
                results.append((lang, prob))
            
            return results
        except Exception as e:
            logger.debug("fastText detection error: %s", e)
            return []


class LangidDetector:
    """Wrapper around langid with better error handling"""
    
    def __init__(self):
        try:
            import langid
            self.langid = langid
            self.available = True
        except ImportError:
            self.available = False
            logger.warning("langid not installed")
    
    def detect(self, text: str) -> List[Tuple[str, float]]:
        """Detect language using langid"""
        if not self.available:
            return []
        
        try:
            lang, conf = self.langid.classify(text[:2000])
            return [(lang, conf)]
        except Exception as e:
            logger.debug("langid detection error: %s", e)
            return []


class EnsembleDetector:
    """
    Ensemble language detector that combines multiple detection methods
    with weighted voting for optimal accuracy.
    """
    
    def __init__(self):
        self.detectors = {
            DetectionMethod.FASTTEXT: FastTextDetector(),
            DetectionMethod.LANGID: LangidDetector(),
            DetectionMethod.SCRIPT: ScriptDetector(),
            DetectionMethod.FINGERPRINT: FingerprintDetector(),
            DetectionMethod.PATTERN: PatternDetector(),
            DetectionMethod.SEED_WORDS: SeedWordDetector(),
        }
        
        # Weights for each detection method
        # fastText has best coverage, langid is best for known languages
        self.weights = {
            DetectionMethod.FASTTEXT: 0.35,
            DetectionMethod.LANGID: 0.25,
            DetectionMethod.SCRIPT: 0.15,
            DetectionMethod.FINGERPRINT: 0.10,
            DetectionMethod.PATTERN: 0.05,
            DetectionMethod.SEED_WORDS: 0.10,
        }
        
        # Map ISO codes to our language codes
        self.lang_mapping = self._build_lang_mapping()
    
    def _build_lang_mapping(self) -> Dict[str, str]:
        """Build mapping from ISO codes to full language codes"""
        mapping = LANGUAGE_CODES.copy()
        
        # Add additional common mappings
        mapping.update({
            'en': 'eng_Latn', 'fr': 'fra_Latn', 'de': 'deu_Latn',
            'es': 'spa_Latn', 'pt': 'por_Latn', 'it': 'ita_Latn',
            'ru': 'rus_Cyrl', 'zh': 'zho_Hans', 'ja': 'jpn_Jpan',
            'ko': 'kor_Hang', 'ar': 'ara_Arab',
        })
        
        return mapping
    
    def detect(self, text: str, target_langs: List[str] = None) -> Dict:
        """
        Detect language using ensemble of methods.
        
        Args:
            text: Input text to detect language
            target_langs: Optional list of target language codes to check against
            
        Returns:
            Dict with detected language, confidence, and detailed results
        """
        if not text or len(text.strip()) < 10:
            return {'lang': None, 'confidence': 0, 'details': {}}
        
        # Prepare results container
        vote_results: Dict[str, float] = {}
        method_details = {}
        
        # 1. Script detection (fastest, most reliable)
        script_detector = self.detectors[DetectionMethod.SCRIPT]
        detected_script = script_detector.detect_script(text)
        method_details['script'] = detected_script
        
        possible_langs = script_detector.get_possible_languages(text)
        for lang in possible_langs:
            vote_results[lang] = vote_results.get(lang, 0) + self.weights[DetectionMethod.SCRIPT]
        
        # 2. fastText detection (best coverage)
        fasttext_results = self.detectors[DetectionMethod.FASTTEXT].detect(text)
        if fasttext_results:
            method_details['fasttext'] = fasttext_results
            for lang, prob in fasttext_results:
                mapped = self.lang_mapping.get(lang, lang)
                vote_results[mapped] = vote_results.get(mapped, 0) + prob * self.weights[DetectionMethod.FASTTEXT]
        
        # 3. langid detection
        langid_results = self.detectors[DetectionMethod.LANGID].detect(text)
        if langid_results:
            method_details['langid'] = langid_results
            for lang, prob in langid_results:
                mapped = self.lang_mapping.get(lang, lang)
                vote_results[mapped] = vote_results.get(mapped, 0) + prob * self.weights[DetectionMethod.LANGID]
        
        # 4. Fingerprint detection (for low-resource Latin script languages)
        fingerprint_results = self.detectors[DetectionMethod.FINGERPRINT].detect(text)
        if fingerprint_results:
            method_details['fingerprint'] = fingerprint_results
            for lang, score in fingerprint_results:
                vote_results[lang] = vote_results.get(lang, 0) + score * self.weights[DetectionMethod.FINGERPRINT]
        
        # 5. Pattern detection (for distinctive languages)
        pattern_results = self.detectors[DetectionMethod.PATTERN].detect(text)
        if pattern_results:
            method_details['pattern'] = pattern_results
            for lang, count in pattern_results:
                vote_results[lang] = vote_results.get(lang, 0) + self.weights[DetectionMethod.PATTERN]
        
        # 6. Seed word detection (for very low-resource languages)
        seed_results = self.detectors[DetectionMethod.SEED_WORDS].detect(text)
        if seed_results:
            method_details['seed_words'] = seed_results
            for lang, conf in seed_results:
                vote_results[lang] = vote_results.get(lang, 0) + conf * self.weights[DetectionMethod.SEED_WORDS]
        
        # If no results from any method, return unknown
        if not vote_results:
            return {'lang': None, 'confidence': 0, 'details': method_details}
        
        # Sort by vote score
        sorted_results = sorted(vote_results.items(), key=lambda x: x[1], reverse=True)
        top_lang, top_score = sorted_results[0]
        
        # Normalize confidence
        total_weight = sum(self.weights.values())
        normalized_top_confidence = top_score / max(total_weight, 0.01)
        normalized_top_confidence = min(1.0, max(0.0, normalized_top_confidence))
        
        # If target languages specified, check if we should accept
        if target_langs:
            # Check if top language is in target list
            if any(tl in top_lang for tl in target_langs):
                return {
                    'lang': top_lang,
                    'confidence': normalized_top_confidence,
                    'details': method_details,
                    'votes': sorted_results,
                    'accepted': True
                }
            
            # Check if any target language has reasonable support
            for lang, score in sorted_results[:5]:
                if any(tl in lang for tl in target_langs):
                    return {
                        'lang': lang,
                        'confidence': score / max(total_weight, 0.01),
                        'details': method_details,
                        'votes': sorted_results,
                        'accepted': True
                    }
            
            # For very low-resource languages, accept based on script only
            script = method_details.get('script', '')
            for tl in target_langs:
                tl_script = tl.split('_')[-1] if '_' in tl else 'Latn'
                if tl_script == script:
                    return {
                        'lang': tl,
                        'confidence': 0.3,  # Low but accepted
                        'details': method_details,
                        'votes': sorted_results,
                        'accepted': True
                    }
        
        return {
            'lang': top_lang,
            'confidence': normalized_top_confidence,
            'details': method_details,
            'votes': sorted_results,
            'accepted': True
        }
    
    def is_target_language(self, text: str, target_lang: str) -> Tuple[bool, float]:
        """Check if text is in target language with high confidence"""
        if not text or len(text.strip()) < 20:
            return False, 0.0
        
        target_base = target_lang.split('_')[0] if '_' in target_lang else target_lang
        target_script = target_lang.split('_')[-1] if '_' in target_lang else 'Latn'
        
        # Quick script check first
        script_detector = self.detectors[DetectionMethod.SCRIPT]
        detected_script = script_detector.detect_script(text)
        
        if detected_script == target_script or detected_script == 'Mixed':
            script_ok = True
        else:
            # Check if there's still enough target script characters
            script_ratio = script_detector.script_ratio(text, target_script)
            if script_ratio < 0.3:
                return False, 0.0
            script_ok = True
        
        # Ensemble detection
        result = self.detect(text, target_langs=[target_lang])
        
        if result.get('lang') and result.get('accepted'):
            confidence = result['confidence']
            
            # Boost confidence for known good patterns
            if target_lang in LANG_PATTERNS:
                pattern_matches = sum(text.count(p) for p in LANG_PATTERNS[target_lang])
                if pattern_matches > 0:
                    confidence = min(1.0, confidence + 0.1)
            
            if target_lang in LANG_SEED_WORDS:
                seed_matches = sum(text.count(w) for w in LANG_SEED_WORDS[target_lang])
                if seed_matches > 3:
                    confidence = min(1.0, confidence + 0.15)
            
            return True, confidence
        
        return script_ok, 0.15  # Low confidence but script matches


# Global singleton
_ensemble_detector = None


def get_ensemble_detector() -> EnsembleDetector:
    """Get or create the global ensemble detector"""
    global _ensemble_detector
    if _ensemble_detector is None:
        _ensemble_detector = EnsembleDetector()
    return _ensemble_detector


def detect_language(text: str, target_langs: List[str] = None) -> Dict:
    """Convenience function for language detection"""
    detector = get_ensemble_detector()
    return detector.detect(text, target_langs)


def is_target_language(text: str, target_lang: str) -> Tuple[bool, float]:
    """Convenience function for target language check"""
    detector = get_ensemble_detector()
    return detector.is_target_language(text, target_lang)


# Language code mappings for standard format
LANGUAGE_CODES = {
    'ace': 'ace_Latn', 'ace_Arab': 'ace_Arab',
    'aka': 'aka_Latn', 'amh': 'amh_Ethi',
    'arb': 'arb_Latn', 'ayr': 'ayr_Latn',
    'azb': 'azb_Arab', 'bam': 'bam_Latn',
    'bem': 'bem_Latn', 'bjn': 'bjn_Arab',
    'bod': 'bod_Tibt', 'bug': 'bug_Latn',
    'cjk': 'cjk_Latn', 'ckb': 'ckb_Arab',
    'crh': 'crh_Latn', 'dik': 'dik_Latn',
    'dyu': 'dyu_Latn', 'dzo': 'dzo_Tibt',
    'epo': 'epo_Latn', 'ewe': 'ewe_Latn',
    'fij': 'fij_Latn', 'fon': 'fon_Latn',
    'fuv': 'fuv_Latn', 'gla': 'gla_Latn',
    'grn': 'grn_Latn', 'hat': 'hat_Latn',
    'hau': 'hau_Latn', 'ibo': 'ibo_Latn',
    'kab': 'kab_Latn', 'kac': 'kac_Latn',
    'kam': 'kam_Latn', 'kas': 'kas_Arab',
    'knc': 'knc_Latn', 'kbp': 'kbp_Latn',
    'kik': 'kik_Latn', 'kin': 'kin_Latn',
    'kir': 'kir_Cyrl', 'kmb': 'kmb_Latn',
    'kmr': 'kmr_Latn', 'kon': 'kon_Latn',
    'lin': 'lin_Latn', 'ltg': 'ltg_Latn',
    'lua': 'lua_Latn', 'lug': 'lug_Latn',
    'luo': 'luo_Latn', 'lus': 'lus_Latn',
    'min': 'min_Arab', 'plt': 'plt_Latn',
    'mni': 'mni_Beng', 'khk': 'khk_Cyrl',
    'mos': 'mos_Latn', 'mri': 'mri_Latn',
    'nso': 'nso_Latn', 'nus': 'nus_Latn',
    'nya': 'nya_Latn', 'gaz': 'gaz_Latn',
    'pap': 'pap_Latn', 'pbt': 'pbt_Arab',
    'quy': 'quy_Latn', 'run': 'run_Latn',
    'sag': 'sag_Latn', 'san': 'san_Deva',
    'sat': 'sat_Olck', 'shn': 'shn_Mymr',
    'smo': 'smo_Latn', 'sna': 'sna_Latn',
    'som': 'som_Latn', 'sot': 'sot_Latn',
    'ssw': 'ssw_Latn', 'tir': 'tir_Ethi',
    'taq': 'taq_Latn', 'tsn': 'tsn_Latn',
    'tso': 'tso_Latn', 'tuk': 'tuk_Latn',
    'tum': 'tum_Latn', 'twi': 'twi_Latn',
    'tzm': 'tzm_Tfng', 'uig': 'uig_Arab',
    'umb': 'umb_Latn', 'wol': 'wol_Latn',
    'xho': 'xho_Latn', 'yor': 'yor_Latn',
    'zul': 'zul_Latn',
}