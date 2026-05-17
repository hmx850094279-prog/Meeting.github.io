from fastapi import FastAPI, File, UploadFile, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
import os
import uuid
import base64
import json
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv
import aiofiles
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

# 清除所有代理环境变量
proxy_vars = ['HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy', 'ALL_PROXY', 'all_proxy']
for var in proxy_vars:
    if var in os.environ:
        del os.environ[var]
        print(f"已清除代理变量: {var}")

# 加载环境变量
load_dotenv()

# 创建 FastAPI 应用
app = FastAPI(title="相遇地点推荐服务")

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5177", "http://127.0.0.1:5177", "http://localhost:5178", "http://127.0.0.1:5178"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 配置
PORT = int(os.getenv("PORT", 8013))
HOST = os.getenv("HOST", "0.0.0.0")
STORAGE_PATH = Path(os.getenv("STORAGE_PATH", "./Storage"))

# API 配置
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "")
DASHSCOPE_ASR_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
DASHSCOPE_TTS_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
DEEPSEEK_API_URL = "https://api.deepseek.com/chat/completions"
AMAP_API_KEY = os.getenv("AMAP_API_KEY", "")
AMAP_MCP_URL = f"https://mcp.amap.com/mcp?key={AMAP_API_KEY}" if AMAP_API_KEY else ""
AMAP_DEFAULT_CITY = os.getenv("AMAP_DEFAULT_CITY", "北京")

# 确保存储目录存在
STORAGE_PATH.mkdir(parents=True, exist_ok=True)

# MIME 类型映射
MIME_TYPE_MAP = {
    "webm": "audio/webm",
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "m4a": "audio/mp4",
    "ogg": "audio/ogg",
    "flac": "audio/flac",
}


async def call_asr_api(audio_path: Path) -> dict:
    """
    调用百炼平台 ASR API 进行语音识别
    
    Args:
        audio_path: 音频文件路径
        
    Returns:
        dict: 包含识别文本和元数据的字典
    """
    if not DASHSCOPE_API_KEY:
        raise ValueError("未配置 DASHSCOPE_API_KEY，请在 .env 文件中配置")
    
    # 读取音频文件并转为 BASE64
    with open(audio_path, "rb") as f:
        audio_bytes = f.read()
    
    base64_str = base64.b64encode(audio_bytes).decode("utf-8")
    
    # 获取文件扩展名并确定 MIME 类型
    file_extension = audio_path.suffix.lstrip(".")
    mime_type = MIME_TYPE_MAP.get(file_extension, "audio/webm")
    
    # 构造 Data URL
    data_uri = f"data:{mime_type};base64,{base64_str}"
    
    print(f"📝 音频文件大小: {len(audio_bytes)} bytes")
    print(f"📝 BASE64 长度: {len(base64_str)} chars")
    print(f"📝 MIME 类型: {mime_type}")
    
    # 构造请求
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": "qwen3-asr-flash",
        "messages": [
            {
                "role": "user",
                "content": [
                    {
                        "type": "input_audio",
                        "input_audio": {
                            "data": data_uri
                        }
                    }
                ]
            }
        ],
        "stream": False,
        "asr_options": {
            "language": "zh",
            "enable_itn": True
        }
    }
    
    print(f"🚀 调用 ASR API: {DASHSCOPE_ASR_URL}")
    
    # 发送请求
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            DASHSCOPE_ASR_URL,
            headers=headers,
            json=payload
        )
    
    if response.status_code != 200:
        error_msg = f"ASR API 调用失败: {response.status_code} - {response.text}"
        print(f"❌ {error_msg}")
        raise HTTPException(status_code=500, detail=error_msg)
    
    result = response.json()
    
    # 提取识别文本
    text = result["choices"][0]["message"]["content"]
    annotations = result["choices"][0]["message"].get("annotations", [])
    
    print(f"✅ ASR 识别成功: {text}")
    if annotations:
        print(f"📊 附加信息: {annotations}")
    
    return {
        "text": text,
        "annotations": annotations,
        "usage": result.get("usage", {})
    }


