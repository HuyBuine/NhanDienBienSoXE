import { useState } from 'react'
import VideoUpload from './components/VideoUpload'
import CameraStream from './components/CameraStream'
import ETCGate from './components/ETCGate'
import VehicleManager from './components/VehicleManager'

const isMobileUA = /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent)

export default function App() {
  const [tab, setTab] = useState(isMobileUA ? 'camera' : 'video')

  return (
    <div>
      <header className="app-header">
        <div className="logo">
          <div className="logo-icon">🚗</div>
          <div className="logo-text">
            <h1>Nhận Diện Biển Số Việt Nam</h1>
            <p className="logo-sub">YOLOv8 + PaddleOCR · Thời gian thực</p>
          </div>
        </div>
        <div className="header-right">
          <span className="badge badge-blue">Demo</span>
          <span className="badge badge-purple">v1.0</span>
        </div>
      </header>

      <nav className="tabs">
        <button
          className={`tab-btn ${tab === 'video' ? 'active' : ''}`}
          onClick={() => setTab('video')}
        >
          <span className="tab-icon">📹</span>
          Upload Video
        </button>
        <button
          className={`tab-btn ${tab === 'camera' ? 'active' : ''}`}
          onClick={() => setTab('camera')}
        >
          <span className="tab-icon">📷</span>
          Camera Trực Tiếp
        </button>
        <button
          className={`tab-btn ${tab === 'etc' ? 'active' : ''}`}
          onClick={() => setTab('etc')}
        >
          <span className="tab-icon">🚦</span>
          ETC Trạm Thu Phí
        </button>
        <button
          className={`tab-btn ${tab === 'vehicles' ? 'active' : ''}`}
          onClick={() => setTab('vehicles')}
        >
          <span className="tab-icon">🗄️</span>
          Quản lý xe
        </button>
      </nav>

      <main>
        {tab === 'video'    && <VideoUpload />}
        {tab === 'camera'   && <CameraStream />}
        {tab === 'etc'      && <ETCGate />}
        {tab === 'vehicles' && <VehicleManager />}
      </main>
    </div>
  )
}
