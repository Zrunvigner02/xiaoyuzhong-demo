# 反爬虫对抗策略完整指南

## 概述

本系统实现了企业级的反爬虫对抗机制，确保能够稳定、持续地爬取高质量文本语料。

## 一、代理池管理 (`src/crawler/proxy_manager.py`)

### 1. AdvancedProxyManager（高级代理管理器）

#### 核心功能
- **质量监控**: 实时跟踪每个代理的响应速度、成功率
- **健康检查**: 多端点验证代理可用性
- **智能选择**: 4种代理选择策略
- **自动刷新**: 定期检查并更新代理状态

#### 代理选择策略
```python
# 1. random - 随机选择健康代理
strategy='random'

# 2. fastest - 选择响应最快的代理
strategy='fastest'

# 3. most_reliable - 选择成功率最高的代理
strategy='most_reliable'

# 4. round_robin - 轮询策略（定期切换）
strategy='round_robin'
```

#### 代理健康标准
- 成功率 ≥ 70%
- 失败次数 < 5次
- 自动标记不健康代理

#### 健康检查机制
- 多端点测试: httpbin.org, ipify.org, ipinfo.io
- 响应时间测量
- 自动重试失败检查
- 后台自动刷新（可配置间隔）

### 2. BrowserSimulator（浏览器模拟器）

#### 真实浏览器指纹
```python
# 支持5种主流浏览器
- Chrome 120 (Windows/Mac/Linux)
- Firefox 121 (Windows)
- Safari 17.2 (Mac)
```

#### 头部信息模拟
- **User-Agent**: 随机选择真实浏览器UA
- **Accept**: 完整的Accept头部（包括图片、字体等）
- **Accept-Language**: 语言偏好设置
- **Accept-Encoding**: 支持gzip, deflate, br
- **Sec-Fetch-***: Chrome的安全头部
- **Referer**: 自动生成来源页面

#### 人类行为模拟
```python
# 1. 随机延迟
await browser_sim.human_like_delay(0.5, 3.0)
# - 指数分布延迟（更自然）
# - 10%概率添加2-5秒长暂停（模拟阅读）

# 2. 随机滚动
if browser_sim.should_scroll():
    # 30%概率滚动页面（处理动态内容）
```

### 3. RetryStrategy（重试策略）

#### 指数退避算法
```python
delay = base_delay * (exponential_base ** attempt)
delay *= (0.5 + random.random())  # 添加抖动
```

#### 特殊状态码处理
- **429 Rate Limited**: 最小延迟30秒
- **403 Forbidden**: 最小延迟60秒
- **404 Not Found**: 不重试

#### 配置参数
- max_retries: 5次
- base_delay: 2秒
- max_delay: 120秒
- exponential_base: 2.0

### 4. ConnectionPool（连接池管理）

#### 按域名管理连接
- 每个域名独立连接池
- 最大连接数: 10
- DNS缓存: 300秒
- 连接超时: 30秒

#### 自动清理
- enable_cleanup_closed=True
- keepalive_timeout=30秒

## 二、AntiDetectionCrawler（反检测爬虫）

### 集成所有组件
```python
class AntiDetectionCrawler:
    def __init__(self, config):
        self.proxy_manager = AdvancedProxyManager(config)
        self.browser_sim = BrowserSimulator()
        self.retry_strategy = RetryStrategy(...)
```

### 工作流程
```
1. 获取高质量代理（most_reliable策略）
2. 生成真实浏览器头部
3. 添加人类延迟
4. 发送请求
5. 处理响应：
   - 200: 标记代理成功
   - 403: 标记代理失败，自动切换代理
   - 429: 标记代理失败，长时间等待
6. 失败自动重试（指数退避）
```

### 代理自动轮换
- 403错误触发立即轮换
- 429错误触发延迟后轮换
- 代理失败5次自动标记为不健康
- 自动选择新的高质量代理

## 三、配置建议

### 1. 高质量代理池配置

#### 代理来源
```json
{
  "proxies": [
    "http://proxy1.example.com:8080",
    "http://proxy2.example.com:8080",
    "socks5://proxy3.example.com:1080",
    // ... 至少10-20个代理
  ]
}
```

#### 推荐代理服务商
- **付费代理**（推荐）:
  - Luminati (Bright Data)
  - Oxylabs
  - Smartproxy
  - ProxyMesh
  
- **免费代理**（测试用）:
  - Free Proxy Lists
  - ProxyScrape
  - 注意: 免费代理质量差，仅适合测试

### 2. 爬取策略配置

#### 保守策略（适合新手）
```json
{
  "concurrency": 1,
  "per_domain_delay": 5.0,
  "proxy_rotation_interval": 300,
  "health_check_interval": 600
}
```

#### 激进策略（经验丰富）
```json
{
  "concurrency": 5,
  "per_domain_delay": 1.0,
  "proxy_rotation_interval": 180,
  "health_check_interval": 300
}
```

### 3. 针对特定网站的优化

#### Wikipedia
```python
# Wikipedia有严格的API限制
# 建议:
- 使用官方API（推荐）
- 降低并发数（≤3）
- 增加延迟（≥2秒）
- 使用固定代理
```

