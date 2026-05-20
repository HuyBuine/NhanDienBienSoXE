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

// ─── LED indicator ─────────────────────────────────────────────────────────────
function GateDisplay({ gateState }) {
  const isSuccess = gateState?.result === 'success'
  const isFail = gateState?.result && gateState.result !== 'success' && gateState.result !== 'waiting'
  const isWaiting = !gateState?.result || gateState.result === 'waiting'

  const ledColor = isWaiting ? '#555' : isSuccess ? '#00c853' : '#d50000'
  const ledGlow  = isWaiting ? 'none'
    : isSuccess ? '0 0 32px 12px #00c85388'
    : '0 0 32px 12px #d5000088'

  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 16, padding: '24px 0' }}>
      <div style={{
        width: 120, height: 120, borderRadius: '50%',
        background: ledColor, boxShadow: ledGlow,
        transition: 'all 0.4s ease',
        border: '4px solid #333',
      }} />

      <div style={{ textAlign: 'center' }}>
        {isWaiting && (
          <div style={{ color: '#aaa', fontSize: 18, fontWeight: 600 }}>⏳ Chờ biển số…</div>
        )}
        {isSuccess && (
          <>
            <div style={{ color: '#00c853', fontSize: 22, fontWeight: 700 }}>✅ MỞ CỔNG</div>
            <div style={{ color: '#fff', fontSize: 28, fontWeight: 800, marginTop: 6, letterSpacing: 2 }}>
              {gateState.bienso}
            </div>
            <div style={{ color: '#ccc', fontSize: 15, marginTop: 4 }}>{gateState.chuxe}</div>
            <div style={{ color: '#aaa', fontSize: 14, marginTop: 2 }}>
              Số dư còn: <strong style={{ color: '#00c853' }}>{gateState.sodu_sau?.toLocaleString()}đ</strong>
            </div>
            <div style={{ color: '#666', fontSize: 13, marginTop: 2 }}>
              Phí: {gateState.phi_tram?.toLocaleString()}đ
            </div>
          </>
        )}
        {isFail && (
          <>
            <div style={{ color: '#d50000', fontSize: 22, fontWeight: 700 }}>❌ ĐÓNG CỔNG</div>
            {gateState.bienso && (
              <div style={{ color: '#fff', fontSize: 22, fontWeight: 700, marginTop: 6, letterSpacing: 2 }}>
                {gateState.bienso}
              </div>
            )}
            <div style={{ color: '#ff6b6b', fontSize: 14, marginTop: 8, maxWidth: 240, textAlign: 'center' }}>
              {gateState.message}
            </div>
          </>
        )}
      </div>
    </div>
  )
}

