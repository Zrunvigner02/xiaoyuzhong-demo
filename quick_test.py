#!/usr/bin/env python3
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

try:
    from src.crawler.extractor import extract_text
    
    test_html = "<html><body><p>Test paragraph with enough length to pass filters.</p></body></html>"
    result = extract_text(test_html, target_lang="ace_Arab", url="http://test.com")
    
    with open("test_result.txt", "w", encoding="utf-8") as f:
        if result:
            f.write(f"SUCCESS: Extracted {len(result.get('paragraphs', []))} paragraphs\n")
        else:
            f.write("RESULT: None returned\n")
        
except KeyError as e:
    with open("test_result.txt", "w", encoding="utf-8") as f:
        f.write(f"KEYERROR: {e}\n")
except Exception as e:
    with open("test_result.txt", "w", encoding="utf-8") as f:
        f.write(f"ERROR: {e}\n")