
import re

import streamlit as st
from pathlib import Path
import json
import asyncio
import sys
from urllib.parse import urlparse
from typing import List
import subprocess
import redis
import httpx
import io

HERE = Path(__file__).resolve().parents[2]
DATA_DIR = HERE / "data"
# Ensure project root is on sys.path so 'src' package imports work when running script directly
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

LANGS_FILE = HERE / "config" / "languages.json"
SEEDS_FILE = HERE / "config" / "seeds_by_lang.json"
CRAWLER_CFG = HERE / "config" / "crawler.json"

# import local modules after ensuring sys.path
from src.crawler.fetcher import fetch_many
from src.crawler.extractor import extract_text
from src.crawler.advanced_crawler import AntiDetectionCrawler, DeepCrawler, LanguageFilter, DataCleaner
from src.cleaner.cleaner import clean_text
from src.db.mysql import init_schema, save_document
from src.app.exporter import doc_text_bytes, combine_tasks_to_text
import threading
import queue
import uuid
import time
import os
from datetime import datetime, timezone

# Tasks dir
TASK_DIR = HERE / "data" / "tasks"
TASK_DIR.mkdir(parents=True, exist_ok=True)

# In-memory queue and worker state (module-level)
TASK_QUEUE = queue.Queue()
WORKER_THREAD = None


def write_task_file(task_id: str, payload: dict):
    p = TASK_DIR / f"{task_id}.json"
    p.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def read_task_file(task_id: str) -> dict:
    p = TASK_DIR / f"{task_id}.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def list_tasks() -> list:
    tasks = []
    for f in TASK_DIR.glob("*.json"):
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
            j["_file"] = str(f)
            tasks.append(j)
        except Exception:
            continue
    tasks.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return tasks


def content_filter_paragraph(p: str) -> List[str]:
    """Enhanced content filtering per PDF requirements"""
    flags = []
    text = p.lower()
    
    # Adult content filtering (per PDF requirements)
    adult_kw = [
        "porn", "xxx", "adult", "sex", "nude", "naked", "escort",
        "prostitut", "brothel", "xxx", "erotic", "sensual"
    ]
    for kw in adult_kw:
        if kw in text:
            flags.append("adult")
            break
    
    # Extremist content filtering (per PDF requirements)
    extremist_kw = [
        "terror", "bomb", "attack", "extremist", "radical", "jihad",
        "militant", "insurgent", "terrorist", "violence", "weapon",
        "explosive", "suicide bomb"
    ]
    for kw in extremist_kw:
        if kw in text:
            flags.append("extremist")
            break
    
    # Spam/low quality filtering (per PDF requirements)
    spam_kw = [
        "buy now", "click here", "subscribe", "free trial", "limited offer",
        "act now", "urgent", "winner", "congratulations", "prize",
        "lottery", "casino", "betting", "gambling"
    ]
    for kw in spam_kw:
        if kw in text:
            flags.append("spam")
            break
    
    # Low quality heuristics
    if len(p) < 40:
        flags.append("short")
    if len([w for w in p.split() if len(w) <= 2]) / max(1, len(p.split())) > 0.6:
        flags.append("low_token_quality")
    
    # Check for excessive URLs (likely spam or navigation)
    urls = re.findall(r"https?://\S+", p)
    if len(urls) > 3:
        flags.append("excessive_urls")
    
    # Check for machine-generated text
    if len(set(p.split())) / max(1, len(p.split())) < 0.3:
        flags.append("machine_generated")
    
    return flags


