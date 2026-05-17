# Meeting Backend

相遇地点推荐应用的后端服务，基于 FastAPI 构建。

## 安装依赖

```bash
cd backend
pip install -r requirements.txt
```

## 配置环境变量

编辑 `.env` 文件，填入必要的 API Key：

```env
PORT=8013
DASHSCOPE_API_KEY=your_dashscope_key
DEEPSEEK_API_KEY=your_deepseek_key
AMAP_API_KEY=your_amap_key
```

## 启动服务

```bash
python main.py
```

或使用 uvicorn：

```bash
uvicorn main:app --host 0.0.0.0 --port 8013 --reload
```

服务将运行在 `http://localhost:8013`

## API 接口

### POST /api/process

接收音频文件并处理，返回语音结果。

**请求：**
- Content-Type: `multipart/form-data`
- Body: `audio` (文件)

**响应：**
- Content-Type: `audio/*`
- Body: 合成的音频文件

## 处理流程

1. ✅ 接收并保存音频文件到 Storage 目录
2. ✅ 调用百炼 ASR 将语音转文字
3. ✅ 调用 Deepseek 提取位置槽位
4. ✅ 调用高德 MCP 服务计算相遇地点
5. ✅ 调用 Deepseek 生成回答文本
6. ✅ 调用百炼 TTS 合成语音
7. ✅ 返回合成的音频文件

## 功能说明

### ASR（语音识别）
- 使用阿里云百炼平台的 Qwen-ASR Flash 模型
- 音频通过 BASE64 编码上传
- 识别结果保存为 JSON 文件到 Storage 目录
- 支持中文语音识别，启用了文本规范化（ITN）
- 自动清除代理环境变量，确保 API 调用成功

### Deepseek（槽位提取 + 回答生成）
- 使用 deepseek-v4-flash 模型
- JSON 模式提取结构化槽位信息
- 提取用户位置和朋友位置（地址+城市）
- 基于 MCP 结果生成自然语言回答
- 低温度参数保证稳定性

### 高德 MCP（地点推荐）
- 使用 Streamable HTTP MCP 协议
- 完整的 MCP 调用链路：initialize → list_tools → call_tool
- 支持地理编码、距离计算、逆地理编码
- 计算两地中点作为推荐相遇地点
- 完整记录 MCP 调用日志到 Storage 目录

### TTS（文字转语音）
- 使用百炼平台的 qwen3-tts-flash 模型
- 非流式模式，返回音频 URL
- 自动下载并保存音频文件
- 使用 Cherry 女声音色
- 支持中文语音合成

## 日志文件

每次处理会在 Storage 目录生成以下文件：

| 文件名 | 说明 |
|--------|------|
| `input_*.webm` | 原始音频文件（用户录音） |
| `asr_*.json` | ASR 识别结果（文本+元数据） |
| `slot_*.json` | Deepseek 槽位提取结果 |
| `mcp_*.json` | 高德 MCP 完整调用日志 |
| `response_*.json` | Deepseek 生成的回答文本 |
| `tts_*.json` | TTS 合成元数据 |
| `output_*.mp3` | TTS 合成的音频文件（返回给前端） |

## 目录结构

```
backend/
├── main.py              # 主程序
├── requirements.txt     # Python 依赖
├── .env                 # 环境变量配置
├── README.md            # 说明文档
└── Storage/             # 音频文件存储目录
```
