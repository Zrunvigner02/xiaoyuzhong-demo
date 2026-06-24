"""Push seeds from multiple seed files into Redis queue used by scrapy-redis.

This script merges seeds from:
- config/seeds_by_lang.json
- config/seeds_additions.json

Usage:
  python scripts/push_seeds_with_additions.py         # push all seeds
  python scripts/push_seeds_with_additions.py --lang ace_Arab   # push only that lang
"""
import argparse
import json
from pathlib import Path
import redis

def load_merged_seeds():
    """Load and merge seeds from multiple files"""
    seeds_map = {}
    repo_root = Path(__file__).resolve().parents[1]  # scripts/ is one level down
    
    # Load seeds from both files
    for seed_file in ['seeds_by_lang.json', 'seeds_additions.json']:
        file_path = repo_root / 'config' / seed_file
        if file_path.exists():
            try:
                current_seeds = json.loads(file_path.read_text(encoding='utf-8'))
                for lang_code, urls in current_seeds.items():
                    if lang_code not in seeds_map:
                        seeds_map[lang_code] = []
                    seeds_map[lang_code].extend(urls)
            except Exception as e:
                print(f"Warning: Failed to load {file_path}: {e}")
                continue
    return seeds_map

def push_all(r, seeds_map, lang=None, redis_key='scrapy:start_urls'):
    count = 0
    if lang:
        lst = seeds_map.get(lang, [])
        for u in lst:
            payload = json.dumps({'url': u, 'lang': lang}, ensure_ascii=False)
            r.rpush(redis_key, payload)
            count += 1
    else:
        for k, lst in seeds_map.items():
            for u in lst:
                payload = json.dumps({'url': u, 'lang': k}, ensure_ascii=False)
                r.rpush(redis_key, payload)
                count += 1
    return count

def main():
    seeds = load_merged_seeds()
    parser = argparse.ArgumentParser()
    parser.add_argument('--lang', help='Optional language code to push only')
    parser.add_argument('--redis', default='redis://127.0.0.1:6379', help='Redis URL')
    args = parser.parse_args()
    r = redis.Redis.from_url(args.redis)
    n = push_all(r, seeds, lang=args.lang)
    print(f'Pushed {n} seeds to redis {args.redis} (merged from multiple files)')

if __name__ == '__main__':
    main()
