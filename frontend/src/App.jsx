import { useState, useRef } from 'react'
import axios from 'axios'
import './App.css'

const BACKEND_URL = 'http://localhost:8013'

function App() {
  const [isRecording, setIsRecording] = useState(false)
  const [isProcessing, setIsProcessing] = useState(false)
  const [statusMessage, setStatusMessage] = useState('点击麦克风按钮开始录音')
  const [audioUrl, setAudioUrl] = useState(null)
  
  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])
  const audioRef = useRef(null)

  const startRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      mediaRecorderRef.current = new MediaRecorder(stream)
      audioChunksRef.current = []

      mediaRecorderRef.current.ondataavailable = (event) => {
        if (event.data.size > 0) {
          audioChunksRef.current.push(event.data)
        }
      }

      mediaRecorderRef.current.onstop = async () => {
        const audioBlob = new Blob(audioChunksRef.current, { type: 'audio/webm' })
        await uploadAudio(audioBlob)
        
        stream.getTracks().forEach(track => track.stop())
      }

      mediaRecorderRef.current.start()
      setIsRecording(true)
      setStatusMessage('正在录音...请描述你和朋友的位置')
      setAudioUrl(null)
    } catch (error) {
      console.error('获取麦克风权限失败:', error)
      setStatusMessage('无法访问麦克风，请检查权限设置')
    }
  }

  const stopRecording = () => {
    if (mediaRecorderRef.current && isRecording) {
      mediaRecorderRef.current.stop()
      setIsRecording(false)
      setStatusMessage('录音结束，正在处理...')
    }
  }

  const uploadAudio = async (audioBlob) => {
    setIsProcessing(true)
    
    try {
      const formData = new FormData()
      formData.append('audio', audioBlob, 'recording.webm')

      setStatusMessage('正在上传音频...')
      
      const response = await axios.post(`${BACKEND_URL}/api/process`, formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
        responseType: 'blob'
      })

      const audioUrl = URL.createObjectURL(response.data)
      setAudioUrl(audioUrl)
      setStatusMessage('处理完成！点击播放按钮听取结果')
      
      if (audioRef.current) {
        audioRef.current.src = audioUrl
        audioRef.current.play()
      }
    } catch (error) {
      console.error('上传或处理失败:', error)
      setStatusMessage('处理失败，请重试')
    } finally {
      setIsProcessing(false)
    }
  }

  const playAudio = () => {
    if (audioRef.current && audioUrl) {
      audioRef.current.play()
    }
  }

  return (
    <div className="app-container">
      <div className="card">
        <h1 className="title">语音相遇地点推荐</h1>
        <p className="subtitle">告诉我你和朋友的位置，我来帮你找最佳相遇地点</p>
        
        <div className="mic-container">
          <button
            className={`mic-button ${isRecording ? 'recording' : ''}`}
            onClick={isRecording ? stopRecording : startRecording}
            disabled={isProcessing}
          >
            <svg className="mic-icon" viewBox="0 0 24 24" fill="currentColor">
              <path d="M12 14c1.66 0 3-1.34 3-3V5c0-1.66-1.34-3-3-3S9 3.34 9 5v6c0 1.66 1.34 3 3 3z"/>
              <path d="M17 11c0 2.76-2.24 5-5 5s-5-2.24-5-5H5c0 3.53 2.61 6.43 6 6.92V21h2v-3.08c3.39-.49 6-3.39 6-6.92h-2z"/>
            </svg>
          </button>
          
          <p className="mic-status">{statusMessage}</p>
        </div>

        {isProcessing && (
          <div className="loading-spinner">
            <div className="spinner"></div>
            <p>正在处理中，请稍候...</p>
          </div>
        )}

        {audioUrl && (
          <button
            className="play-button"
            onClick={playAudio}
            disabled={isProcessing}
          >
            <svg className="play-icon" viewBox="0 0 24 24" fill="currentColor">
              <path d="M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02z"/>
            </svg>
            播放结果
          </button>
        )}

        <div className="instructions">
          <h3>使用说明：</h3>
          <ol>
            <li>点击麦克风按钮开始录音</li>
            <li>说出你和朋友的位置，例如："我在北京天安门，朋友在北京西单"</li>
            <li>再次点击停止录音</li>
            <li>等待系统分析并为你推荐相遇地点</li>
          </ol>
        </div>

        <audio ref={audioRef} style={{ display: 'none' }} />
      </div>
    </div>
  )
}

export default App
