#!/usr/bin/env python3
"""测试完整流程：从提取到清洗"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from src.crawler.extractor import extract_text
from src.cleaner.cleaner import clean_text, SCRIPT_RANGES

print("=" * 60)
print("测试完整流程")
print("=" * 60)

# 模拟真实的 HTML 内容（类似 atjehpost.com）
html_content = """
<!DOCTYPE html>
<html>
<head>
    <title>Atjeh Post - Berita Aceh</title>
</head>
<body>
    <div class="content">
        <article>
            <h1>Berita Terbaru dari Aceh</h1>
            <p>Ini adalah artikel berita pertama yang membahas tentang perkembangan terkini di Aceh. 
            Artikel ini cukup panjang dan mengandung informasi yang bermakna untuk dibaca.</p>
            
            <p>Paragraf kedua membahas tentang budaya dan tradisi masyarakat Aceh yang masih 
            lestari hingga saat ini. Budaya Aceh sangat kaya dan perlu dilestarikan untuk 
            generasi mendatang.</p>
            
            <p>Paragraf ketiga membahas tentang pembangunan infrastruktur di Aceh yang 
            terus berkembang dari tahun ke tahun. Pemerintah Aceh berkomitmen untuk 
            meningkatkan kualitas hidup masyarakat.</p>
        </article>
    </div>
</body>
</html>
"""

print("\n步骤 1: 文本提取")
extracted = extract_text(html_content, target_lang="ace_Arab", url="https://www.atjehpost.com")

if not extracted:
    print("❌ 提取失败")
    sys.exit(1)

print(f"✅ 提取成功")
print(f"  文本长度: {len(extracted.get('text', ''))}")
print(f"  段落数量: {len(extracted.get('paragraphs', []))}")

print("\n步骤 2: 文本清洗")
script_regex = SCRIPT_RANGES.get("Arabic")
cleaned = clean_text(
    extracted.get('text', ''),
    target_lang="ace_Arab",
    script_expect_regex=script_regex,
    conf_threshold=0.3,
    min_para_len=10
)

print(f"结果: {cleaned.get('lang')}")
print(f"段落数: {len(cleaned.get('paragraphs', []))}")
print(f"原因: {cleaned.get('reason', 'N/A')}")

if cleaned.get('paragraphs'):
    print("\n✅ 清洗成功!")
    print("前两个段落:")
    for i, p in enumerate(cleaned['paragraphs'][:2], 1):
        print(f"  {i}. {p[:100]}...")
else:
    print("\n❌ 清洗失败")
    print("\n调试信息:")
    print(f"  总段落数 (清洗前): {len(extracted.get('paragraphs', []))}")
    if extracted.get('paragraphs'):
        print("  提取的段落:")
        for i, p in enumerate(extracted['paragraphs'][:3], 1):
            print(f"    {i}. {p[:80]}...")

print("\n" + "=" * 60)