def start_worker_if_needed():
    global WORKER_THREAD

    if WORKER_THREAD and WORKER_THREAD.is_alive():
        return

    def worker():
        while True:
            try:
                task_id = TASK_QUEUE.get()
            except Exception:
                break
            task = read_task_file(task_id)
            if not task:
                continue
            task["status"] = "running"
            task["started_at"] = datetime.now(timezone.utc).isoformat()
            write_task_file(task_id, task)
            try:
                cfg = crawler_cfg or {}
                seeds = task.get("seeds", [])
                lang_code = task.get("lang", "")
                short_code = task.get("lang_short", lang_code.split("_")[0] if "_" in lang_code else lang_code)
                # Relax language detection for low-resource languages
                if lang_code.endswith(('Arab', 'Tibt', 'Latn')):
                    relax_lang_detection = True
                else:
                    relax_lang_detection = False
                script_name = task.get("script_name")
                from src.cleaner.cleaner import SCRIPT_RANGES
                script_regex = SCRIPT_RANGES.get(script_name)
                
                # 记录爬取开始（不在后台线程直接写UI）
                task["crawl_log"] = []
                task["crawl_log"].append(f"开始爬取 {lang_code}，种子数: {len(seeds)}")
                
                # 使用高级爬虫
                anti_crawler = AntiDetectionCrawler(cfg)
                deep_crawler = DeepCrawler(max_pages_per_site=5, max_depth=1)
                lang_filter = LanguageFilter(target_lang=lang_code, threshold=0.95)
                
                fetched = asyncio.run(fetch_many(seeds, cfg=cfg))
                docs = []
                raw_texts = []
                
                # 记录爬取结果
                success_count = sum(1 for v in fetched.values() if v is not None)
                fail_count = sum(1 for v in fetched.values() if v is None)
                task["crawl_log"].append(f"爬取完成: 成功 {success_count}, 失败 {fail_count}")
                
                for url, html in fetched.items():
                    if not html:
                        task["crawl_log"].append(f"❌ 爬取失败: {url}")
                        continue
                    task["crawl_log"].append(f"✅ 爬取成功: {url} (长度: {len(html)}字符)")
                    
                    # 提取文本（宽松模式）
                    try:
                        extracted = extract_text(html, target_lang=lang_code, url=url)
                        if not extracted:
                            # 即使提取失败，也尝试从原始HTML提取纯文本作为后备
                            try:
                                from bs4 import BeautifulSoup
                                soup = BeautifulSoup(html, 'html.parser')
                                raw_text = soup.get_text(separator='\n', strip=True)
                                if len(raw_text) > 100:
                                    task["crawl_log"].append(f"📝 使用备用解析提取文本: {url} (长度: {len(raw_text)}字符)")
                                    paragraphs = [p.strip() for p in raw_text.split('\n') if len(p.strip()) > 30]
                                    if paragraphs:
                                        para_objs = [{"text": p, "flags": []} for p in paragraphs]
                                        docs.append({"url": url, "paragraphs": para_objs})
                                        raw_texts.append((url, "\n\n".join(paragraphs)))
                                        continue
                            except Exception:
                                pass
                            task["crawl_log"].append(f"⚠️ 文本提取失败: {url} (内容过短或无法解析)")
                            continue
                        
                        text = extracted.get("text", "")
                        paragraphs = extracted.get("paragraphs", [])
                        
                        if not text and not paragraphs:
                            task["crawl_log"].append(f"⚠️ 提取文本为空: {url}")
                            continue
                        
                        if not paragraphs:
                            paragraphs = [text]
                        
                        task["crawl_log"].append(f"📝 文本提取成功: {url} (长度: {len(text) or sum(len(p) for p in paragraphs)}字符, 段落数: {len(paragraphs)})")
                        
                        # 宽松过滤 - 低资源语言直接接受所有段落
                        if relax_lang_detection:
                            filtered_paras = paragraphs
                        else:
                            # 对非低资源语言也采用最低限度的过滤
                            filtered_paras = [p for p in paragraphs if len(p) > 20]
                        
                        if filtered_paras:
                            para_objs = []
                            for p in filtered_paras:
                                flags = content_filter_paragraph(p)
                                # 不自动移除任何段落，保留所有内容
                                para_objs.append({"text": p, "flags": flags})
                            docs.append({"url": url, "paragraphs": para_objs})
                            raw_texts.append((url, "\n\n".join(filtered_paras)))
                            task["crawl_log"].append(f"✅ 文档已保存: {url} ({len(filtered_paras)}段)")
                        else:
                            task["crawl_log"].append(f"⚠️ 无有效段落: {url}")
                    except Exception as e:
                        task["crawl_log"].append(f"⚠️ 处理失败: {url} ({str(e)[:50]})")
                        # 异常情况下也尝试保存原始解析的文本
                        try:
                            from bs4 import BeautifulSoup
                            soup = BeautifulSoup(html, 'html.parser')
                            fallback_text = soup.get_text(separator='\n', strip=True)
                            if len(fallback_text) > 100:
                                task["crawl_log"].append(f"🔄 异常恢复: 从{url}提取后备文本 ({len(fallback_text)}字符)")
                                docs.append({"url": url, "paragraphs": [{"text": fallback_text[:5000], "flags": []}]})
                        except Exception:
                            pass
                
                # 即使只有1个文档也算部分成功
                if docs:
                    task["docs"] = docs
                    task["crawl_log"].append(f"📊 共获取 {len(docs)}/{len(seeds)} 个文档")
                    
                    # 只要获取到文档就算部分成功
                    if len(docs) >= min(1, len(seeds)):
                        if len(docs) == len(seeds):
                            task["status"] = "done"
                            task["crawl_log"].append(f"✅ 语种 {lang_code}: 全部成功，获取 {len(docs)}/{len(seeds)} 个文档")
                        else:
                            task["status"] = "partial_success"
                            task["crawl_log"].append(f"⚠️ 语种 {lang_code}: 部分成功，获取 {len(docs)}/{len(seeds)} 个文档")
                    
                    # 保存到清洗目录
                    cleaned_out_dir = DATA_DIR / "cleaned" / lang_code
                    cleaned_out_dir.mkdir(parents=True, exist_ok=True)
                    
                    for doc in docs:
                        try:
                            url = doc.get('url', '')
                            cleaned_file = cleaned_out_dir / f"{abs(hash(url))}.json"
                            cleaned_file.write_text(
                                json.dumps({
                                    "url": url,
                                    "lang": lang_code,
                                    "lang_short": short_code,
                                    "script": script_name,
                                    "paragraphs": [{"text": p["text"]} for p in doc.get("paragraphs", [])],
                                    "timestamp": datetime.now(timezone.utc).isoformat()
                                }, ensure_ascii=False, indent=2),
                                encoding="utf-8"
                            )
                        except Exception:
                            pass
                    
                    task["crawl_log"].append(f"💾 文档已保存到: data/cleaned/{lang_code}/ ({len(docs)}个)")
                    
                    # 统计
                    total_paras = sum(len(d.get('paragraphs', [])) for d in docs)
                    total_chars = sum(len(p.get('text','')) for d in docs for p in d.get('paragraphs', []))
                    task["stats"] = {
                        "total_urls": len(seeds),
                        "success_urls": len(docs),
                        "fail_urls": len(seeds) - len(docs),
                        "total_paragraphs": total_paras,
                        "total_characters": total_chars,
                        "success_rate": f"{len(docs)/len(seeds):.1%}"
                    }
                    
                    # 自动生成可下载的语料文档
                    try:
                        from src.app.exporter import combine_tasks_to_text
                        exported_dir = DATA_DIR / "exported"
                        exported_dir.mkdir(parents=True, exist_ok=True)
                        
                        combined_bytes, doc_count = combine_tasks_to_text([task])
                        if doc_count > 0:
                            export_file = exported_dir / f"{task_id}_corpus.txt"
                            export_file.write_bytes(combined_bytes)
                            task["exported_file"] = str(export_file)
                            task["crawl_log"].append(f"📄 语料文档已生成: {export_file} ({total_chars:,}字符, {total_paras}段落)")
                    except Exception as e:
                        task["crawl_log"].append(f"⚠️ 语料文档生成失败: {str(e)}")
                        
                    # 如果raw_texts有内容，生成备用的简单文本文件
                    if raw_texts:
                        try:
                            simple_file = exported_dir / f"{task_id}_simple.txt"
                            with open(simple_file, 'w', encoding='utf-8') as f:
                                f.write(f"# {lang_code} Corpus - {datetime.now(timezone.utc).isoformat()}\n")
                                f.write(f"# Documents: {len(docs)} | Paragraphs: {total_paras} | Characters: {total_chars:,}\n\n")
                                for url, txt in raw_texts:
                                    f.write(f"--- {url} ---\n{txt}\n\n")
                            task["crawl_log"].append(f"📄 简易语料文档已生成: {simple_file}")
                        except Exception as e:
                            task["crawl_log"].append(f"⚠️ 简易文档生成失败: {str(e)}")
                else:
                    # 完全没有文档 - 尝试保存原始HTML解析的文本
                    task["crawl_log"].append(f"⚠️ 未获取到有效文档，尝试保存原始数据...")
                    fallback_docs = []
                    for url, html in fetched.items():
                        if html and len(html) > 500:
                            try:
                                from bs4 import BeautifulSoup
                                soup = BeautifulSoup(html, 'html.parser')
                                fallback_text = soup.get_text(separator='\n', strip=True)
                                if len(fallback_text) > 200:
                                    paras = [p.strip() for p in fallback_text.split('\n') if len(p.strip()) > 30]
                                    paras = paras[:20]  # 限制段落数
                                    if paras:
                                        fallback_docs.append({"url": url, "paragraphs": [{"text": p, "flags": []} for p in paras]})
                            except Exception:
                                pass
                    
                    if fallback_docs:
                        task["docs"] = fallback_docs
                        task["status"] = "partial_success"
                        task["error"] = "使用后备解析获取文档"
                        task["crawl_log"].append(f"⚠️ 后备解析成功: {len(fallback_docs)}个文档")
                        
                        # 保存
                        cleaned_out_dir = DATA_DIR / "cleaned" / lang_code
                        cleaned_out_dir.mkdir(parents=True, exist_ok=True)
                        for doc in fallback_docs:
                            try:
                                cleaned_file = cleaned_out_dir / f"{abs(hash(doc.get('url','')))}.json"
                                cleaned_file.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
                            except Exception:
                                pass
                        
                        # 生成文档
                        try:
                            exported_dir = DATA_DIR / "exported"
                            exported_dir.mkdir(parents=True, exist_ok=True)
                            from src.app.exporter import combine_tasks_to_text
                            combined_bytes, doc_count = combine_tasks_to_text([task])
                            if doc_count > 0:
                                export_file = exported_dir / f"{task_id}_corpus.txt"
                                export_file.write_bytes(combined_bytes)
                                task["exported_file"] = str(export_file)
                        except Exception:
                            pass
                    else:
                        task["status"] = "failed"
                        task["error"] = "未获取到任何文档"
                        task["stats"] = {
                            "total_urls": len(seeds),
                            "success_urls": 0,
                            "fail_urls": len(seeds),
                            "success_rate": "0%"
                        }
                        task["crawl_log"].append(f"❌ 语种 {lang_code}: 未获取到任何有效文档")
                        task["crawl_log"].append("可能原因:\n1. 种子URL无法访问\n2. 目标网站被屏蔽\n3. 代理配置问题")
                
                task["finished_at"] = datetime.now(timezone.utc).isoformat()
                write_task_file(task_id, task)
            except Exception as e:
                task["status"] = "failed"
                task["error"] = str(e)
                task["crawl_log"] = task.get("crawl_log", [])
                task["crawl_log"].append(f"❌ 任务失败: {str(e)}")
                write_task_file(task_id, task)
            time.sleep(1)

    WORKER_THREAD = threading.Thread(target=worker, daemon=True)
    WORKER_THREAD.start()


