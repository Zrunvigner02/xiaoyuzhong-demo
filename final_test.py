#!/usr/bin/env python3
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from src.cleaner.cleaner import clean_text

# 测试 ace_Arab - 使用实际可能遇到的文本
test_cases = [
    ("ace_Arab 拉丁文本", "Ini adalah paragraf pertama dalam bahasa Aceh yang cukup panjang untuk melewati filter."),
    ("ace_Arab 短文本", "Test paragraph."),
]

for name, text in test_cases:
    result = clean_text(text, target_lang="ace_Arab", conf_threshold=0.3, min_para_len=10)
    status = "✅ PASS" if result.get('paragraphs') else f"❌ FAIL ({result.get('reason')})"
    print(f"{name}: {status}")

print("\n测试完成")