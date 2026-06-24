import asyncio
from .fetcher import fetch_many
from .extractor import extract_text
from pathlib import Path
import json

async def main(seed_urls, out_dir="data/raw", cfg: dict = None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    fetched = await fetch_many(seed_urls, cfg=cfg)
    for url, html in fetched.items():
        text = extract_text(html)
        if not text:
            continue
        fname = out / (str(abs(hash(url))) + ".json")
        with open(fname, "w", encoding="utf-8") as f:
            json.dump({"url": url, "text": text}, f, ensure_ascii=False)

if __name__ == "__main__":
    import sys
    seeds = sys.argv[1:]
    if not seeds:
        print("Provide seed URLs as args")
    else:
        from pathlib import Path
        cfg_path = Path("config/crawler.json")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
        asyncio.run(main(seeds, cfg=cfg))
