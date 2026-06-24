# 代码修复与功能完善总结
## 修复的问题
### 1. Regex 转义错误 (严重)
**问题**: `src/cleaner/cleaner.py` 第113行使用了无效的正则表达式 `\p{L}`
```python
# 错误代码
letters = len(re.findall(r"[\p{L}]", p)) 

# 修复后
letters = len(re.findall(r"[^\W\d_]", p, flags=re.UNICODE))
```
**影响**: 导致所有包含字母检测的文本清洗任务失败，报错 "糟糕的逃脱 \p"

### 2. 低资源语言检测过于严格
**问题**: 低资源语言（如 ace_Arab, aka_Latn 等）被错误地进行严格语言检测
**修复**:
- 扩展了 `LOW_RESOURCE_LANGS` 列表，包含所有 Arab/Tibt/Latn 脚本的语言
- 在 `extractor.py` 和 `cleaner.py` 中统一处理低资源语言，跳过语言检测
- 降低了低资源语言的段落长度阈值（从30降到15）
- 降低了低资源语言的总长度阈值（从100降到50）

### 3. 语言代码传递错误
**问题**: `streamlit_app.py` 中传递给 `extract_text()` 的是 `short_code` 而不是完整的 `lang_code`
```python
# 错误: 传递简写代码
extracted = extract_text(html, target_lang=short_code, url=url)

# 修复: 传递完整语言代码
extracted = extract_text(html, target_lang=lang_code, url=url)
```
**影响**: 导致语言检测失败，因为完整代码（如 ace_Arab）包含脚本信息

## 新增功能

### 1. 增强的文档导出功能 (`src/app/exporter.py`)

#### `combine_tasks_to_text()` 增强
- 支持从内存中的 docs 加载
- 支持从 `data/cleaned/` 目录加载（即使任务失败）
- 添加文件头信息（导出时间、文档数量、语言列表）
- 更好的分隔符格式

#### 新增 `export_task_to_markdown()` 函数
- 将单个任务导出为格式化的 Markdown 文件
- 包含任务元数据（语言、状态、时间）
- 包含完整的爬取日志
- 包含所有文档和段落内容
- 标记段落问题（flags）

#### 新增 `load_docs_from_cleaned_dir()` 函数
- 从已清洗目录加载文档
- 即使任务失败也能下载已保存的语料
- 自动处理 JSON 格式转换

### 2. 从已清洗目录下载功能 (`streamlit_app.py`)

新增独立区域 "从已清洗数据生成文档"：
- 即使任务失败或没有内存中的文档，也能下载
- 支持多语种选择
- 实时显示加载的文档数量
- 生成带时间戳的文件名

## 改进的清洗逻辑

### 低资源语言处理
```python
# 自动识别低资源语言
is_low_resource = (target_lang in LOW_RESOURCE_LANGS or 
                  target_lang.endswith(('Arab', 'Tibt', 'Latn')))

# 低资源语言使用更宽松的参数
if relax_lang_detection:
    cleaned = clean_text(
        text,
        target_lang=short_code,
        script_expect_regex=script_regex,
        conf_threshold=0.3,      # 降低置信度阈值
        min_para_len=10          # 降低段落长度要求
    )
```

### 脚本验证
- 添加了更多语言的脚本范围定义
- 低资源语言只检查脚本匹配，跳过语言检测
- 脚本匹配阈值降低到 1%（更宽松）

## 支持的脚本类型

已定义的脚本范围：
- Arabic (阿拉伯语)
- Cyrillic (西里尔字母)
- Devanagari (天城文)
- Tibetan (藏文)
- Ethiopic (埃塞俄比亚文)
- Tifinagh (提非纳文)
- Bengali (孟加拉文)
- Myanmar (缅甸文)
- Ol_Chiki (桑塔利文)
- Latin (拉丁文)

## 低资源语言列表

扩展后的低资源语言（共27种）：
```
ace_Arab, ace_Latn, amh_Ethi, bod_Tibt, crh_Latn,
epo_Latn, haw_Latn, mri_Latn, tuk_Latn, yor_Latn,
aka_Latn, ara_Arab, fas_Arab, urd_Arab, uig_Arab,
zul_Latn, som_Latn, hau_Latn, ibo_Latn, kin_Latn,
lug_Latn, nya_Latn, sna_Latn, swa_Latn, tsn_Latn,
ven_Latn, wol_Latn, xho_Latn
```

## 文件修改清单

1. **src/cleaner/cleaner.py**
   - 修复 regex 转义错误
   - 扩展低资源语言列表
   - 改进低资源语言处理逻辑

2. **src/crawler/extractor.py**
   - 扩展低资源语言列表
   - 改进语言检测逻辑
   - 添加更多语言脚本规则

3. **src/app/streamlit_app.py**
   - 修复语言代码传递错误
   - 新增从已清洗目录下载功能
   - 改进任务状态处理

4. **src/app/exporter.py**
   - 增强 `combine_tasks_to_text()` 函数
   - 新增 `export_task_to_markdown()` 函数
   - 新增 `load_docs_from_cleaned_dir()` 函数

## 使用建议

### 对于失败的任务（如任务1、任务2）
1. 重新运行爬取任务
2. 即使任务失败，检查 `data/cleaned/{lang_code}/` 目录
3. 使用 "从已清洗目录下载文档" 功能导出已有数据

### 对于低资源语言
- 系统会自动识别并应用宽松的处理策略
- 不需要手动配置，代码会自动处理

### 文档导出
- 单个任务：在任务详情面板点击 "导出任务为合并文本"
- 多个任务：在顶部选择语种后点击 "下载选中语种数据"
- 从已清洗目录：使用新增的 "从已清洗数据生成文档" 区域

## 测试建议

1. 重新运行任务1（aka_Latn）和任务2（ace_Arab）
2. 验证不再出现 regex 转义错误
3. 验证低资源语言能够成功提取文本
4. 验证文档能够成功生成和下载
5. 测试从已清洗目录下载功能

## 注意事项

- 低资源语言跳过了严格的语言检测，可能包含少量其他语言内容
- 清洗后的数据保存在 `data/cleaned/{lang_code}/` 目录
- 任务文件保存在 `data/tasks/` 目录
- 所有导出都是 UTF-8 编码的纯文本文件