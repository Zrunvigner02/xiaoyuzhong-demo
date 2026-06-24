import asyncio
import traceback
import json
import sys
import httpx
from pathlib import Path
from urllib.parse import urlparse

# Ensure project root is on sys.path
HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

async def test_proxy_connectivity(proxy_url):
    """Test if a proxy is working by connecting to httpbin.org/ip"""
    try:
        async with httpx.AsyncClient(proxies={"http://": proxy_url, "https://": proxy_url}, timeout=10.0) as client:
            response = await client.get("https://httpbin.org/ip")
            if response.status_code == 200:
                return True, response.json().get("origin", "unknown")
            return False, f"HTTP {response.status_code}"
    except Exception as e:
        return False, str(e)

def main():
    try:
        from src.crawler.fetcher import fetch_many, load_config
    except Exception as e:
        print("=" * 60)
        print("IMPORT ERROR: 无法导入爬虫模块")
        print(f"错误信息: {repr(e)}")
        print("=" * 60)
        traceback.print_exc()
        return

    # Load config
    cfg_path = HERE / "config" / "crawler.json"
    if not cfg_path.exists():
        print(f"配置文件不存在: {cfg_path}")
        return
    
    cfg = load_config(cfg_path)
    print(f"\n当前爬虫配置: {json.dumps(cfg, indent=2, ensure_ascii=False)}")

    # Test proxy connectivity
    print("\n" + "=" * 60)
    print("测试代理连通性")
    print("=" * 60)
    
    proxies = cfg.get("proxies", [])
    if not proxies:
        print("警告: 配置中没有找到代理设置")
        print("请检查config/crawler.json中的proxies配置")
    else:
        for proxy in proxies:
            success, info = asyncio.run(test_proxy_connectivity(proxy))
            status = "✓ 成功" if success else "✗ 失败"
            print(f"{status} - 代理: {proxy}")
            print(f"  详细信息: {info}")

    # Test URLs - including multilingual sites
    test_urls = [
        "https://en.wikipedia.org/wiki/Main_Page",  # English
        "https://zh.wikipedia.org/wiki/%E9%A6%96%E9%A1%B5",  # Chinese
        "https://bo.wikipedia.org/wiki/%E0%BD%A6%E0%BD%BC%E0%BD%82%E0%BC%8B%E0%BD%96",  # Tibetan
        "https://crh.wikipedia.org/wiki/Q%C4%B1r%C4%B1m",  # Crimean Tatar
        "https://www.bbc.com/hausa",  # Hausa
        "https://www.rfa.org/tibetan"  # Tibetan news
    ]
    
    for url in test_urls:
        print("\n" + "=" * 60)
        print(f"正在测试: {url}")
        print("=" * 60)
        
        try:
            res = asyncio.run(fetch_many([url], cfg))
            html = res.get(url)
            
            if html is None:
                print("结果: 获取失败 (None)")
                print("可能原因:")
                print("- 代理配置不正确")
                print("- 目标网站拒绝访问")
                print("- 反爬机制拦截")
            elif len(html) < 200:
                print(f"结果: 内容过短 ({len(html)} 字符)")
                print(f"内容预览: {html[:200]}")
                print("可能原因:")
                print("- 代理被目标网站限制")
                print("- 获取到的是验证页面")
            else:
                print(f"结果: 获取成功")
                print(f"内容长度: {len(html)} 字符")
                print(f"域名: {urlparse(url).netloc}")
                print(f"内容预览: {html[:500]}...")
                
        except Exception as e:
            print(f"运行时错误: {repr(e)}")
            traceback.print_exc()
    
    print("\n测试完成!")
    print("建议:")
    if not proxies:
        print("- 请确保在config/crawler.json中配置了正确的代理")
    print("- 如果代理测试失败，请检查代理是否可用")
    print("- 对于小语种网站，可能需要特定的代理设置")

if __name__ == "__main__":
    main()
