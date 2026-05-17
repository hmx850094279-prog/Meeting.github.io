# 高德地图 MCP 服务接口文档

本文档说明如何在后端服务中接入高德地图 MCP 服务。

## 1. MCP 服务概述

### 1.1 什么是 MCP

MCP (Model Context Protocol) 是一种标准化协议，允许 AI 应用通过统一接口调用外部工具和服务。

### 1.2 高德 MCP 服务

**服务端点**：`https://mcp.amap.com/mcp?key={AMAP_API_KEY}`

**连接方式**：Streamable HTTP MCP

**支持的工具**：地理编码、路径规划、距离计算、POI 搜索等

---

## 2. Python MCP 客户端

### 2.1 依赖安装

```bash
pip install mcp>=1.14.0
```

### 2.2 基本连接方式

```python
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

mcp_url = f"https://mcp.amap.com/mcp?key={AMAP_API_KEY}"

async with streamable_http_client(mcp_url) as streams:
    # 注意：必须使用 *_ 避免解包错误
    read_stream, write_stream, *_ = streams
    async with ClientSession(read_stream, write_stream) as session:
        # 初始化连接
        await session.initialize()
        
        # 获取可用工具列表
        tools = await session.list_tools()
        
        # 调用工具
        result = await session.call_tool(
            "maps_geo",
            arguments={"address": "天安门", "city": "北京"}
        )
```

---

## 3. 常用工具

### 3.1 地理编码（maps_geo）

**功能**：将地址转换为经纬度坐标

**参数**：
- `address` (string, 必需): 地址描述
- `city` (string, 可选): 城市名，强烈建议提供避免歧义

**返回示例**：
```json
{
  "results": [
    {
      "location": "116.397128,39.916527",
      "formatted_address": "北京市东城区天安门",
      "level": "兴趣点"
    }
  ]
}
```

### 3.2 逆地理编码（maps_regeocode）

**功能**：将经纬度坐标转换为地址

**参数**：
- `location` (string, 必需): 经纬度，格式 "lng,lat"

### 3.3 距离计算（maps_distance）

**功能**：计算两点之间的距离

**参数**：
- `origins` (string, 必需): 起点坐标 "lng,lat"
- `destination` (string, 必需): 终点坐标 "lng,lat"
- `type` (integer, 可选): 距离类型
  - `0`: 直线距离（默认）
  - `1`: 驾车距离
  - `3`: 步行距离

**返回示例**：
```json
{
  "results": [
    {
      "distance": 1234,
      "duration": 15
    }
  ]
}
```

### 3.4 路径规划

| 工具名 | 功能 |
|--------|------|
| `maps_direction_walking` | 步行路线规划 |
| `maps_direction_driving` | 驾车路线规划 |
| `maps_direction_transit_integrated` | 公交路线规划 |

### 3.5 POI 搜索

| 工具名 | 功能 |
|--------|------|
| `maps_text_search` | 文本搜索 POI |
| `maps_around_search` | 周边 POI 搜索 |
| `maps_search_detail` | POI 详情查询 |

---

## 4. 开发规范

### 4.1 标准流程

```text
1. 读取配置（AMAP_API_KEY）
2. 建立 MCP 连接
3. initialize() - 初始化会话
4. list_tools() - 获取可用工具列表
5. 根据真实工具列表选择工具
6. call_tool() - 调用工具
7. 解析并归一化结果
8. 记录完整调用链
9. 返回业务响应
```

**重要**：不要跳过 `list_tools()` 直接假设工具存在！

### 4.2 结果解析

MCP 返回体可能与 REST API 不同，需要兼容处理：

```python
# MCP 形态
{
  "results": [
    {"location": "116.397128,39.916527"}
  ]
}

# REST 形态
{
  "status": "1",
  "geocodes": [
    {"location": "116.397128,39.916527"}
  ]
}
```

**建议**：统一归一化为内部结构：

```python
{
  "lng": 116.397128,
  "lat": 39.916527,
  "formatted_address": "...",
  "source": "mcp",  # 或 "rest"
  "raw": {...}
}
```