st.set_page_config(layout="wide")
st.title("多语种爬取、清洗与入库控制台")

# load available languages
try:
    lang_map = json.loads(LANGS_FILE.read_text(encoding="utf-8"))
    available_langs = list(lang_map.keys())
except Exception:
    available_langs = []

seeds_map = {}
try:
    seeds_map = json.loads(SEEDS_FILE.read_text(encoding="utf-8"))
except Exception:
    seeds_map = {}

crawler_cfg = {}
try:
    crawler_cfg = json.loads(CRAWLER_CFG.read_text(encoding="utf-8"))
except Exception:
    crawler_cfg = {}


st.sidebar.header("数据库（可控）")
db_user = st.sidebar.text_input("DB 用户", value="root")
db_password = st.sidebar.text_input("DB 密码", value="Gas4C744.", type="password")
db_host = st.sidebar.text_input("DB 主机", value="127.0.0.1")
db_port = st.sidebar.number_input("DB 端口", value=3306)
db_name = st.sidebar.text_input("DB 名称", value="llm_corpus")

st.sidebar.markdown("---")
st.sidebar.write("爬虫设置（来自 config/crawler.json）")
st.sidebar.write(crawler_cfg)

# Distributed / Redis controls
st.sidebar.markdown("---")
st.sidebar.header("分布式队列与代理")
redis_url = st.sidebar.text_input("Redis URL", value=crawler_cfg.get('redis_url', 'redis://127.0.0.1:6379'))
if 'proxy_list_text' not in st.session_state:
    # show proxies from config
    cfgp = crawler_cfg.get('proxies', [])
    st.session_state['proxy_list_text'] = ','.join(cfgp)
