import json
from typing import List, Tuple
from pathlib import Path
from datetime import datetime


def doc_text_bytes(task_id: str, doc_idx: int, doc: dict) -> Tuple[bytes, str]:
    """Return (txt_bytes, txt_fname) for a single document."""
    txt_body = "\n\n".join([p.get('text', '') for p in doc.get('paragraphs', [])])
    txt_bytes = txt_body.encode('utf-8')
    txt_fname = f"{task_id}_doc{doc_idx}.txt"
    return txt_bytes, txt_fname


def combine_tasks_to_text(tasks: List[dict]) -> Tuple[bytes, int]:
    """Combine multiple tasks into a single text file. Returns (bytes, count)."""
    text_parts = []
    count = 0
    for t in tasks:
        lang = t.get('lang', 'unknown')
        task_name = t.get('id', 'unknown')
        docs = t.get('docs', [])
        
        if not docs:
            # Try to load from cleaned directory if no docs in memory
            cleaned_dir = Path("data/cleaned") / lang
            if cleaned_dir.exists():
                for f in cleaned_dir.glob("*.json"):
                    try:
                        content = json.loads(f.read_text(encoding='utf-8'))
                        paras = [p.get('text', '') for p in content.get('paragraphs', [])]
                        if paras:
                            text_parts.append(f"== {task_name} | {lang} | {f.stem} ==\n" + "\n\n".join(paras))
                            count += 1
                    except Exception:
                        continue
        else:
            # Use docs from memory
            for doc_idx, doc in enumerate(docs, 1):
                paras = [p.get('text', '') for p in doc.get('paragraphs', [])]
                if paras:
                    url = doc.get('url', 'unknown_url')
                    text_parts.append(f"== {task_name} | {lang} | 文档{doc_idx} | {url} ==\n" + "\n\n".join(paras))
                    count += 1
    
    if not text_parts:
        # Return empty file with header
        combined_text = f"# Corpus Export - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n# No documents available\n"
    else:
        header = f"# Corpus Export - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n# Total documents: {count}\n# Languages: {', '.join(set(t.get('lang', 'unknown') for t in tasks))}\n\n"
        combined_text = header + ("\n\n=====\n\n".join(text_parts))
    
    return combined_text.encode('utf-8'), count


def export_task_to_markdown(task: dict, output_path: Path) -> bool:
    """Export a single task to a markdown file with better formatting."""
    try:
        lang = task.get('lang', 'unknown')
        task_id = task.get('id', 'unknown')
        status = task.get('status', 'unknown')
        docs = task.get('docs', [])
        
        lines = [
            f"# Task Export: {task_id}",
            f"",
            f"**Language:** {lang}",
            f"**Status:** {status}",
            f"**Created:** {task.get('created_at', 'N/A')}",
            f"**Finished:** {task.get('finished_at', 'N/A')}",
            f"**Documents:** {len(docs)}",
            f"",
            f"---",
            f"",
        ]
        
        # Add crawl log if available
        crawl_log = task.get('crawl_log', [])
        if crawl_log:
            lines.extend([
                f"## Crawl Log",
                f"",
            ])
            for log in crawl_log:
                lines.append(f"- {log}")
            lines.append(f"")
            lines.append(f"---")
            lines.append(f"")
        
        # Add documents
        if docs:
            lines.append(f"## Documents")
            lines.append(f"")
            
            for doc_idx, doc in enumerate(docs, 1):
                url = doc.get('url', 'No URL')
                paras = doc.get('paragraphs', [])
                
                lines.append(f"### Document {doc_idx}")
                lines.append(f"")
                lines.append(f"**URL:** {url}")
                lines.append(f"**Paragraphs:** {len(paras)}")
                lines.append(f"")
                lines.append(f"---")
                lines.append(f"")
                
                for para_idx, para_obj in enumerate(paras, 1):
                    text = para_obj.get('text', '')
                    flags = para_obj.get('flags', [])
                    
                    lines.append(f"#### Paragraph {para_idx}")
                    if flags:
                        lines.append(f"*Flags: {', '.join(flags)}*")
                        lines.append(f"")
                    lines.append(text)
                    lines.append(f"")
        else:
            lines.append(f"*No documents available for this task.*")
            lines.append(f"")
        
        output_path.write_text("\n".join(lines), encoding="utf-8")
        return True
    except Exception as e:
        print(f"Error exporting to markdown: {e}")
        return False


def load_docs_from_cleaned_dir(lang_code: str) -> List[dict]:
    """Load all documents from the cleaned directory for a language."""
    docs = []
    cleaned_dir = Path("data/cleaned") / lang_code
    if not cleaned_dir.exists():
        return docs
    
    for f in cleaned_dir.glob("*.json"):
        try:
            content = json.loads(f.read_text(encoding='utf-8'))
            paras = content.get('paragraphs', [])
            if paras:
                url = content.get('url', f.stem)
                para_objs = [{"text": p.get('text', ''), "flags": []} for p in paras]
                docs.append({
                    "url": url,
                    "paragraphs": para_objs
                })
        except Exception:
            continue
    
    return docs
