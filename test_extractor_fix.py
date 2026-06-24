#!/usr/bin/env python3
"""测试 extractor 修复是否有效"""

import sys
from pathlib import Path

# 添加项目根目录到路径
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from src.crawler.extractor import extract_text

# 测试 HTML 内容
test_html = """
<!DOCTYPE html>
<html lang="ace">
<head>
    <meta charset="UTF-8">
    <title>Test Page</title>
</head>
<body>
    <div class="content">
        <p>Ini adalah paragraf pertama dalam bahasa Aceh. Paragraf ini cukup panjang untuk melewati filter panjang minimum.</p>
        <p>Ini adalah paragraf kedua yang juga dalam bahasa Aceh dan memiliki konten yang cukup panjang.</p>
        <p>Paragraf ketiga dengan konten yang bermakna dan panjangnya melebihi batas minimum yang ditetapkan.</p>
    </div>
</body>
</html>
"""

print("测试 extract_text 函数...")
print(f"目标语言: ace_Arab (低资源语言)")

try:
    result = extract_text(test_html, target_lang="ace_Arab", url="https://test.example.com")
    
    if result:
        print("\n✅ 提取成功!")
        print(f"检测到的语言: {result.get('lang')}")
        print(f"段落数量: {len(result.get('paragraphs', []))}")
        print(f"总文本长度: {len(result.get('text', ''))}")
        print("\n前两个段落:")
        for i, para in enumerate(result.get('paragraphs', [])[:2], 1):
            print(f"{i}. {para[:100]}...")
    else:
        print("\n❌ 提取失败 - 返回 None")
        
except KeyError as e:
    print(f"\n❌ KeyError: {e}")
    print("修复未生效，仍然存在键访问错误")
    sys.exit(1)
except Exception as e:
    print(f"\n❌ 其他错误: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)

print("\n✅ 测试通过，修复有效!")