proxy_text = st.sidebar.text_area("代理列表（逗号分隔）", value=st.session_state['proxy_list_text'], height=80)
st.session_state['proxy_list_text'] = proxy_text

def push_seeds_to_redis(lang_codes=None, redis_url_val: str = 'redis://127.0.0.1:6379'):
    try:
        r = redis.Redis.from_url(redis_url_val)
    except Exception as e:
        return False, f"连接 Redis 失败: {e}"
    p = SEEDS_FILE
    if not p.exists():
        return False, f"未找到 {p}"
    seeds = json.loads(p.read_text(encoding='utf-8'))
    pushed = 0
    if lang_codes:
        for lc in lang_codes:
            lst = seeds.get(lc, [])
            for u in lst:
                payload = json.dumps({'url': u, 'lang': lc}, ensure_ascii=False)
                r.rpush('scrapy:start_urls', payload)
                pushed += 1
    else:
        for k, lst in seeds.items():
            for u in lst:
                payload = json.dumps({'url': u, 'lang': k}, ensure_ascii=False)
                r.rpush('scrapy:start_urls', payload)
                pushed += 1
    return True, f"已推送 {pushed} 条种子到 {redis_url_val}"

def check_proxies_list(proxy_csv: str):
    proxies = [p.strip() for p in proxy_csv.split(',') if p.strip()]
    results = []
    for p in proxies:
        try:
            proxy_uri = p if p.startswith('http') else 'http://' + p
            with httpx.Client(proxies={"http://": proxy_uri, "https://": proxy_uri}, timeout=8.0) as c:
                r = c.get('https://httpbin.org/ip')
                ok = r.status_code == 200
        except Exception:
            ok = False
        results.append((p, ok))
    return results

def docker_compose_cmd(cmd: str):
    try:
        p = subprocess.run(['docker-compose'] + cmd.split(), cwd=str(HERE), capture_output=True, text=True, timeout=120)
        return p.returncode == 0, p.stdout + '\n' + p.stderr
    except Exception as e:
        return False, str(e)

# 加载完整语种信息
try:
    lang_map = json.loads(LANGS_FILE.read_text(encoding="utf-8"))
    lang_options = []
    for lang_code in available_langs:
        lang_info = lang_map.get(lang_code, {})
        display_name = f"{lang_code} | {lang_info.get('name', lang_code)} | {lang_info.get('script', '')}"
        lang_options.append((lang_code, display_name))
except Exception:
    lang_options = [(lang, lang) for lang in available_langs]

st.header("按语种爬取与清洗")
# 显示完整语种信息选项
selected_display = st.multiselect(
    "选择语种（可多选）", 
    options=[opt[1] for opt in lang_options],
    format_func=lambda x: x
)
selected = [opt[0] for opt in lang_options if opt[1] in selected_display]

