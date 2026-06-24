#!/usr/bin/env python3
"""测试 cleaner 修复是否有效"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from src.cleaner.cleaner import clean_text, SCRIPT_RANGES

print("=" * 60)
print("测试 cleaner 修复")
print("=" * 60)

# 测试 ace_Arab (阿拉伯文)
print("\n测试 1: ace_Arab - 阿拉伯文段落")
arabic_text = """
Ini adalah paragraf pertama dalam bahasa Aceh yang cukup panjang untuk melewati filter.
Paragraf kedua dengan konten yang bermakna dan panjangnya memadai untuk ekstraksi.
Paragraf ketiga yang juga memiliki panjang yang memenuhi syarat minimum.
"""

script_regex = SCRIPT_RANGES.get("Arabic")
print(f"脚本正则: {script_regex}")

try:
    result = clean_text(
        arabic_text,
        target_lang="ace_Arab",
        script_expect_regex=script_regex,
        conf_threshold=0.3,
        min_para_len=10
    )
    
    print(f"结果状态: {result.get('lang')}")
    print(f"段落数量: {len(result.get('paragraphs', []))}")
    print(f"原因: {result.get('reason', 'N/A')}")
    
    if result.get('paragraphs'):
        print("✅ 清洗成功!")
        for i, p in enumerate(result['paragraphs'][:2], 1):
            print(f"  段落{i}: {p[:80]}...")
    else:
        print("❌ 清洗后无有效段落")
        
except Exception as e:
    print(f"❌ 错误: {e}")
    import traceback
    traceback.print_exc()

# 测试 aka_Latn (拉丁文)
print("\n测试 2: aka_Latn - 拉丁文段落")
latin_text = """
This is a test paragraph in Akan language that should be long enough to pass the minimum length filter.
Another paragraph with sufficient length to be considered valid content for extraction purposes.
Third paragraph with enough content to meet the requirements for processing.
"""

script_regex_latin = SCRIPT_RANGES.get("Latin")
print(f"脚本正则: {script_regex_latin}")

try:
    result2 = clean_text(
        latin_text,
        target_lang="aka_Latn",
        script_expect_regex=script_regex_latin,
        conf_threshold=0.3,
        min_para_len=10
    )
    
    print(f"结果状态: {result2.get('lang')}")
    print(f"段落数量: {len(result2.get('paragraphs', []))}")
    print(f"原因: {result2.get('reason', 'N/A')}")
    
    if result2.get('paragraphs'):
        print("✅ 清洗成功!")
        for i, p in enumerate(result2['paragraphs'][:2], 1):
            print(f"  段落{i}: {p[:80]}...")
    else:
        print("❌ 清洗后无有效段落")
        
except Exception as e:
    print(f"❌ 错误: {e}")
    import traceback
    traceback.print_exc()

print("\n" + "=" * 60)
print("测试完成")
print("=" * 60)