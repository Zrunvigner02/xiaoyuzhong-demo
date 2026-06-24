#!/usr/bin/env python3
"""调试 cleaner 的具体问题"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from src.cleaner.cleaner import clean_text, SCRIPT_RANGES, remove_noise, paragraph_split, is_too_noisy, script_ratio

# 模拟实际文本（从日志看，atjehpost.com 提取到 1587 字符）
test_text = """
Ini adalah paragraf pertama dalam bahasa Aceh yang cukup panjang untuk melewati filter.
Paragraf kedua dengan konten yang bermakna dan panjangnya memadai untuk ekstraksi.
Paragraf ketiga yang juga memiliki panjang yang memenuhi syarat minimum.
"""

print("=" * 60)
print("调试 cleaner 处理流程")
print("=" * 60)

# 步骤 1: 去噪
print("\n步骤 1: 去噪")
cleaned_text = remove_noise(test_text)
print(f"原始长度: {len(test_text)}")
print(f"去噪后长度: {len(cleaned_text)}")
print(f"去噪后文本: {cleaned_text[:200]}")

# 步骤 2: 段落分割
print("\n步骤 2: 段落分割 (min_len=10)")
paras = paragraph_split(cleaned_text, min_len=10)
print(f"段落数量: {len(paras)}")
for i, p in enumerate(paras, 1):
    print(f"  段落 {i} (长度 {len(p)}): {p[:80]}...")

# 步骤 3: 检查每个段落
print("\n步骤 3: 检查段落质量")
script_regex = SCRIPT_RANGES.get("Arabic")
for i, p in enumerate(paras, 1):
    noisy = is_too_noisy(p)
    s_ratio = script_ratio(p, script_regex) if script_regex else 0
    print(f"  段落 {i}: 长度={len(p)}, 噪声={noisy}, 脚本比例={s_ratio:.4f}")

# 步骤 4: 完整清洗
print("\n步骤 4: 完整清洗流程")
result = clean_text(
    test_text,
    target_lang="ace_Arab",
    script_expect_regex=script_regex,
    conf_threshold=0.3,
    min_para_len=10
)

print(f"结果: {result.get('lang')}")
print(f"段落数: {len(result.get('paragraphs', []))}")
print(f"原因: {result.get('reason', 'N/A')}")
if result.get('paragraphs'):
    print("✅ 成功!")
else:
    print("❌ 失败 - 需要进一步调试")

print("\n" + "=" * 60)