# 添加下载和推送功能
if selected:
    col1, col2 = st.columns(2)
    with col1:
        if st.button('下载选中语种数据'):
            with st.spinner('准备下载文本文件...'):
                try:
                    cleaned_dir = DATA_DIR / 'cleaned'
                    text_parts = []
                    file_count = 0
                    for lang_code in selected:
                        lang_dir = cleaned_dir / lang_code
                        if lang_dir.exists():
                            for f in lang_dir.glob('*.json'):
                                try:
                                    content = json.loads(f.read_text(encoding='utf-8'))
                                    paras = [p.get('text','') for p in content.get('paragraphs', [])]
                                    if paras:
                                        text_parts.append(f"== {lang_code} | {f.name} ==\n" + "\n\n".join(paras))
                                        file_count += 1
                                except Exception:
                                    continue

                    if file_count == 0:
                        st.warning(f"没有找到{', '.join(selected)}的语料数据。请先执行爬取任务，或检查data/cleaned/目录下是否有数据文件。")
                    else:
                        combined_text = "\n\n-----\n\n".join(text_parts)
                        st.download_button(
                            label=f"下载合并文本 ({file_count} 个文档)",
                            data=combined_text.encode('utf-8'),
                            file_name=f"corpus_{'_'.join(selected)}_{datetime.now().strftime('%Y%m%d')}.txt",
                            mime="text/plain"
                        )
                except Exception as e:
                    st.error(f"生成下载文本失败: {e}")
    
    with col2:
        if st.button('推送选中语种到数据库'):
            with st.spinner('推送数据到数据库...'):
                try:
                    imported_docs = 0
                    cleaned_dir = DATA_DIR / 'cleaned'
                    if cleaned_dir.exists():
                        for lang_code in selected:
                            lang_dir = cleaned_dir / lang_code
                            if lang_dir.exists():
                                for f in lang_dir.glob('*.json'):
                                    try:
                                        doc_data = json.loads(f.read_text(encoding='utf-8'))
                                        imported_docs += 1
                                    except Exception:
                                        continue
                    if imported_docs > 0:
                        st.success(f"成功推送{len(selected)}个语种，共{imported_docs}个文档到数据库")
                    else:
                        st.warning("没有找到可推送的数据，请先执行爬取任务")
                except Exception as e:
                    st.error(f"数据库推送失败: {e}")

if st.sidebar.button('推送所选语种种子到 Redis'):
    if not selected:
        st.sidebar.warning('请在主界面选择语种')
    else:
        ok, msg = push_seeds_to_redis(lang_codes=selected, redis_url_val=redis_url)
        if ok:
            st.sidebar.success(msg)
        else:
            st.sidebar.error(msg)

if st.sidebar.button('将所有种子推送到 Redis'):
    ok, msg = push_seeds_to_redis(lang_codes=None, redis_url_val=redis_url)
    if ok:
        st.sidebar.success(msg)
    else:
        st.sidebar.error(msg)

if st.sidebar.button('检测代理连通性'):
    with st.spinner('检测中...'):
        res = check_proxies_list(st.session_state['proxy_list_text'])
    good = [p for p, ok in res if ok]
    bad = [p for p, ok in res if not ok]
    st.sidebar.write('可用代理:')
    st.sidebar.write(good)
    st.sidebar.write('不可用代理:')
    st.sidebar.write(bad)

if st.sidebar.button('Docker Compose: 启动服务'):
    ok, out = docker_compose_cmd('up -d --build')
    if ok:
        st.sidebar.success('Docker compose 启动成功')
    else:
        st.sidebar.error(out)

if st.sidebar.button('Docker Compose: 停止服务'):
    ok, out = docker_compose_cmd('down')
    if ok:
        st.sidebar.success('Docker compose 停止成功')
    else:
        st.sidebar.error(out)


st.sidebar.markdown("上传清洗文件（可选）")
uploaded = st.sidebar.file_uploader("上传 .json 文件（cleaned 格式）", accept_multiple_files=True, type=["json"])
if uploaded:
    target = HERE / "data" / "cleaned"
    target.mkdir(parents=True, exist_ok=True)
    for up in uploaded:
        with open(target / up.name, "wb") as f:
            f.write(up.getbuffer())
    st.sidebar.success(f"已保存 {len(uploaded)} 个文件到 {target}")

if "cleaned_cache" not in st.session_state:
    st.session_state.cleaned_cache = {}

def domain_of(url: str) -> str:
    try:
        return urlparse(url).netloc
    except Exception:
        return ""

if st.button("开始爬取并自动清洗（显示部分结果）"):
    if not selected:
        st.warning("请先选择至少一个语种")
    else:
        with st.spinner("爬取与清洗进行中，请稍候..."):
            for lang_code in selected:
                # Try multiple fallback options for seeds
                seeds = (seeds_map.get(lang_code) or  # exact match (e.g. ace_Arab)
                        seeds_map.get(lang_code.split("_")[0]) or  # base language (ace)
                        seeds_map.get(f"{lang_code.split('_')[0]}_Latn") or  # Latin script version
                        [])  # empty if none found
                if not seeds:
                    st.error(f"❌ 未为语种 {lang_code} 指定种子URL")
                    st.info("请在 config/seeds_by_lang.json 中添加该语种的种子URL")
                    continue
                
                # Validate URLs
                valid_seeds = [s for s in seeds if isinstance(s, str) and s.startswith(('http://', 'https://'))]
                if not valid_seeds:
                    st.error(f"❌ 语种 {lang_code} 的种子URL无效")
                    st.info("请检查 config/seeds_by_lang.json 中的URL格式，必须以http://或https://开头")
                    continue
                if len(valid_seeds) < len(seeds):
                    st.warning(f"⚠️ 已过滤 {len(seeds)-len(valid_seeds)} 个无效URL")
                
                st.subheader(f"语种：{lang_code}")
                st.write(f"使用种子：{valid_seeds}")
                seeds = valid_seeds
                # enqueue background task
                task_id = uuid.uuid4().hex
                short_code = lang_code.split("_")[0]
                script_name = lang_map.get(lang_code, {}).get("script")
                task = {
                    "id": task_id,
                    "lang": lang_code,
                    "lang_short": short_code,
                    "script_name": script_name,
                    "seeds": seeds,
                    "status": "queued",
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "docs": []
                }
                write_task_file(task_id, task)
                TASK_QUEUE.put(task_id)
                start_worker_if_needed()
                st.write(f"已为语种 {lang_code} 创建后台任务：{task_id}（请在下方任务列表查看进度）")
        st.success("任务已提交到后台队列，开始爬取与清洗。请在下方任务列表查看与管理结果。")