### 4.3 城市参数

- 短地址名必须提供 `city` 参数避免歧义
- 多个候选结果时，优先选择匹配目标城市的结果
- 记录是否使用了首条候选（可能不准确）

---

## 5. 调用链日志

### 5.1 日志结构

每次 MCP 调用必须记录完整日志到 Storage 目录：

```json
{
  "request_id": "uuid",
  "mcp_url_host": "https://mcp.amap.com/mcp",
  "started_at": "2026-05-17T14:30:00Z",
  "steps": [
    {
      "step": "initialize",
      "success": true,
      "timestamp": "2026-05-17T14:30:00Z"
    },
    {
      "step": "list_tools",
      "success": true,
      "tools": ["maps_geo", "maps_distance"],
      "timestamp": "2026-05-17T14:30:01Z"
    },
    {
      "step": "call_tool",
      "tool": "maps_geo",
      "arguments": {
        "address": "天安门",
        "city": "北京"
      },
      "success": true,
      "result_preview": {
        "location": "116.397128,39.916527"
      },
      "timestamp": "2026-05-17T14:30:02Z"
    }
  ],
  "normalized_result": {
    "lng": 116.397128,
    "lat": 39.916527
  },
  "finished_at": "2026-05-17T14:30:02Z",
  "total_duration_ms": 2000
}
```

### 5.2 日志要求

- ✅ 记录从 `list_tools()` 开始的完整链路
- ✅ 每个 `call_tool()` 都要记录工具名、参数、结果预览
- ✅ 结果预览不要包含完整原始数据（避免文件过大）
- ✅ 不要记录完整 API Key（只记录 URL host）
- ✅ 记录成功/失败状态和耗时
- ✅ 如果失败，记录错误类型和错误信息

---

## 6. 错误处理

### 6.1 常见错误

| 错误类型 | 原因 | 处理方式 |
|---------|------|----------|
| 连接失败 | 网络问题或 URL 错误 | 检查网络和 MCP URL |
| 工具不存在 | 工具名错误或未列出 | 检查 `list_tools()` 结果 |
| 参数错误 | 缺少必需参数 | 检查参数完整性 |
| 无结果 | 地址无法识别 | 提示用户输入更详细地址 |
| API Key 无效 | Key 过期或错误 | 更新 `.env` 中的 Key |

### 6.2 重试策略

- MCP 调用失败时最多重试 2 次
- 每次重试间隔 1 秒
- 记录重试次数到日志

---

## 7. 配置管理

### 7.1 环境变量

在 `.env` 文件中配置：

```env
# 高德地图 API Key（必需）
AMAP_API_KEY=your_key_here

# MCP 服务 URL（可选，默认自动拼接）
AMAP_MCP_URL=https://mcp.amap.com/mcp?key=your_key

# 默认城市（可选）
AMAP_DEFAULT_CITY=北京

# 距离计算类型（可选，默认 0）
AMAP_DISTANCE_TYPE=0
```

### 7.2 安全注意事项

- ❌ 不要将 API Key 提交到版本控制
- ❌ 不要在日志中打印完整 API Key
- ✅ 使用 `.gitignore` 忽略 `.env` 文件
- ✅ 日志中只记录 URL host 部分

---

## 8. 测试建议

### 8.1 冒烟测试

```python
# 测试连接和工具列表
async with streamable_http_client(mcp_url) as streams:
    read_stream, write_stream, *_ = streams
    async with ClientSession(read_stream, write_stream) as session:
        await session.initialize()
        tools = await session.list_tools()
        print(f"可用工具: {[t.name for t in tools]}")
```

### 8.2 功能测试

- ✅ 测试地理编码（明确地址）
- ✅ 测试地理编码（模糊地址）
- ✅ 测试城市参数影响
- ✅ 测试距离计算
- ✅ 测试错误地址处理

---

## 参考资料

- [高德开放平台](https://lbs.amap.com/)
- [MCP 协议规范](https://modelcontextprotocol.io/)
- [高德 MCP 服务 Skill](../.cursor/skills/amap-mcp-service/SKILL.md)
