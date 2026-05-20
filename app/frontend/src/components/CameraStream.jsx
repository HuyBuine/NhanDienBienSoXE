import { useState, useRef, useEffect, useCallback } from 'react'
import { QRCodeSVG } from 'qrcode.react'
import axios from 'axios'

const isMobile = /Mobi|Android|iPhone|iPad|iPod|BlackBerry|IEMobile|Opera Mini/i.test(navigator.userAgent)
  || navigator.maxTouchPoints > 1
  || window.innerWidth < 900

function buildWsUrl() {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/api/ws/stream`
}

// ─── Desktop ──────────────────────────────────────────────────────────────────
function DesktopView() {
  const [serverIp, setServerIp] = useState(window.location.hostname)
  const [plates, setPlates]     = useState([])
  const [connected, setConnected] = useState(false)
  const pollRef = useRef()
  const prevLen = useRef(0)

  useEffect(() => {
    axios.get('/api/server-ip').then(r => setServerIp(r.data.ip)).catch(() => {})
    pollRef.current = setInterval(async () => {
      try {
        const { data } = await axios.get('/api/recent-plates')
        if (data.length > 0) {
          setConnected(true)
          setPlates(data)
          prevLen.current = data.length
        }
      } catch (_) {}
    }, 1200)
    return () => clearInterval(pollRef.current)
  }, [])

  const port = window.location.port
  const isPublicDomain = window.location.hostname !== 'localhost' &&
    !/^\d{1,3}(\.\d{1,3}){3}$/.test(window.location.hostname)
  const appUrl = isPublicDomain
    ? window.location.origin
    : /^\d{1,3}(\.\d{1,3}){3}$/.test(serverIp)
      ? `https://${serverIp}${port ? ':' + port : ''}`
      : window.location.origin

  const handleClear = () => {
    setPlates([])
    prevLen.current = 0
  }

  const uniqueCount = new Set(plates.map(p => p.display || p.text)).size

  return (
    <div className="page">
      <div className="grid-2">

        {/* QR + instructions */}
        <div className="card">
          <div className="card-title">
            <span className="title-icon">📡</span>
            Kết nối điện thoại
          </div>
          <div className="qr-box">
            <div className="qr-wrapper">
              <QRCodeSVG value={appUrl} size={170} bgColor="#ffffff" fgColor="#000000" level="M" />
            </div>
            <ul className="qr-steps">
              <li>
                <span className="step-num">1</span>
                Đảm bảo điện thoại và máy tính <strong>cùng WiFi</strong>
              </li>
              <li>
                <span className="step-num">2</span>
                Quét mã QR hoặc truy cập URL bên dưới
              </li>
              <li>
                <span className="step-num">3</span>
                Nhấn <strong>Bắt đầu camera</strong> trên điện thoại
              </li>
            </ul>
            <div className="qr-url">{appUrl}</div>
            <div className="alert alert-warn" style={{ marginBottom: 0, width: '100%' }}>
              Safari: nhấn <strong>Hiển thị chi tiết → Truy cập trang web này</strong> nếu báo không an toàn
            </div>
          </div>
        </div>

        {/* Live plates */}
        <div className="card">
          <div className="card-title">
            <span className="title-icon">🔎</span>
            Phát hiện trực tiếp
            <span className="spacer" />
            {connected && plates.length > 0 && (
              <span className="live-dot">Live</span>
            )}
            {plates.length > 0 && (
              <>
                <span className="badge badge-blue">{uniqueCount} biển</span>
                <button className="btn btn-ghost btn-sm" onClick={handleClear}>Xóa</button>
              </>
            )}
          </div>

          {plates.length === 0 ? (
            <div className="empty-state">
              <div className="empty-icon">📡</div>
              <p>Chờ tín hiệu từ camera điện thoại…</p>
            </div>
          ) : (
            <div className="plate-list">
              {plates.map((p, i) => (
                <div key={i} className={`plate-item ${i < 2 ? 'plate-new' : ''}`}>
                  <div>
                    <div className="plate-text">{p.display || p.text}</div>
                    <div className="plate-meta">
                      conf {(p.confidence * 100).toFixed(1)}% · {p.time}
                    </div>
                  </div>
                  {p.valid
                    ? <span className="badge badge-green">Hợp lệ</span>
                    : <span className="badge badge-red">Không hợp lệ</span>
                  }
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

// ─── Mobile ───────────────────────────────────────────────────────────────────
function MobileView() {
  const [streaming, setStreaming] = useState(false)
  const [plates, setPlates]       = useState([])
  const [error, setError]         = useState('')
  const [fps, setFps]             = useState(0)
  const [frameCount2, setFrameCount2] = useState(0)

  const videoRef   = useRef()
  const canvasRef  = useRef()
  const annotRef   = useRef()
  const wsRef      = useRef()
  const frameTimer = useRef()
  const frameCount = useRef(0)
  const fpsTimer   = useRef()
  const totalFrames = useRef(0)

  const stopStream = useCallback(() => {
    clearInterval(frameTimer.current)
    clearInterval(fpsTimer.current)
    if (wsRef.current) { wsRef.current.close(); wsRef.current = null }
    if (videoRef.current?.srcObject) {
      videoRef.current.srcObject.getTracks().forEach(t => t.stop())
      videoRef.current.srcObject = null
    }
    setStreaming(false)
    setFps(0)
  }, [])

  const startStream = useCallback(async () => {
    setError('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment', width: { ideal: 640 }, height: { ideal: 480 } },
      })
      videoRef.current.srcObject = stream
      await videoRef.current.play()
    } catch (e) {
      setError('Không thể truy cập camera: ' + e.message)
      return
    }

    const ws = new WebSocket(buildWsUrl())
    wsRef.current = ws

    ws.onopen = () => {
      setStreaming(true)
      frameCount.current = 0
      totalFrames.current = 0
      fpsTimer.current = setInterval(() => {
        setFps(frameCount.current)
        frameCount.current = 0
      }, 1000)
      frameTimer.current = setInterval(() => {
        if (ws.readyState !== WebSocket.OPEN) return
        const video  = videoRef.current
        const canvas = canvasRef.current
        if (!video || !canvas) return
        canvas.width  = video.videoWidth  || 640
        canvas.height = video.videoHeight || 480
        canvas.getContext('2d').drawImage(video, 0, 0)
        canvas.toBlob(blob => {
          if (!blob) return
          const reader = new FileReader()
          reader.onloadend = () => {
            ws.send(JSON.stringify({ type: 'frame', data: reader.result.split(',')[1] }))
          }
          reader.readAsDataURL(blob)
        }, 'image/jpeg', 0.75)
      }, 600)
    }

    ws.onmessage = (e) => {
      const msg = JSON.parse(e.data)
      if (msg.type === 'result') {
        frameCount.current += 1
        totalFrames.current += 1
        setFrameCount2(totalFrames.current)
        if (msg.frame && annotRef.current)
          annotRef.current.src = 'data:image/jpeg;base64,' + msg.frame
        if (msg.plates?.length > 0)
          setPlates(prev => [...msg.plates, ...prev].slice(0, 30))
      }
    }
    ws.onerror = () => {
      setError('Lỗi kết nối WebSocket. Đảm bảo backend đang chạy.')
      stopStream()
    }
    ws.onclose = () => setStreaming(false)
  }, [stopStream])

  useEffect(() => () => stopStream(), [stopStream])

  const uniqueCount = new Set(plates.map(p => p.display || p.text)).size

  return (
    <div className="page" style={{ maxWidth: 520, margin: '0 auto' }}>
      {error && <div className="alert alert-error">✗ {error}</div>}

      <div className="card">
        <div className="card-title">
          <span className="title-icon">📷</span>
          Camera
          <span className="spacer" />
          {streaming && (
            <>
              <span className="live-dot">{fps} fps</span>
              <span className="badge badge-blue">{frameCount2} frames</span>
            </>
          )}
        </div>

        <video ref={videoRef} className="hidden-video" muted playsInline />
        <canvas ref={canvasRef} style={{ display: 'none' }} />

        {streaming
          ? <img ref={annotRef} className="stream-canvas" alt="live detection" />
          : (
            <div className="empty-state" style={{ minHeight: 200 }}>
              <div className="empty-icon">📷</div>
              <p>Nhấn <strong>Bắt đầu camera</strong> để mở camera</p>
            </div>
          )
        }

        <div className="mt16">
          {!streaming
            ? <button className="btn btn-primary btn-full" onClick={startStream}>▶ Bắt đầu camera</button>
            : <button className="btn btn-danger  btn-full" onClick={stopStream}>⏹ Dừng</button>
          }
        </div>
      </div>

      {plates.length > 0 && (
        <div className="card mt16">
          <div className="card-title">
            <span className="title-icon">🔎</span>
            Biển số phát hiện
            <span className="spacer" />
            <span className="badge badge-blue">{uniqueCount} biển</span>
            <button className="btn btn-ghost btn-sm" onClick={() => setPlates([])}>Xóa</button>
          </div>
          <div className="plate-list">
            {plates.map((p, i) => (
              <div key={i} className={`plate-item ${i === 0 ? 'plate-new' : ''}`}>
                <div>
                  <div className="plate-text">{p.display || p.text}</div>
                  <div className="plate-meta">conf {(p.confidence * 100).toFixed(1)}% · {p.time}</div>
                </div>
                {p.valid
                  ? <span className="badge badge-green">Hợp lệ</span>
                  : <span className="badge badge-red">Không hợp lệ</span>
                }
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

export default function CameraStream() {
  return isMobile ? <MobileView /> : <DesktopView />
}