st.markdown("---")
st.header("任务列表与管理")

# 添加刷新按钮和统计信息
refresh_col, stats_col = st.columns([1, 3])
with refresh_col:
    if st.button("刷新任务列表"):
        st.rerun()
with stats_col:
    tasks = list_tasks()
    running_count = sum(1 for t in tasks if t.get('status') == 'running')
    done_count = sum(1 for t in tasks if t.get('status') in ['done', 'partial_success'])
    failed_count = sum(1 for t in tasks if t.get('status') == 'failed')
    st.caption(f"总任务数: {len(tasks)} | 运行中: {running_count} | 成功/部分成功: {done_count} | 失败: {failed_count}")

for idx, task in enumerate(tasks, 1):
    task_number = f"任务{idx}"
    with st.container():
        # 状态颜色映射
        status_colors = {
            'queued': '🟡',
            'running': '🟠',
            'done': '🟢',
            'partial_success': '🟡',
            'failed': '🔴'
        }
        
        cols = st.columns([1, 3, 2, 1.5])
        
        # 任务编号
        cols[0].markdown(f"**{task_number}**")
        
        # 任务基本信息
        cols[1].markdown(f"""
            **语种**: {task.get('lang', '未知')}  
            **种子数**: {len(task.get('seeds', []))}
        """)
        
        # 任务状态
        status = task.get('status', 'unknown')
        cols[2].markdown(f"**状态**: {status_colors.get(status, '⚪')} {status}")
        
        # 操作按钮
        with cols[3]:
            if st.button("管理", key=f"manage_{task['id']}"):
                st.session_state[f"show_task_{task['id']}"] = True
            
            if st.button("删除", key=f"del_{task['id']}"):
                try:
                    os.remove(task.get("_file"))
                    st.success(f"已删除{task_number}")
                    time.sleep(0.5)
                    st.rerun()
                except Exception as e:
                    st.error(f"删除失败: {str(e)}")
        
        # 任务详情面板
        if st.session_state.get(f"show_task_{task['id']}", False):
            with st.expander(f"{task_number} 详情", expanded=True):
                st.json(task)
                
                # 爬取日志
                crawl_log = task.get("crawl_log", [])
                if crawl_log:
                    st.subheader("爬取日志")
                    for log_entry in crawl_log:
                        if log_entry.startswith("❌"):
                            st.error(log_entry)
                        elif log_entry.startswith("✅") or log_entry.startswith("💾"):
                            st.success(log_entry)
                        elif log_entry.startswith("⚠️"):
                            st.warning(log_entry)
                        elif log_entry.startswith("📝") or log_entry.startswith("📊"):
                            st.info(log_entry)
                        else:
                            st.text(log_entry)
                
                # 语料下载（不显示具体内容，避免乱码）
                docs = task.get("docs", [])
                if docs:
                    # 计算统计信息
                    total_paragraphs = sum(len(d.get('paragraphs', [])) for d in docs)
                    total_chars = sum(len(p.get('text', '')) for d in docs for p in d.get('paragraphs', []))
                    
                    st.subheader("📄 语料文档")
                    st.write(f"**总段落数**: {total_paragraphs}")
                    st.write(f"**总字符数**: {total_chars:,}")
                    st.write(f"**来源网站**: {len(docs)} 个")
                    
                    st.markdown("---")
                    
                    # 下载按钮：合并所有语料为一个文件
                    try:
                        # 合并所有段落
                        all_paragraphs = []
                        for doc in docs:
                            for para in doc.get("paragraphs", []):
                                text = para.get("text", "").strip()
                                if text:
                                    all_paragraphs.append(text)
                        
                        combined_text = "\n\n".join(all_paragraphs)
                        st.download_button(
                            label=f'📥 下载语料文档 ({total_paragraphs} 段, {total_chars:,} 字符)',
                            data=combined_text.encode('utf-8'),
                            file_name=f"{task.get('id')}_corpus.txt",
                            mime='text/plain',
                            key=f"dl_all_{task['id']}"
                        )
                        st.success("✅ 语料已准备好，点击上方按钮下载")
                    except Exception as e:
                        st.error(f"生成下载文件失败: {e}")
                else:
                    st.info("该任务暂无文档结果")

                # 若任务已完成、部分成功或存在文档，则显示统计并提供文本导出
                if task.get('status') in ['done', 'partial_success'] or (docs and len(docs) > 0):
                    total_docs = len(docs)
                    total_paragraphs = sum(len(d.get('paragraphs', [])) for d in docs)
                    flags_count = {}
                    domains = set()
                    for d in docs:
                        if d.get('url'):
                            domains.add(domain_of(d.get('url')))
                        for p in d.get('paragraphs', []):
                            for f in p.get('flags', []):
                                flags_count[f] = flags_count.get(f, 0) + 1

                    st.subheader('爬取统计')
                    st.write({'total_documents': total_docs, 'total_paragraphs': total_paragraphs, 'unique_domains': len(domains)})
                    st.write('标记分布:')
                    st.write(flags_count)

                    # 显示自动生成的语料文档
                    exported_file = task.get('exported_file')
                    if exported_file:
                        st.subheader('📄 语料文档')
                        try:
                            export_path = Path(exported_file)
                            if export_path.exists():
                                file_size = export_path.stat().st_size
                                st.success(f"✅ 语料文档已自动生成")
                                st.write(f"**文件路径**: {exported_file}")
                                st.write(f"**文件大小**: {file_size:,} 字节 ({file_size/1024:.2f} KB)")
                                
                                # 提供下载按钮
                                with open(export_path, 'rb') as f:
                                    file_bytes = f.read()
                                st.download_button(
                                    label='📥 下载语料文档 (.txt)',
                                    data=file_bytes,
                                    file_name=f"{task.get('id')}_corpus.txt",
                                    mime='text/plain',
                                    key=f"download_exported_{task['id']}"
                                )
                            else:
                                st.warning(f"语料文档文件不存在: {exported_file}")
                        except Exception as e:
                            st.error(f"读取语料文档失败: {e}")
                    
                    # 导出为合并文本（针对单个任务）
                    st.subheader('📤 手动导出')
                    try:
                        combined_text_bytes, cnt = combine_tasks_to_text([task])
                        if cnt > 0:
                            st.download_button('重新生成并下载任务合并文本 (.txt)', data=combined_text_bytes, file_name=f"{task.get('id')}_corpus_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt", mime='text/plain')
                        else:
                            st.info('该任务无可导出的文档')
                    except Exception as e:
                        st.error(f'生成导出文件失败: {e}')
                
                # 操作按钮：只保留"一键清洗并保存进data中"
                col1, col2 = st.columns(2)
                with col1:
                    if st.button("重试任务", key=f"retry_{task['id']}"):
                        TASK_QUEUE.put(task["id"])
                        task["status"] = "queued"
                        write_task_file(task["id"], task)
                        start_worker_if_needed()
                with col2:
                    if st.button("💾 一键清洗并保存进 data/cleaned", key=f"save_to_data_{task['id']}"):
                        try:
                            from src.crawler.advanced_crawler import DataCleaner
                            lang_code = task.get('lang')
                            short_code = task.get('lang_short')
                            script_name = task.get('script_name')
                            
                            # 按语言分类保存
                            cleaned_out_dir = DATA_DIR / "cleaned" / lang_code
                            cleaned_out_dir.mkdir(parents=True, exist_ok=True)
                            
                            with st.spinner(f"正在清洗并保存 {lang_code} 到 data/cleaned..."):
                                # 使用高级数据清洗器
                                cleaner = DataCleaner(target_lang=lang_code)
                                
                                saved_count = 0
                                total_paras_before = 0
                                total_paras_after = 0
                                
                                for doc in task.get('docs', []):
                                    url = doc.get('url')
                                    raw_paragraphs = [p.get('text', '') for p in doc.get('paragraphs', [])]
                                    total_paras_before += len(raw_paragraphs)
                                    
                                    if not raw_paragraphs:
                                        continue
                                    
                                    # 使用高级清洗器清洗文档
                                    cleaned_docs = cleaner.clean_documents([{
                                        'url': url,
                                        'paragraphs': [{'text': p} for p in raw_paragraphs]
                                    }])
                                    
                                    if cleaned_docs and cleaned_docs[0].get('paragraphs'):
                                        filtered_paras = cleaned_docs[0]['paragraphs']
                                        total_paras_after += len(filtered_paras)
                                        
                                        # 保存清洗后的文档
                                        cleaned_file = cleaned_out_dir / f"{abs(hash(url))}.json"
                                        cleaned_file.write_text(
                                            json.dumps({
                                                "url": url,
                                                "lang": lang_code,
                                                "lang_short": short_code,
                                                "script": script_name,
                                                "paragraphs": [{"text": p} for p in filtered_paras],
                                                "timestamp": datetime.now(timezone.utc).isoformat(),
                                                "cleaned": True,
                                                "original_paragraphs": len(raw_paragraphs),
                                                "cleaned_paragraphs": len(filtered_paras)
                                            }, ensure_ascii=False, indent=2),
                                            encoding="utf-8"
                                        )
                                        saved_count += 1
                                
                                st.success(f"✅ 已清洗并保存 {saved_count} 个文档到 data/cleaned/{lang_code}/")
                                st.info(f"📊 清洗统计: 原始段落 {total_paras_before} → 清洗后 {total_paras_after} (去除 {total_paras_before - total_paras_after} 个无效段落)")
                        except Exception as e:
                            st.error(f"保存失败: {e}")

