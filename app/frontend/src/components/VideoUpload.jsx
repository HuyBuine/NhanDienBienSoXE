import { useState, useRef, useEffect, useCallback } from 'react'
import axios from 'axios'
import ResultsTable from './ResultsTable'

const fmt = (secs) => {
  const m = Math.floor(secs / 60).toString().padStart(2, '0')
  const s = (secs % 60).toString().padStart(2, '0')
  return `${m}:${s}`
}

const STEPS = [
  { label: 'YOLO\nDetect' },
  { label: 'PaddleOCR\nNhận dạng' },
  { label: 'Xử lý\nkết quả' },
]

function StepBar({ step, done }) {
  return (
    <div className="step-bar">
      {STEPS.map((s, i) => {
        const idx = i + 1
        const completed = done || step > idx
        const active = !done && step === idx
        return (
          <div key={i} className={`step-item ${completed ? 'step-done' : active ? 'step-active' : ''}`}>
            <div className="step-dot">
              {completed ? '✓' : idx}
            </div>
            <div className="step-label">{s.label}</div>
          </div>
        )
      })}
    </div>
  )
}

export default function VideoUpload() {
  const [file, setFile]           = useState(null)
  const [dragOver, setDragOver]   = useState(false)
  const [uploading, setUploading] = useState(false)
  const [status, setStatus]       = useState(null)
  const [results, setResults]     = useState([])
  const [videoUrl, setVideoUrl]   = useState(null)
  const [elapsed, setElapsed]     = useState(0)
  const fileRef  = useRef()
  const pollRef  = useRef()
  const timerRef = useRef()

  const pickFile = useCallback((f) => {
    if (!f) return
    setFile(f)
    setStatus(null)
    setResults([])
    setVideoUrl(null)
    setElapsed(0)
  }, [])

  const onDrop = useCallback((e) => {
    e.preventDefault()
    setDragOver(false)
    pickFile(e.dataTransfer.files[0])
  }, [pickFile])

  const startPoll = useCallback(() => {
    clearInterval(pollRef.current)
    pollRef.current = setInterval(async () => {
      try {
        const { data } = await axios.get('/api/status')
        setStatus(data)
        if (data.state === 'done') {
          clearInterval(pollRef.current)
          clearInterval(timerRef.current)
          const r = await axios.get('/api/results')
          setResults(r.data)
          setVideoUrl('/api/result-video?t=' + Date.now())
        }
        if (data.state === 'error') {
          clearInterval(pollRef.current)
          clearInterval(timerRef.current)
        }
      } catch (_) {}
    }, 1200)
  }, [])

  useEffect(() => () => {
    clearInterval(pollRef.current)
    clearInterval(timerRef.current)
  }, [])

  const isProcessing = status && (status.state === 'uploading' || status.state === 'processing')
  const isDone       = status?.state === 'done'
  const isError      = status?.state === 'error'
  const progress     = isDone ? 100 : (status?.step || 0) * 33

  useEffect(() => {
    if (isProcessing) {
      setElapsed(0)
      timerRef.current = setInterval(() => setElapsed(e => e + 1), 1000)
    } else {
      clearInterval(timerRef.current)
    }
    return () => clearInterval(timerRef.current)
  }, [isProcessing])

  const handleSubmit = useCallback(async () => {
    if (!file) return
    setUploading(true)
    setElapsed(0)
    setStatus({ state: 'uploading', step: 0, message: 'Đang tải video lên…' })
    setResults([])
    setVideoUrl(null)
    const form = new FormData()
    form.append('file', file)
    try {
      await axios.post('/api/upload-video', form, { headers: { 'Content-Type': 'multipart/form-data' } })
      setUploading(false)
      startPoll()
    } catch (err) {
      setUploading(false)
      clearInterval(timerRef.current)
      setStatus({ state: 'error', step: 0, message: 'Lỗi tải file: ' + err.message })
    }
  }, [file, startPoll])

  const uniquePlates = new Set(results.map(r => r.pred_text)).size
  const avgConf = results.length
    ? (results.reduce((s, r) => s + (parseFloat(r.ocr_confidence) || 0), 0) / results.length * 100).toFixed(0)
    : 0
  const validCount = results.filter(r => r.is_valid_vn_plate === true || r.is_valid_vn_plate === 'True' || r.is_valid_vn_plate === 1).length

  return (
    <div className="page">

      <div className="grid-2">
        {/* ── Left: Upload & control ── */}
        <div>
          <div className="card">
            <div className="card-title">
              <span className="title-icon">📂</span>
              Chọn video
            </div>

            <div
              className={`drop-zone ${dragOver ? 'drag-over' : ''}`}
              onDragOver={e => { e.preventDefault(); setDragOver(true) }}
              onDragLeave={() => setDragOver(false)}
              onDrop={onDrop}
              onClick={() => fileRef.current?.click()}
            >
              <div className="dz-icon">
                {file ? '🎬' : '📁'}
              </div>
              {file ? (
                <>
                  <div className="dz-title">{file.name}</div>
                  <div className="dz-file">{(file.size / 1024 / 1024).toFixed(2)} MB</div>
                  <div className="dz-sub" style={{ marginTop: 6 }}>Click để đổi video khác</div>
                </>
              ) : (
                <>
                  <div className="dz-title">Kéo thả file video vào đây</div>
                  <div className="dz-sub">hoặc click để chọn · MP4, AVI, MOV</div>
                </>
              )}
              <input type="file" accept="video/*" ref={fileRef} style={{ display: 'none' }}
                onChange={e => pickFile(e.target.files[0])} />
            </div>

            <div className="mt16">
              <button className="btn btn-primary btn-full" onClick={handleSubmit}
                disabled={!file || isProcessing}>
                {isProcessing ? '⏳  Đang xử lý…' : '▶  Chạy pipeline →'}
              </button>
            </div>

            {/* Step indicator */}
            {(isProcessing || isDone) && (
              <StepBar step={status?.step || 0} done={isDone} />
            )}

            {/* Timer */}
            {isProcessing && (
              <div className="timer-wrap">
                <div className="timer-clock">{fmt(elapsed)}</div>
                <div className="timer-label">đang xử lý</div>
              </div>
            )}
            {isDone && elapsed > 0 && (
              <div className="timer-wrap timer-done">
                <div className="timer-clock">{fmt(elapsed)}</div>
                <div className="timer-label">hoàn tất</div>
              </div>
            )}

            {/* Status alerts */}
            {status && (
              <div className="mt12">
                {isError      && <div className="alert alert-error">✗ {status.message}</div>}
                {isDone       && <div className="alert alert-success">✓ {status.message}</div>}
                {isProcessing && (
                  <>
                    <div className="alert alert-info">⚙ {status.message}</div>
                    <div className="progress-wrap">
                      <div className="progress-bar" style={{ width: progress + '%' }} />
                    </div>
                  </>
                )}
              </div>
            )}

            {/* Download button */}
            {isDone && videoUrl && (
              <a
                href={videoUrl}
                download="result_video.mp4"
                className="btn btn-ghost btn-full mt12"
              >
                ⬇ Tải video kết quả
              </a>
            )}
          </div>

          {/* Metrics */}
          {isDone && results.length > 0 && (
            <div className="grid-3 mt16">
              <div className="metric-card">
                <div className="val val-blue">{uniquePlates}</div>
                <div className="lbl">Biển số</div>
              </div>
              <div className="metric-card">
                <div className="val">{validCount}</div>
                <div className="lbl">Hợp lệ VN</div>
              </div>
              <div className="metric-card">
                <div className="val">{avgConf}%</div>
                <div className="lbl">OCR avg</div>
              </div>
            </div>
          )}
        </div>

        {/* ── Right: video result ── */}
        <div>
          <div className="card">
            <div className="card-title">
              <span className="title-icon">🎞</span>
              Video kết quả
              {isDone && <span className="badge badge-green" style={{ marginLeft: 'auto' }}>Hoàn tất</span>}
            </div>
            {videoUrl ? (
              <video src={videoUrl} controls autoPlay muted loop />
            ) : (
              <div className="video-placeholder" style={{ minHeight: 240 }}>
                <div className="vp-icon">🎞</div>
                <p>Video kết quả sẽ hiện ở đây sau khi pipeline chạy xong</p>
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Results table */}
      {results.length > 0 && (
        <div className="card mt20">
          <div className="card-title">
            <span className="title-icon">📊</span>
            Kết quả phát hiện
            <span style={{ marginLeft: 'auto' }} className="badge badge-blue">{results.length} lần detect</span>
          </div>
          <ResultsTable rows={results} />
        </div>
      )}
    </div>
  )
}