// ─── Desktop ───────────────────────────────────────────────────────────────────
function ETCGateDesktop() {
  const [serverIp, setServerIp]   = useState(window.location.hostname)
  const [gateState, setGateState] = useState({ result: 'waiting' })
  const [transactions, setTx]     = useState([])
  const [connected, setConnected] = useState(false)

  const lastChecked  = useRef({ text: '', time: 0 })
  const resetTimer   = useRef()
  const pollRef      = useRef()
  const seenOnMount  = useRef(new Set())

  useEffect(() => {
    axios.get('/api/server-ip').then(r => setServerIp(r.data.ip)).catch(() => {})

    // Snapshot plates already in queue so we don't trigger on stale data
    axios.get('/api/recent-plates').then(({ data }) => {
      data.forEach(p => seenOnMount.current.add(p.text + p.time))
    }).catch(() => {})

    pollRef.current = setInterval(async () => {
      try {
        const { data } = await axios.get('/api/recent-plates')
        if (data.length > 0) {
          setConnected(true)
          const newest = data[0]
          if (!newest?.valid) return

          // Ignore plates that were already present when this tab was opened
          if (seenOnMount.current.has(newest.text + newest.time)) return

          const now = Date.now()
          const sameAsLast = newest.text === lastChecked.current.text
          const tooSoon    = now - lastChecked.current.time < 120000
          if (sameAsLast && tooSoon) return

          lastChecked.current = { text: newest.text, time: now }
          seenOnMount.current.add(newest.text + newest.time)

          const resp = await axios.post('/api/etc/check-plate', { bienso: newest.text })
          setGateState(resp.data)
          fetchTransactions()

          clearTimeout(resetTimer.current)
          resetTimer.current = setTimeout(() => setGateState({ result: 'waiting' }), 7000)
        }
      } catch (_) {}
    }, 1200)

    fetchTransactions()
    return () => {
      clearInterval(pollRef.current)
      clearTimeout(resetTimer.current)
    }
  }, [])

  const fetchTransactions = async () => {
    try {
      const { data } = await axios.get('/api/etc/transactions')
      setTx(data.slice(0, 5))
    } catch (_) {}
  }

  const port   = window.location.port
  const isPublicDomain = window.location.hostname !== 'localhost' &&
    !/^\d{1,3}(\.\d{1,3}){3}$/.test(window.location.hostname)
  const appUrl = isPublicDomain
    ? window.location.origin
    : /^\d{1,3}(\.\d{1,3}){3}$/.test(serverIp)
      ? `https://${serverIp}${port ? ':' + port : ''}`
      : window.location.origin

  return (
    <div className="page">
      <div className="grid-2">

        {/* QR + instructions */}
        <div className="card">
          <div className="card-title">
            <span className="title-icon">📡</span>
            Kết nối camera
            {connected && <span className="live-dot" style={{ marginLeft: 8 }}>Live</span>}
          </div>
          <div className="qr-box">
            <div className="qr-wrapper">
              <QRCodeSVG value={appUrl} size={160} bgColor="#ffffff" fgColor="#000000" level="M" />
            </div>
            <ul className="qr-steps">
              <li><span className="step-num">1</span>Điện thoại và máy tính <strong>cùng WiFi</strong></li>
              <li><span className="step-num">2</span>Quét QR → mở tab <strong>ETC Trạm Thu Phí</strong></li>
              <li><span className="step-num">3</span>Nhấn <strong>Bắt đầu camera</strong> trên điện thoại</li>
              <li><span className="step-num">4</span>Hướng camera vào biển số xe</li>
            </ul>
            <div className="qr-url">{appUrl}</div>
          </div>
        </div>

        {/* Gate LED */}
        <div className="card" style={{ display: 'flex', flexDirection: 'column', alignItems: 'center' }}>
          <div className="card-title" style={{ width: '100%' }}>
            <span className="title-icon">🚦</span>
            Trạng thái cổng
            <span className="spacer" />
            <span className="badge badge-blue">ESP32 endpoint: GET /api/etc/gate-status</span>
          </div>
          <GateDisplay gateState={gateState} />
        </div>
      </div>

      {/* Transaction log */}
      {transactions.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="card-title">
            <span className="title-icon">📋</span>
            Giao dịch gần đây
          </div>
          <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 14 }}>
            <thead>
              <tr style={{ borderBottom: '1px solid #333' }}>
                {['Thời gian','Biển số','Chủ xe','Phí','Số dư sau','Kết quả'].map(h => (
                  <th key={h} style={{ padding: '6px 10px', textAlign: 'left', color: '#888' }}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {transactions.map((t, i) => (
                <tr key={i} style={{ borderBottom: '1px solid #222' }}>
                  <td style={{ padding: '6px 10px', color: '#777' }}>{t.timestamp?.slice(11, 19)}</td>
                  <td style={{ padding: '6px 10px', fontFamily: 'monospace', fontWeight: 600 }}>{t.bienso}</td>
                  <td style={{ padding: '6px 10px' }}>{t.chuxe}</td>
                  <td style={{ padding: '6px 10px', color: '#f39c12' }}>{t.phi_tram?.toLocaleString()}đ</td>
                  <td style={{ padding: '6px 10px', color: '#00c853' }}>{t.sodu_sau?.toLocaleString()}đ</td>
                  <td style={{ padding: '6px 10px' }}>
                    <span className={`badge ${t.result === 'success' ? 'badge-green' : 'badge-red'}`}>
                      {t.result === 'success' ? '✓ Thành công' : '✗ Thất bại'}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

// ─── Mobile (streaming device) ─────────────────────────────────────────────────
function ETCGateMobile() {
  const [streaming, setStreaming] = useState(false)
  const [error, setError]         = useState('')
  const [fps, setFps]             = useState(0)

  const videoRef   = useRef()
  const canvasRef  = useRef()
  const annotRef   = useRef()
  const wsRef      = useRef()
  const frameTimer = useRef()
  const frameCount = useRef(0)
  const fpsTimer   = useRef()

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
      fpsTimer.current = setInterval(() => {
        setFps(frameCount.current)
        frameCount.current = 0
      }, 1000)
      frameTimer.current = setInterval(() => {
        if (ws.readyState !== WebSocket.OPEN) return
        const video = videoRef.current, canvas = canvasRef.current
        if (!video || !canvas) return
        canvas.width  = video.videoWidth  || 640
        canvas.height = video.videoHeight || 480
        canvas.getContext('2d').drawImage(video, 0, 0)
        canvas.toBlob(blob => {
          if (!blob) return
          const reader = new FileReader()
          reader.onloadend = () =>
            ws.send(JSON.stringify({ type: 'frame', data: reader.result.split(',')[1] }))
          reader.readAsDataURL(blob)
        }, 'image/jpeg', 0.75)
      }, 600)
    }

    ws.onmessage = (e) => {
      const msg = JSON.parse(e.data)
      if (msg.type === 'result' && msg.frame && annotRef.current) {
        frameCount.current += 1
        annotRef.current.src = 'data:image/jpeg;base64,' + msg.frame
      }
    }
    ws.onerror = () => { setError('Lỗi WebSocket.'); stopStream() }
    ws.onclose = () => setStreaming(false)
  }, [stopStream])

  useEffect(() => () => stopStream(), [stopStream])

  return (
    <div className="page" style={{ maxWidth: 520, margin: '0 auto' }}>
      <div className="card" style={{ marginBottom: 12, background: '#1a2a1a', border: '1px solid #00c853' }}>
        <div style={{ padding: '10px 16px', color: '#00c853', fontWeight: 600, fontSize: 14 }}>
          🚦 ETC — Hướng camera vào biển số. Kết quả hiển thị trên máy tính.
        </div>
      </div>

      {error && <div className="alert alert-error">✗ {error}</div>}

      <div className="card">
        <div className="card-title">
          <span className="title-icon">📷</span>
          Camera ETC
          <span className="spacer" />
          {streaming && <span className="live-dot">{fps} fps</span>}
        </div>

        <video ref={videoRef} className="hidden-video" muted playsInline />
        <canvas ref={canvasRef} style={{ display: 'none' }} />

        {streaming
          ? <img ref={annotRef} className="stream-canvas" alt="ETC detection" />
          : (
            <div className="empty-state" style={{ minHeight: 180 }}>
              <div className="empty-icon">🚗</div>
              <p>Nhấn <strong>Bắt đầu</strong> rồi hướng camera vào biển số</p>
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
    </div>
  )
}

export default function ETCGate() {
  return isMobile ? <ETCGateMobile /> : <ETCGateDesktop />
}
