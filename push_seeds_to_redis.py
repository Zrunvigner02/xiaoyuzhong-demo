"""Push seeds from config/seeds_by_lang.json into Redis queue used by scrapy-redis.

Usage:
  python scripts/push_seeds_to_redis.py         # push all seeds
  python scripts/push_seeds_to_redis.py --lang ace_Arab   # push only that lang
"""
import argparse
import json
from pathlib import Path
import redis

def load_seeds(path: Path):
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding='utf-8'))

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
    p = Path('config/seeds_by_lang.json')
    seeds = load_seeds(p)
    parser = argparse.ArgumentParser()
    parser.add_argument('--lang', help='Optional language code to push only')
    parser.add_argument('--redis', default='redis://127.0.0.1:6379', help='Redis URL')
    args = parser.parse_args()
    r = redis.Redis.from_url(args.redis)
    n = push_all(r, seeds, lang=args.lang)
    print(f'pushed {n} seeds to redis {args.redis}')

if __name__ == '__main__':
    main()
