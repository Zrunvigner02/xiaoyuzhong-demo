import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from src.cleaner.cleaner import clean_text, SCRIPT_RANGES

# Test ace_Arab
arabic_regex = SCRIPT_RANGES.get("Arabic")
text = "Ini adalah paragraf pertama dalam bahasa Aceh yang cukup panjang untuk melewati filter. Paragraf kedua dengan konten yang bermakna."

result = clean_text(text, target_lang="ace_Arab", script_expect_regex=arabic_regex, conf_threshold=0.3, min_para_len=10)

with open("cleaner_test_result.txt", "w", encoding="utf-8") as f:
    if result.get('paragraphs'):
        f.write(f"SUCCESS: {len(result['paragraphs'])} paragraphs\n")
        f.write(f"First para: {result['paragraphs'][0][:50]}\n")
    else:
        f.write(f"FAILED: {result.get('reason', 'unknown')}\n")