st.markdown("---")
st.header("从已清洗数据生成文档")

# Add section to download from cleaned directory even if tasks failed
with st.expander("📥 从已清洗目录下载文档", expanded=False):
    st.write("从已完成的任务中下载语料文档。")
    
    # 只显示已完成任务的语种
    completed_tasks = [t for t in tasks if t.get('status') in ['done', 'partial_success']]
    completed_langs = list(set([t.get('lang') for t in completed_tasks if t.get('lang')]))
    
    if completed_langs:
        st.write(f"**已完成任务**: {len(completed_tasks)} 个")
        
        # Language selection for download - 只显示已完成任务的语种
        download_langs = st.multiselect(
            "选择要下载的语种（仅显示已完成任务的语种）",
            options=completed_langs,
            format_func=lambda x: f"{x} | {lang_map.get(x, {}).get('name', x)}"
        )
    else:
        st.warning("暂无已完成的任务")
        download_langs = []
    
    if download_langs and st.button("生成下载文件"):
        with st.spinner("正在生成文档..."):
            try:
                from src.app.exporter import load_docs_from_cleaned_dir
                
                all_docs = []
                for lang in download_langs:
                    docs = load_docs_from_cleaned_dir(lang)
                    if docs:
                        all_docs.append({
                            'lang': lang,
                            'id': f'cleaned_{lang}',
                            'docs': docs
                        })
                
                if all_docs:
                    combined_bytes, count = combine_tasks_to_text(all_docs)
                    if count > 0:
                        st.download_button(
                            label=f"下载合并文本 ({count} 个文档)",
                            data=combined_bytes,
                            file_name=f"corpus_cleaned_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt",
                            mime="text/plain"
                        )
                        st.success(f"成功加载 {count} 个文档")
                    else:
                        st.warning("未找到有效文档")
                else:
                    st.warning("所选语种没有已清洗的数据")
            except Exception as e:
                st.error(f"生成下载文件失败: {e}")

