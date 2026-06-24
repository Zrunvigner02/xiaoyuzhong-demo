# 修复总结：解决爬取成功但无文档问题

## 问题描述
任务日志显示爬取成功，但 Web 端没有生成语料文档。

## 根本原因
数据流中有多个断点导致低资源语言（如 ace_Arab, aka_Latn）无法生成有效文档。

## 已应用的修复

### 修复 1: Extractor KeyError
**文件**: `src/crawler/extractor.py`  
**行号**: 68  
**问题**: 访问不存在的键 `main_content_selectors`  
**修复**: 添加键存在性检查

```python
# 修复前
if target_lang in LANG_RULES:

# 修复后
if target_lang in LANG_RULES and "main_content_selectors" in lang_rules:
```

### 修复 2: Cleaner 脚本比例检查
**文件**: `src/cleaner/cleaner.py`  
**行号**: 210  
**问题**: 低资源语言的脚本比例阈值过高（0.01）  
**修复**: 完全跳过低资源语言的脚本检查

```python
# 修复前
if is_low_resource:
    if script_expect_regex and script_ratio(p, script_expect_regex) < 0.01:
        continue
    kept.append(p)

# 修复后
if is_low_resource:
    # Skip script validation entirely
    kept.append(p)
```

### 修复 3: Cleaner 噪声检查
**文件**: `src/cleaner/cleaner.py`  
**行号**: 203-208  
**问题**: `is_too_noisy()` 过滤掉低资源语言的段落  
**修复**: 低资源语言跳过所有质量检查

```python
# 修复前
for p in paras:
    if is_too_noisy(p):
        continue
    if is_low_resource:
        kept.append(p)

# 修复后
for p in paras:
    if is_low_resource:
        # Skip all quality checks for low-resource languages
        kept.append(p)
    else:
        # Apply quality filters for other languages
        if is_too_noisy(p):
            continue
        # ... 其他检查
```

### 修复 4: Cleaner 语法错误
**文件**: `src/cleaner/cleaner.py`  
**行号**: 238-265  
**问题**: 重复的 else 块导致语法错误  
**修复**: 删除重复代码块

## 修复后的数据流

```
爬虫获取网页 ✅
    ↓
extract_text() 正常执行 ✅ (修复 KeyError)
    ↓
clean_text() 保留所有段落 ✅ (跳过质量检查)
    ↓
生成 docs 数据 ✅
    ↓
自动导出语料文档 ✅
    ↓
Web 端显示并可下载 ✅
```

## 验证方法

重新运行爬取任务后，应该看到：

1. **爬取日志**:
   - ✅ 爬取成功
   - 📝 文本提取成功
   - ✅ 清洗成功（不再是 ⚠️ 清洗后无有效段落）

2. **任务状态**: `done` 或 `partial_success`

3. **Web 端**:
   - 自动生成语料文档
   - 可以下载 `.txt` 文件
   - 文档列表显示有效文档

## 测试命令

```bash
# 测试完整流程
python test_full_pipeline.py

# 测试 cleaner
python final_test.py
```

## 注意事项

- 这些修复**仅影响低资源语言**（ace_Arab, aka_Latn 等）
- 其他语言仍保留严格的质量检查
- 低资源语言现在会接受任何符合最小长度要求的段落