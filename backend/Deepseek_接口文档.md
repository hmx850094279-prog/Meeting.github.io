# Deepseek API 接口文档

本文档整理相遇地点推荐项目中需要使用的 Deepseek API 接口。

## 1. Chat Completion API（对话补全）

### 1.1 接口信息

**功能**：调用 Deepseek 大模型进行文本理解、槽位提取、内容生成等任务

**API 端点**：`https://api.deepseek.com/chat/completions`

**请求方法**：`POST`

**认证方式**：`Authorization: Bearer {DEEPSEEK_API_KEY}`

### 1.2 可用模型（2026）

| 模型名 | 说明 | 状态 |
|--------|------|------|
| `deepseek-v4-flash` | 快速模型，适合简单任务 | ✅ 推荐 |
| `deepseek-v4-pro` | 专业模型，更强理解能力 | ✅ 推荐 |
| `deepseek-chat` | 旧版模型 | ⚠️ 2026/07/24 弃用 |
| `deepseek-reasoner` | 旧版推理模型 | ⚠️ 2026/07/24 弃用 |

**建议**：使用 `deepseek-v4-flash` 进行槽位提取（速度快、成本低）

### 1.3 JSON 模式（结构化输出）

Deepseek 支持 JSON 模式，用于提取结构化数据。

**启用方式**：
1. 设置 `response_format: {"type": "json_object"}`
2. 在 prompt 中明确要求返回 JSON 格式并提供示例

**用途**：
- 槽位提取（提取地址、时间、人物等信息）
- 结构化数据解析
- 表单填充

### 1.4 请求示例（槽位提取）

```bash
curl https://api.deepseek.com/chat/completions \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer YOUR_API_KEY" \
  -d '{
    "model": "deepseek-v4-flash",
    "messages": [
      {
        "role": "system",
        "content": "你是一个地址提取助手。从用户的描述中提取两个人的位置信息，以 JSON 格式返回。"
      },
      {
        "role": "user",
        "content": "我在北京天安门，朋友在北京西单。请提取两个地址。"
      }
    ],
    "response_format": {"type": "json_object"},
    "temperature": 0.1,
    "max_tokens": 500
  }'
```

### 1.5 请求参数

| 参数 | 类型 | 必选 | 说明 |
|------|------|------|------|
| model | string | 是 | 模型名称 |
| messages | array | 是 | 对话消息列表 |
| messages[].role | string | 是 | `system`、`user` 或 `assistant` |
| messages[].content | string | 是 | 消息内容 |
| response_format | object | 否 | 响应格式，JSON 模式设为 `{"type": "json_object"}` |
| temperature | float | 否 | 温度参数，0-2，默认 1。越低越确定性 |
| max_tokens | integer | 否 | 最大生成 token 数 |
| stream | boolean | 否 | 是否流式输出，默认 false |
| thinking | object | 否 | 思考模式配置（v4-pro 支持） |
| reasoning_effort | string | 否 | 推理强度：`low`、`medium`、`high` |

### 1.6 响应示例

#### 标准响应（非 JSON 模式）
```json
{
  "id": "chatcmpl-xxxxx",
  "object": "chat.completion",
  "created": 1704096000,
  "model": "deepseek-v4-flash",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "两个地址分别是：1. 北京天安门 2. 北京西单"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 50,
    "completion_tokens": 20,
    "total_tokens": 70
  }
}
```

#### JSON 模式响应
```json
{
  "id": "chatcmpl-xxxxx",
  "object": "chat.completion",
  "created": 1704096000,
  "model": "deepseek-v4-flash",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "{\"location1\": {\"address\": \"北京天安门\", \"city\": \"北京\"}, \"location2\": {\"address\": \"北京西单\", \"city\": \"北京\"}}"
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 60,
    "completion_tokens": 40,
    "total_tokens": 100
  }
}
```

### 1.7 响应字段

| 字段 | 类型 | 说明 |
|------|------|------|
| choices[0].message.content | string | 模型生成的内容（JSON 模式下为 JSON 字符串） |
| choices[0].finish_reason | string | 结束原因：`stop`（正常）、`length`（超长截断） |
| usage.prompt_tokens | integer | 输入 token 数 |
| usage.completion_tokens | integer | 输出 token 数 |
| usage.total_tokens | integer | 总 token 数 |

---

## 2. 槽位提取最佳实践

### 2.1 System Prompt 设计

```text
你是一个地址提取助手。从用户的描述中提取两个人的位置信息。

要求：
1. 识别用户位置和朋友位置
2. 提取详细地址和所在城市
3. 以 JSON 格式返回

返回格式示例：
{
  "user_location": {
    "address": "具体地址",
    "city": "城市名"
  },
  "friend_location": {
    "address": "具体地址",
    "city": "城市名"
  }
}
```

### 2.2 参数建议

- **model**: `deepseek-v4-flash`（槽位提取任务足够使用）
- **temperature**: `0.1`（低温度保证稳定性）
- **max_tokens**: `500`（避免 JSON 被截断）
- **response_format**: `{"type": "json_object"}`（强制 JSON 输出）

### 2.3 错误处理

- 检查 `finish_reason` 是否为 `stop`（避免截断）
- 验证返回内容是合法 JSON
- 验证必需字段是否存在
- 处理城市缺失情况（可能只说了地点名）

---

## 3. 与 OpenAI 兼容性

Deepseek API 完全兼容 OpenAI API 格式，可以：
- 使用 OpenAI Python SDK（修改 `base_url` 和 `api_key`）
- 使用现有的 OpenAI 兼容工具和库
- 无缝迁移 OpenAI 代码

**Python 示例**：
```python
from openai import OpenAI

client = OpenAI(
    api_key="YOUR_DEEPSEEK_KEY",
    base_url="https://api.deepseek.com"
)

response = client.chat.completions.create(
    model="deepseek-v4-flash",
    messages=[...],
    response_format={"type": "json_object"}
)
```

---

## 4. 注意事项

### 4.1 API Key 管理
- API Key 存储在 `.env` 文件的 `DEEPSEEK_API_KEY` 中
- 不要将 API Key 提交到版本控制系统
- 定期轮换 API Key

### 4.2 成本优化
- 槽位提取等简单任务使用 `deepseek-v4-flash`
- 复杂推理任务才使用 `deepseek-v4-pro`
- 合理设置 `max_tokens` 避免浪费

### 4.3 速率限制
- 注意 API 调用频率限制
- 实现重试机制处理 429 错误
- 生产环境考虑请求队列

### 4.4 JSON 模式注意事项
- 必须在 prompt 中包含 "JSON" 字样
- 提供明确的 JSON 格式示例
- 设置足够的 `max_tokens` 避免截断
- 总是验证返回内容是合法 JSON

---

## 5. 错误码

| 状态码 | 说明 | 处理方式 |
|--------|------|----------|
| 200 | 成功 | 正常处理 |
| 400 | 请求参数错误 | 检查请求格式 |
| 401 | API Key 无效 | 检查 API Key |
| 429 | 请求频率超限 | 实现重试机制 |
| 500 | 服务器错误 | 稍后重试 |

---

## 参考资料

- [Deepseek API 官方文档](https://platform.deepseek.com/api-docs/)
- [获取 API Key](https://platform.deepseek.com/api_keys)
- [JSON 模式指南](https://platform.deepseek.com/api-docs/zh-cn/guides/json_mode/)
