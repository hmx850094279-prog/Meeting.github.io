# Meeting Frontend

相遇地点推荐应用的前端部分，基于 React + Vite 构建。

## 安装依赖

```bash
cd frontend
npm install
```

## 启动开发服务器

```bash
npm run dev
```

服务将运行在 `http://localhost:5177`

## 功能说明

1. **录音功能**：点击麦克风按钮开始录音，再次点击停止录音
2. **自动上传**：录音结束后自动上传到后端 API（`http://localhost:8013/api/process`）
3. **音频播放**：处理完成后自动播放返回的语音结果
4. **手动播放**：可点击播放按钮重新播放结果

## 技术栈

- React 18
- Vite 5
- Axios
- Web Audio API