async def extract_locations_with_deepseek(text: str) -> dict:
    """
    使用 Deepseek 提取文本中的两个地址
    
    Args:
        text: ASR 识别的文本
        
    Returns:
        dict: 包含两个地址的字典
    """
    if not DEEPSEEK_API_KEY:
        raise ValueError("未配置 DEEPSEEK_API_KEY，请在 .env 文件中配置")
    
    system_prompt = """你是一个地址提取助手。从用户的描述中提取两个人的位置信息。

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
}"""
    
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": "deepseek-v4-flash",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": f"请提取以下文本中的两个地址：\n{text}"}
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "max_tokens": 500
    }
    
    print(f"🤖 调用 Deepseek API 提取槽位...")
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            DEEPSEEK_API_URL,
            headers=headers,
            json=payload
        )
    
    if response.status_code != 200:
        error_msg = f"Deepseek API 调用失败: {response.status_code} - {response.text}"
        print(f"❌ {error_msg}")
        raise HTTPException(status_code=500, detail=error_msg)
    
    result = response.json()
    content = result["choices"][0]["message"]["content"]
    
    # 解析 JSON
    try:
        locations = json.loads(content)
        print(f"✅ Deepseek 提取成功:")
        print(f"   用户位置: {locations.get('user_location', {})}")
        print(f"   朋友位置: {locations.get('friend_location', {})}")
        
        return {
            "locations": locations,
            "usage": result.get("usage", {})
        }
    except json.JSONDecodeError as e:
        print(f"❌ JSON 解析失败: {content}")
        raise HTTPException(status_code=500, detail=f"JSON 解析失败: {str(e)}")