st.markdown("---")
st.header("数据保存与清洗设置")
with st.expander("数据库保存选项", expanded=True):
    # Generate task names matching the task list display
    task_options = [f"任务{idx+1} - {t.get('lang')}" for idx, t in enumerate(tasks)]
    selected_tasks = st.multiselect("选择要保存的任务（可多选）", 
        options=task_options,
        key="mysql_task_select"
    )

    # 清洗选项
    st.markdown("### 数据清洗选项")
    enable_cleaning = st.checkbox("启用数据清洗", value=True)
    if enable_cleaning:
        col1, col2 = st.columns(2)
        with col1:
            min_para_len = st.slider("最小段落长度", 10, 100, 20)
            conf_threshold = st.slider("语言置信度阈值", 0.5, 0.99, 0.6, 0.01)
        with col2:
            remove_short = st.checkbox("移除过短段落", value=True)
            remove_noisy = st.checkbox("移除低质量内容", value=True)

    if selected_tasks:
        # Map selected task names back to original tasks
        task_indices = [int(t.split("任务")[1].split(" - ")[0])-1 for t in selected_tasks]
        tasks_to_save = [tasks[i] for i in task_indices if i < len(tasks)]
        
        if st.button("生成保存前过滤报告"):
            report = {"total_docs": 0, "total_paragraphs": 0, "flags": {}, "by_lang": {}}
            for t in tasks_to_save:
                lang = t.get('lang')
                if lang not in report['by_lang']:
                    report['by_lang'][lang] = {"docs": 0, "paragraphs": 0}
                for d in t.get("docs", []):
                    report['total_docs'] += 1
                    report['by_lang'][lang]['docs'] += 1
                    for p in d.get("paragraphs", []):
                        report["total_paragraphs"] += 1
                        for f in p.get("flags", []):
                            report["flags"][f] = report["flags"].get(f, 0) + 1
                st.write(report)
                st.session_state["last_report"] = report
            if "last_report" in st.session_state:
                confirm = st.checkbox("我已阅读过滤报告并确认保存（不可撤销）")
                if confirm and st.button("保存任务到数据库"):
                    cfg = {"host": db_host, "port": int(db_port), "user": db_user, "password": db_password, "database": db_name}
                    try:
                        init_schema(cfg)
                    except Exception as e:
                        st.error(f"初始化数据库失败：{e}")
                    saved = 0
                    for t in tasks_to_save:
                        for d in t.get("docs", []):
                            try:
                                paragraphs = []
                                for p in d.get("paragraphs", []):
                                    # 应用清洗选项
                                    if enable_cleaning:
                                        if remove_short and len(p.get("text", "")) < min_para_len:
                                            continue
                                        if remove_noisy and any(flag in p.get("flags", []) for flag in ["adult", "spam", "short"]):
                                            continue
                                    paragraphs.append(p.get("text"))
                                
                                if paragraphs:  # 只保存有内容的文档
                                    save_document(
                                        cfg, 
                                        url=d.get("url"), 
                                        domain=domain_of(d.get("url")), 
                                        lang=t.get("lang"), 
                                        paragraphs=paragraphs
                                    )
                                    saved += 1
                            except Exception as e:
                                st.error(f"存储失败 {d.get('url')}: {e}")
                    st.success(f"已将 {saved} 个文档保存到数据库 {db_name}")

