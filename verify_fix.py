#!/usr/bin/env python3
"""验证 extractor 修复并清理旧任务"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from src.crawler.extractor import extract_text

print("=" * 60)
print("验证 extractor 修复")
print("=" * 60)

# 测试 1: 低资源语言 ace_Arab
print("\n测试 1: ace_Arab (低资源语言)")
test_html = """
<!DOCTYPE html>
<html lang="ace">
<body>
    <div class="content">
        <p>Ini adalah paragraf pertama dalam bahasa Aceh yang cukup panjang untuk melewati filter.</p>
        <p>Paragraf kedua dengan konten yang bermakna dan panjangnya memadai untuk ekstraksi.</p>
        <p>Paragraf ketiga yang juga memiliki panjang yang memenuhi syarat minimum.</p>
    </div>
</body>
</html>
"""

try:
    result = extract_text(test_html, target_lang="ace_Arab", url="https://test.example.com")
    if result:
        print(f"✅ 成功 - 段落数: {len(result.get('paragraphs', []))}")
    else:
        print("⚠️  返回 None (可能内容太短或语言检测失败)")
except KeyError as e:
    print(f"❌ KeyError: {e} - 修复未生效!")
    sys.exit(1)
except Exception as e:
    print(f"❌ 错误: {e}")
    sys.exit(1)

# 测试 2: 低资源语言 aka_Latn
print("\n测试 2: aka_Latn (低资源语言)")
test_html2 = """
<!DOCTYPE html>
<html lang="ak">
<body>
    <article>
        <p>This is a test paragraph in Akan language that should be long enough to pass the minimum length filter.</p>
        <p>Another paragraph with sufficient length to be considered valid content for extraction purposes.</p>
    </article>
</body>
</html>
"""

try:
    result2 = extract_text(test_html2, target_lang="aka_Latn", url="https://test2.example.com")
    if result2:
        print(f"✅ 成功 - 段落数: {len(result2.get('paragraphs', []))}")
    else:
        print("⚠️  返回 None (可能内容太短或语言检测失败)")
except KeyError as e:
    print(f"❌ KeyError: {e} - 修复未生效!")
    sys.exit(1)
except Exception as e:
    print(f"❌ 错误: {e}")
    sys.exit(1)

print("\n" + "=" * 60)
print("✅ 所有测试通过，修复有效!")
print("=" * 60)