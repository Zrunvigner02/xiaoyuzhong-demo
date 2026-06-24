from typing import Any, Dict
import sys
from pathlib import Path
import json

# Ensure project root is on sys.path so we can import src when running scrapy from scrapy_project
REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.cleaner.cleaner import clean_text
from src.db.mysql import load_db_config, init_schema, save_document


class CleanPipeline:
    def process_item(self, item: Dict[str, Any], spider=None):
        # item: {'url':..., 'text':..., 'lang_code': 'ace_Latn'}
        short_code = item.get('lang_code', '').split('_')[0]
        script_name = None
        # load languages config to get script
        try:
            langs = json.loads(Path('config/languages.json').read_text(encoding='utf-8'))
            script_name = langs.get(item.get('lang_code'), {}).get('script')
        except Exception:
            script_name = None
        from src.cleaner.cleaner import SCRIPT_RANGES
        script_regex = SCRIPT_RANGES.get(script_name)
        cleaned = clean_text(item.get('text', ''), target_lang=short_code, script_expect_regex=script_regex, conf_threshold=0.8)
        item['paragraphs'] = cleaned.get('paragraphs', [])
        return item


class DBPipeline:
    def open_spider(self, spider):
        # load db config
        try:
            self.db_cfg = load_db_config()
            init_schema(self.db_cfg)
        except Exception:
            self.db_cfg = None

    def process_item(self, item: Dict[str, Any], spider=None):
        if not self.db_cfg:
            return item
        paras = item.get('paragraphs', [])
        if not paras:
            return item
        try:
            save_document(self.db_cfg, url=item.get('url'), domain=item.get('url').split('/')[2] if item.get('url') else '', lang=item.get('lang_code'), paragraphs=paras)
        except Exception:
            pass
        return item