#### 新闻网站
```python
# 新闻网站通常有反爬
# 建议:
- 使用高质量代理
- 模拟真实浏览器
- 随机延迟
- 深度爬取相关文章
```

#### 政府网站
```python
# 政府网站通常较宽松
# 建议:
- 可以使用较低配置
- 但仍需基本反检测
```

## 四、高级技巧

### 1. 代理链轮换
```python
# 每次请求使用不同代理
# 实现: round_robin策略
# 间隔: 5分钟自动切换
```

### 2. 请求指纹随机化
```python
# 每次请求都不同:
- User-Agent
- Accept头部
- Accept-Language
- Sec-Fetch-*
- 请求时间
- 请求顺序
```

### 3. 智能延迟
```python
# 基于网站响应调整:
- 快速响应: 减少延迟
- 慢速响应: 增加延迟
- 错误响应: 大幅增加延迟
```

### 4. 会话持久化
```python
# 保持同一会话:
- 减少握手次数
- 维持Cookie
- 提高成功率
```

## 五、监控与调试

### 1. 代理统计
```python
stats = proxy_manager.get_statistics()
# {
#   'total_proxies': 20,
#   'healthy_proxies': 15,
#   'unhealthy_proxies': 5,
#   'average_speed': 1.2,
#   'average_success_rate': 0.85,
#   'last_health_check': '2026-06-22T05:30:00'
# }
```

### 2. 日志记录
```python
# 关键事件:
- 代理健康检查结果
- 代理切换事件
- 403/429错误
- 重试信息
- 成功/失败统计
```

### 3. 性能指标
- 响应时间
- 成功率
- 去重率
- 语言检测准确率
- 数据质量分数

## 六、最佳实践

### 1. 代理池维护
- ✅ 至少准备20个高质量代理
- ✅ 定期检查代理健康状态
- ✅ 及时移除不健康代理
- ✅ 使用付费代理服务（稳定可靠）
- ❌ 不要过度依赖单一代理
- ❌ 不要使用公开免费代理（生产环境）

### 2. 爬取策略
- ✅ 从保守配置开始，逐步调整
- ✅ 监控目标网站的反应
- ✅ 准备多个备用方案
- ✅ 实现优雅降级
- ❌ 不要过于激进（容易被封）
- ❌ 不要忽视错误信号

### 3. 错误处理
- ✅ 实现指数退避
- ✅ 添加抖动避免同步
- ✅ 记录详细日志
- ✅ 自动恢复机制
- ❌ 不要忽略403/429错误
- ❌ 不要无限重试

### 4. 数据质量
- ✅ 95%语言过滤
- ✅ 段落级去重
- ✅ 多层内容过滤
- ✅ 质量指标监控
- ❌ 不要牺牲质量追求数量

## 七、故障排查

### 问题1: 大量403错误
**原因**: 代理被目标网站识别
**解决**:
1. 更换代理
2. 增加延迟
3. 检查头部信息
4. 使用更高质量的代理

### 问题2: 429 Rate Limited
**原因**: 请求频率过高
**解决**:
1. 降低并发数
2. 增加延迟
3. 使用更多代理
4. 考虑使用官方API

### 问题3: 代理响应慢
**原因**: 代理质量差或网络问题
**解决**:
1. 使用fastest策略
2. 更换代理服务商
3. 检查网络连接
4. 增加超时时间

### 问题4: 内容提取失败
**原因**: 可能是动态加载或反爬页面
**解决**:
1. 检查是否需要JavaScript渲染
2. 尝试深度爬取
3. 使用不同的User-Agent
4. 检查是否需要登录

## 八、性能优化

### 1. 并发控制
```python
# 根据代理数量调整并发
concurrency = min(5, len(healthy_proxies))
```

### 2. 连接复用
```python
# 使用连接池
connector = aiohttp.TCPConnector(
    limit=20,
    ttl_dns_cache=300
)
```

### 3. 缓存策略
```python
# 缓存已访问页面
# 避免重复爬取
# 减少请求次数
```

### 4. 增量爬取
```python
# 只爬取新内容
# 检查内容哈希
# 避免重复处理
```

## 九、扩展功能

### 1. 代理评分系统
- 响应速度评分
- 成功率评分
- 地理位置评分
- 综合评分排序

### 2. 自适应策略
- 根据网站反应自动调整
- 学习最佳爬取时间
- 动态调整并发数

### 3. 分布式爬取
- 多机器协同
- 共享代理池
- 任务队列分配

### 4. 智能种子发现
- 自动发现新URL
- 评估URL质量
- 优先级排序

## 十、总结

本系统实现了完整的企业级反爬虫对抗机制：

✅ **高质量代理池管理**
- 自动健康检查
- 4种选择策略
- 自动轮换

✅ **真实浏览器模拟**
- 5种浏览器指纹
- 完整头部信息
- 人类行为模拟

✅ **智能重试机制**
- 指数退避
- 特殊状态码处理
- 自动代理切换

✅ **连接池优化**
- 按域名管理
- 连接复用
- 自动清理

✅ **监控与调试**
- 详细统计
- 日志记录
- 性能指标

通过以上机制，系统能够：
- 稳定爬取88种小语种内容
- 应对各种反爬策略
- 保持高质量数据
- 实现大规模爬取