async def call_amap_mcp(location1: dict, location2: dict, request_id: str) -> dict:
    """
    调用高德 MCP 服务计算相遇地点
    
    Args:
        location1: 用户位置 {address, city}
        location2: 朋友位置 {address, city}
        request_id: 请求 ID
        
    Returns:
        dict: 包含推荐地点和距离信息
    """
    if not AMAP_API_KEY:
        raise ValueError("未配置 AMAP_API_KEY，请在 .env 文件中配置")
    
    # MCP 调用日志
    mcp_log = {
        "request_id": request_id,
        "mcp_url_host": "https://mcp.amap.com/mcp",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "steps": []
    }
    
    try:
        print(f"🗺️  连接高德 MCP 服务...")
        
        async with streamable_http_client(AMAP_MCP_URL) as streams:
            read_stream, write_stream, *_ = streams
            async with ClientSession(read_stream, write_stream) as session:
                
                # 步骤 1: Initialize
                await session.initialize()
                mcp_log["steps"].append({
                    "step": "initialize",
                    "success": True,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ MCP 初始化成功")
                
                # 步骤 2: List tools
                tools_result = await session.list_tools()
                tool_names = [t.name for t in tools_result.tools]
                mcp_log["steps"].append({
                    "step": "list_tools",
                    "success": True,
                    "tools": tool_names,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ 获取工具列表: {tool_names}")
                
                # 步骤 3: 地理编码 - 获取位置 1 坐标
                print(f"📍 地理编码: {location1['address']} ({location1['city']})")
                result1 = await session.call_tool(
                    "maps_geo",
                    arguments={
                        "address": location1["address"],
                        "city": location1["city"]
                    }
                )
                
                geo1 = parse_geocode_result(result1.content)
                mcp_log["steps"].append({
                    "step": "call_tool",
                    "tool": "maps_geo",
                    "arguments": {"address": location1["address"], "city": location1["city"]},
                    "success": True,
                    "result_preview": {"lng": geo1["lng"], "lat": geo1["lat"]},
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ 位置1坐标: ({geo1['lng']}, {geo1['lat']})")
                
                # 步骤 4: 地理编码 - 获取位置 2 坐标
                print(f"📍 地理编码: {location2['address']} ({location2['city']})")
                result2 = await session.call_tool(
                    "maps_geo",
                    arguments={
                        "address": location2["address"],
                        "city": location2["city"]
                    }
                )
                
                # 调试信息:打印返回内容
                print(f"🔍 DEBUG - result2.content: {result2.content}")
                if result2.content and len(result2.content) > 0:
                    print(f"🔍 DEBUG - data.text: '{result2.content[0].text}'")
                
                geo2 = parse_geocode_result(result2.content)
                mcp_log["steps"].append({
                    "step": "call_tool",
                    "tool": "maps_geo",
                    "arguments": {"address": location2["address"], "city": location2["city"]},
                    "success": True,
                    "result_preview": {"lng": geo2["lng"], "lat": geo2["lat"]},
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ 位置2坐标: ({geo2['lng']}, {geo2['lat']})")
                
                # 步骤 5: 计算距离
                origin = f"{geo1['lng']},{geo1['lat']}"
                destination = f"{geo2['lng']},{geo2['lat']}"
                
                print(f"📏 计算距离...")
                distance_result = await session.call_tool(
                    "maps_distance",
                    arguments={
                        "origins": origin,
                        "destination": destination,
                        "type": 0  # 直线距离
                    }
                )
                
                distance_data = parse_distance_result(distance_result.content)
                mcp_log["steps"].append({
                    "step": "call_tool",
                    "tool": "maps_distance",
                    "arguments": {"origins": origin, "destination": destination, "type": 0},
                    "success": True,
                    "result_preview": distance_data,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ 距离: {distance_data['distance']} 米")
                
                # 计算中点（简单平均）
                mid_lng = (geo1["lng"] + geo2["lng"]) / 2
                mid_lat = (geo1["lat"] + geo2["lat"]) / 2
                
                # 步骤 6: 逆地理编码 - 获取中点地址
                print(f"🎯 逆地理编码中点: ({mid_lng}, {mid_lat})")
                mid_result = await session.call_tool(
                    "maps_regeocode",
                    arguments={
                        "location": f"{mid_lng},{mid_lat}"
                    }
                )
                
                mid_address = parse_regeocode_result(mid_result.content)
                mcp_log["steps"].append({
                    "step": "call_tool",
                    "tool": "maps_regeocode",
                    "arguments": {"location": f"{mid_lng},{mid_lat}"},
                    "success": True,
                    "result_preview": mid_address,
                    "timestamp": datetime.now(timezone.utc).isoformat()
                })
                print(f"✅ 中点地址: {mid_address['formatted_address']}")
                
                # 构造结果
                mcp_result = {
                    "location1": {
                        **location1,
                        "coordinates": {"lng": geo1["lng"], "lat": geo1["lat"]},
                        "formatted_address": geo1.get("formatted_address", "")
                    },
                    "location2": {
                        **location2,
                        "coordinates": {"lng": geo2["lng"], "lat": geo2["lat"]},
                        "formatted_address": geo2.get("formatted_address", "")
                    },
                    "meeting_point": {
                        "coordinates": {"lng": mid_lng, "lat": mid_lat},
                        "address": mid_address["formatted_address"],
                        "province": mid_address.get("province", ""),
                        "city": mid_address.get("city", ""),
                        "district": mid_address.get("district", "")
                    },
                    "distance": distance_data
                }
                
                mcp_log["normalized_result"] = mcp_result
                mcp_log["finished_at"] = datetime.now(timezone.utc).isoformat()
                
                return {
                    "result": mcp_result,
                    "mcp_log": mcp_log
                }
                
    except Exception as e:
        print(f"❌ MCP 调用失败: {str(e)}")
        mcp_log["error"] = str(e)
        mcp_log["finished_at"] = datetime.now(timezone.utc).isoformat()
        raise HTTPException(status_code=500, detail=f"MCP 调用失败: {str(e)}")


def parse_geocode_result(content: list) -> dict:
    """解析地理编码结果"""
    if not content or len(content) == 0:
        raise ValueError("地理编码结果为空")
    
    data = content[0]
    
    # 兼容不同的返回格式
    if isinstance(data.text, str):
        # 检查是否为空字符串
        if not data.text or data.text.strip() == "":
            raise ValueError("地理编码 API 返回空结果,可能是地址无法识别或 API 配置问题")
        data_dict = json.loads(data.text)
    else:
        data_dict = data.text
    
    # 尝试多种可能的结构
    if "results" in data_dict and len(data_dict["results"]) > 0:
        item = data_dict["results"][0]
    elif "geocodes" in data_dict and len(data_dict["geocodes"]) > 0:
        item = data_dict["geocodes"][0]
    else:
        raise ValueError(f"无法解析地理编码结果: {data_dict}")
    
    location = item.get("location", "")
    if "," in location:
        lng, lat = map(float, location.split(","))
    else:
        raise ValueError(f"无效的坐标格式: {location}")
    
    return {
        "lng": lng,
        "lat": lat,
        "formatted_address": item.get("formatted_address", ""),
        "level": item.get("level", "")
    }


def parse_distance_result(content: list) -> dict:
    """解析距离计算结果"""
    if not content or len(content) == 0:
        raise ValueError("距离计算结果为空")
    
    data = content[0]
    
    if isinstance(data.text, str):
        data_dict = json.loads(data.text)
    else:
        data_dict = data.text
    
    if "results" in data_dict and len(data_dict["results"]) > 0:
        item = data_dict["results"][0]
    else:
        raise ValueError(f"无法解析距离结果: {data_dict}")
    
    # 确保 distance 和 duration 是数字类型
    distance = item.get("distance", 0)
    duration = item.get("duration", 0)
    
    return {
        "distance": int(distance) if isinstance(distance, str) else distance,
        "duration": int(duration) if isinstance(duration, str) else duration
    }


def parse_regeocode_result(content: list) -> dict:
    """解析逆地理编码结果"""
    if not content or len(content) == 0:
        raise ValueError("逆地理编码结果为空")
    
    data = content[0]
    
    if isinstance(data.text, str):
        data_dict = json.loads(data.text)
    else:
        data_dict = data.text
    
    # 处理包含 regeocode 的标准格式
    if "regeocode" in data_dict:
        regeocode = data_dict["regeocode"]
        addr_component = regeocode.get("addressComponent", {})
        city = addr_component.get("city", "")
        # 处理 city 可能是数组的情况
        if isinstance(city, list):
            city = city[0] if city else ""
        
        return {
            "formatted_address": regeocode.get("formatted_address", ""),
            "province": addr_component.get("province", ""),
            "city": city,
            "district": addr_component.get("district", "")
        }
    
    # 处理直接的地址组件格式
    elif "province" in data_dict or "district" in data_dict:
        city = data_dict.get("city", "")
        # 处理 city 可能是数组的情况
        if isinstance(city, list):
            city = city[0] if city else ""
        
        # 构造 formatted_address
        parts = []
        if data_dict.get("province"):
            parts.append(data_dict["province"])
        if city:
            parts.append(city)
        if data_dict.get("district"):
            parts.append(data_dict["district"])
        
        return {
            "formatted_address": "".join(parts),
            "province": data_dict.get("province", ""),
            "city": city,
            "district": data_dict.get("district", "")
        }
    else:
        raise ValueError(f"无法解析逆地理编码结果: {data_dict}")


async def generate_response_with_deepseek(mcp_result: dict) -> str:
    """
    使用 Deepseek 生成自然语言回答
    
    Args:
        mcp_result: MCP 返回的推荐结果
        
    Returns:
        str: 生成的回答文本
    """
    if not DEEPSEEK_API_KEY:
        raise ValueError("未配置 DEEPSEEK_API_KEY，请在 .env 文件中配置")
    
    loc1 = mcp_result["location1"]
    loc2 = mcp_result["location2"]
    meeting = mcp_result["meeting_point"]
    distance = mcp_result["distance"]["distance"]
    
    prompt = f"""根据以下信息，生成一段简洁友好的推荐相遇地点的回答（50字以内）：

位置1: {loc1['address']}
位置2: {loc2['address']}
推荐相遇地点: {meeting['address']}
两地距离: {distance}米（约{distance/1000:.1f}公里）

要求：
1. 语气友好自然
2. 说明推荐的相遇地点
3. 提及距离信息
4. 50字以内"""
    
    headers = {
        "Authorization": f"Bearer {DEEPSEEK_API_KEY}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": "deepseek-v4-flash",
        "messages": [
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.7,
        "max_tokens": 200
    }
    
    print(f"💬 调用 Deepseek 生成回答...")
    
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.post(
            DEEPSEEK_API_URL,
            headers=headers,
            json=payload
        )
    
    if response.status_code != 200:
        error_msg = f"Deepseek API 调用失败: {response.status_code} - {response.text}"
        print(f"❌ {error_msg}")
        raise HTTPException(status_code=500, detail=error_msg)
    
    result = response.json()
    generated_text = result["choices"][0]["message"]["content"]
    
    print(f"✅ Deepseek 生成完成: {generated_text}")
    
    return {
        "text": generated_text,
        "usage": result.get("usage", {})
    }


async def call_tts_api(text: str, timestamp: str, unique_id: str) -> Path:
    """
    调用百炼平台 TTS API 进行文字转语音
    
    Args:
        text: 要合成的文本
        timestamp: 时间戳
        unique_id: 唯一 ID
        
    Returns:
        Path: 保存的音频文件路径
    """
    if not DASHSCOPE_API_KEY:
        raise ValueError("未配置 DASHSCOPE_API_KEY，请在 .env 文件中配置")
    
    headers = {
        "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
        "Content-Type": "application/json"
    }
    
    payload = {
        "model": "qwen3-tts-flash",
        "input": {
            "text": text,
            "voice": "Cherry",  # 使用 Cherry 女声
            "language_type": "Chinese"
        }
    }
    
    print(f"🔊 调用 TTS API...")
    print(f"   📝 文本: {text}")
    
    # 发送请求
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            DASHSCOPE_TTS_URL,
            headers=headers,
            json=payload
        )
    
    if response.status_code != 200:
        error_msg = f"TTS API 调用失败: {response.status_code} - {response.text}"
        print(f"❌ {error_msg}")
        raise HTTPException(status_code=500, detail=error_msg)
    
    result = response.json()
    
    # 调试:打印完整的响应结构
    print(f"🔍 DEBUG - TTS API 响应: {json.dumps(result, ensure_ascii=False, indent=2)}")
    
    # 获取音频 URL - 支持不同的响应格式
    if "output" in result:
        output = result["output"]
        
        # 尝试多种可能的格式
        if "audio" in output and isinstance(output["audio"], dict) and "url" in output["audio"]:
            audio_url = output["audio"]["url"]
        elif "audio_url" in output:
            audio_url = output["audio_url"]
        elif "url" in output:
            audio_url = output["url"]
        else:
            raise ValueError(f"无法从响应中找到音频 URL: {output}")
        
        task_status = output.get("task_status", "SUCCEEDED")
    else:
        raise ValueError(f"TTS API 响应格式不正确: {result}")
    
    print(f"✅ TTS 合成成功")
    print(f"   🎵 音频 URL: {audio_url}")
    print(f"   📊 任务状态: {task_status}")
    
    # 下载音频文件
    print(f"⬇️  下载音频文件...")
    async with httpx.AsyncClient(timeout=60.0) as client:
        audio_response = await client.get(audio_url)
    
    if audio_response.status_code != 200:
        error_msg = f"下载音频失败: {audio_response.status_code}"
        print(f"❌ {error_msg}")
        raise HTTPException(status_code=500, detail=error_msg)
    
    # 保存音频文件
    output_filename = f"output_{timestamp}_{unique_id}.mp3"
    output_path = STORAGE_PATH / output_filename
    
    async with aiofiles.open(output_path, 'wb') as f:
        await f.write(audio_response.content)
    
    print(f"✅ 音频文件已保存")
    print(f"   📁 路径: {output_path.name}")
    print(f"   📊 大小: {len(audio_response.content)} bytes")
    
    # 保存 TTS 结果元数据
    tts_meta_filename = f"tts_{timestamp}_{unique_id}.json"
    tts_meta_path = STORAGE_PATH / tts_meta_filename
    
    async with aiofiles.open(tts_meta_path, 'w', encoding='utf-8') as f:
        await f.write(json.dumps({
            "text": text,
            "audio_url": audio_url,
            "audio_file": output_filename,
            "task_status": task_status,
            "usage": result.get("usage", {}),
            "request_id": result.get("request_id", "")
        }, ensure_ascii=False, indent=2))
    
    print(f"   💾 元数据已保存: {tts_meta_path.name}")
    
    return output_path


@app.get("/")
async def root():
    """健康检查接口"""
    return {
        "status": "running",
        "service": "相遇地点推荐服务",
        "version": "1.0.0",
        "asr_configured": bool(DASHSCOPE_API_KEY),
        "deepseek_configured": bool(DEEPSEEK_API_KEY),
        "amap_configured": bool(AMAP_API_KEY)
    }


@app.post("/api/process")
async def process_audio(audio: UploadFile = File(...)):
    """
    接收音频文件并处理
    
    完整流程：
    1. ✅ 保存音频文件
    2. ✅ ASR: 语音转文字（百炼 Qwen-ASR）
    3. ✅ NLU: 槽位提取（Deepseek）
    4. ✅ 地点推荐: 调用高德 MCP
    5. ✅ 生成回答: Deepseek 生成
    6. ✅ TTS: 文字转语音（百炼 Qwen-TTS）
    7. ✅ 返回合成的音频文件
    """
    
    try:
        # ========== 步骤 1: 保存音频文件 ==========
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        unique_id = str(uuid.uuid4())[:8]
        request_id = f"{timestamp}_{unique_id}"
        
        file_extension = audio.filename.split(".")[-1] if "." in audio.filename else "webm"
        input_filename = f"input_{timestamp}_{unique_id}.{file_extension}"
        input_path = STORAGE_PATH / input_filename
        
        async with aiofiles.open(input_path, 'wb') as f:
            content = await audio.read()
            await f.write(content)
        
        print(f"\n{'='*70}")
        print(f"📝 请求 ID: {request_id}")
        print(f"{'='*70}")
        print(f"✅ [1/6] 音频文件已保存")
        print(f"   📁 路径: {input_path.name}")
        print(f"   📊 大小: {len(content)} bytes")
        
        # ========== 步骤 2: ASR 语音识别 ==========
        print(f"\n🎤 [2/6] ASR 语音识别")
        asr_result = await call_asr_api(input_path)
        recognized_text = asr_result["text"]
        
        # 保存 ASR 结果
        asr_output_filename = f"asr_{timestamp}_{unique_id}.json"
        asr_output_path = STORAGE_PATH / asr_output_filename
        async with aiofiles.open(asr_output_path, 'w', encoding='utf-8') as f:
            await f.write(json.dumps(asr_result, ensure_ascii=False, indent=2))
        
        print(f"   📝 识别文本: {recognized_text}")
        print(f"   💾 已保存: {asr_output_path.name}")
        
        # ========== 步骤 3: Deepseek 槽位提取 ==========
        print(f"\n🧠 [3/6] Deepseek 槽位提取")
        slot_result = await extract_locations_with_deepseek(recognized_text)
        locations = slot_result["locations"]
        
        # 保存槽位提取结果
        slot_output_filename = f"slot_{timestamp}_{unique_id}.json"
        slot_output_path = STORAGE_PATH / slot_output_filename
        async with aiofiles.open(slot_output_path, 'w', encoding='utf-8') as f:
            await f.write(json.dumps(slot_result, ensure_ascii=False, indent=2))
        
        print(f"   💾 已保存: {slot_output_path.name}")
        
        # ========== 步骤 4: 高德 MCP 地点推荐 ==========
        print(f"\n🗺️  [4/6] 高德 MCP 地点推荐")
        mcp_response = await call_amap_mcp(
            locations.get("user_location", {}),
            locations.get("friend_location", {}),
            request_id
        )
        mcp_result = mcp_response["result"]
        mcp_log = mcp_response["mcp_log"]
        
        # 保存 MCP 完整日志
        mcp_log_filename = f"mcp_{timestamp}_{unique_id}.json"
        mcp_log_path = STORAGE_PATH / mcp_log_filename
        async with aiofiles.open(mcp_log_path, 'w', encoding='utf-8') as f:
            await f.write(json.dumps(mcp_log, ensure_ascii=False, indent=2))
        
        print(f"   📍 推荐地点: {mcp_result['meeting_point']['address']}")
        print(f"   📏 距离: {mcp_result['distance']['distance']}米")
        print(f"   💾 MCP日志已保存: {mcp_log_path.name}")
        
        # ========== 步骤 5: Deepseek 生成回答 ==========
        print(f"\n💬 [5/6] Deepseek 生成回答")
        response_result = await generate_response_with_deepseek(mcp_result)
        generated_text = response_result["text"]
        
        # 保存生成结果
        response_output_filename = f"response_{timestamp}_{unique_id}.json"
        response_output_path = STORAGE_PATH / response_output_filename
        async with aiofiles.open(response_output_path, 'w', encoding='utf-8') as f:
            await f.write(json.dumps({
                "generated_text": generated_text,
                "mcp_result": mcp_result,
                "usage": response_result["usage"]
            }, ensure_ascii=False, indent=2))
        
        print(f"   📝 生成文本: {generated_text}")
        print(f"   💾 已保存: {response_output_path.name}")
        
        # ========== 步骤 6: TTS 文字转语音 ==========
        print(f"\n🔊 [6/6] TTS 文字转语音")
        tts_output_path = await call_tts_api(generated_text, timestamp, unique_id)
        
        print(f"\n{'='*70}")
        print(f"✅ 全部流程完成！")
        print(f"{'='*70}\n")
        
        # 返回 TTS 生成的音频文件
        return FileResponse(
            path=tts_output_path,
            media_type="audio/mpeg",
            filename=f"meeting_recommendation_{unique_id}.mp3"
        )
        
    except Exception as e:
        print(f"\n❌ 处理失败: {str(e)}")
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"处理音频失败: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    print(f"🚀 启动服务: http://{HOST}:{PORT}")
    print(f"📁 存储路径: {STORAGE_PATH.absolute()}")
    uvicorn.run(app, host=HOST, port=PORT)
