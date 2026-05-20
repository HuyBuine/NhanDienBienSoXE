import { useState, useEffect } from 'react'
import axios from 'axios'

const EMPTY_FORM = { bienso: '', chuxe: '', trangthai: 'active', sodu: 0 }

export default function VehicleManager() {
  const [vehicles, setVehicles] = useState([])
  const [loading, setLoading]   = useState(false)
  const [error, setError]       = useState('')
  const [showAdd, setShowAdd]   = useState(false)
  const [form, setForm]         = useState(EMPTY_FORM)
  const [rechargeId, setRechargeId]   = useState(null)
  const [rechargeAmt, setRechargeAmt] = useState('')
  const [saving, setSaving]           = useState(false)

  const fetchVehicles = async () => {
    setLoading(true)
    try {
      const { data } = await axios.get('/api/etc/vehicles')
      setVehicles(data)
      setError('')
    } catch (e) {
      setError('Không thể kết nối MongoDB. Hãy chắc MongoDB đang chạy.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchVehicles() }, [])

  const handleAdd = async () => {
    if (!form.bienso.trim() || !form.chuxe.trim()) return
    setSaving(true)
    try {
      await axios.post('/api/etc/vehicles', { ...form, sodu: Number(form.sodu) })
      setForm(EMPTY_FORM)
      setShowAdd(false)
      fetchVehicles()
    } catch (e) {
      setError(e.response?.data?.error || 'Lỗi thêm xe')
    } finally {
      setSaving(false)
    }
  }

  const toggleStatus = async (v) => {
    const next = v.trangthai === 'active' ? 'inactive' : 'active'
    await axios.put(`/api/etc/vehicles/${v.bienso}`, { trangthai: next })
    fetchVehicles()
  }

  const handleDelete = async (bienso) => {
    if (!window.confirm(`Xóa xe ${bienso}?`)) return
    await axios.delete(`/api/etc/vehicles/${bienso}`)
    fetchVehicles()
  }

  const handleRecharge = async (bienso) => {
    const amt = Number(rechargeAmt)
    if (!amt || amt <= 0) return
    const vehicle = vehicles.find(v => v.bienso === bienso)
    if (!vehicle) return
    setSaving(true)
    try {
      await axios.put(`/api/etc/vehicles/${bienso}`, { sodu: vehicle.sodu + amt })
      setRechargeId(null)
      setRechargeAmt('')
      fetchVehicles()
    } catch (e) {
      setError('Lỗi nạp tiền')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="page">
      <div className="card">
        <div className="card-title">
          <span className="title-icon">🚗</span>
          Danh sách phương tiện
          <span className="spacer" />
          <span className="badge badge-blue">{vehicles.length} xe</span>
          <button className="btn btn-primary btn-sm" onClick={() => setShowAdd(s => !s)}>
            {showAdd ? '✕ Đóng' : '+ Thêm xe'}
          </button>
          <button className="btn btn-ghost btn-sm" onClick={fetchVehicles}>↻</button>
        </div>

        {error && <div className="alert alert-error" style={{ marginBottom: 12 }}>⚠ {error}</div>}

        {/* Add form */}
        {showAdd && (
          <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16, padding: 12, background: '#1a1a2e', borderRadius: 8, border: '1px solid #333' }}>
            <input
              className="input" placeholder="Biển số *" value={form.bienso}
              onChange={e => setForm(f => ({ ...f, bienso: e.target.value.toUpperCase() }))}
              style={{ flex: '1 1 120px', minWidth: 100 }}
            />
            <input
              className="input" placeholder="Chủ xe *" value={form.chuxe}
              onChange={e => setForm(f => ({ ...f, chuxe: e.target.value }))}
              style={{ flex: '2 1 160px', minWidth: 140 }}
            />
            <input
              className="input" type="number" placeholder="Số dư (đ)" value={form.sodu}
              onChange={e => setForm(f => ({ ...f, sodu: e.target.value }))}
              style={{ flex: '1 1 120px', minWidth: 100 }}
            />
            <select
              className="input" value={form.trangthai}
              onChange={e => setForm(f => ({ ...f, trangthai: e.target.value }))}
              style={{ flex: '1 1 100px', minWidth: 90 }}
            >
              <option value="active">Active</option>
              <option value="inactive">Inactive</option>
            </select>
            <button className="btn btn-primary" onClick={handleAdd} disabled={saving}>
              {saving ? '…' : 'Lưu'}
            </button>
          </div>
        )}

        {/* Table */}
        {loading ? (
          <div className="empty-state"><p>Đang tải…</p></div>
        ) : vehicles.length === 0 ? (
          <div className="empty-state">
            <div className="empty-icon">🚗</div>
            <p>Chưa có phương tiện nào</p>
          </div>
        ) : (
          <div style={{ overflowX: 'auto' }}>
            <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 14 }}>
              <thead>
                <tr style={{ borderBottom: '1px solid #333' }}>
                  {['Biển số','Chủ xe','Trạng thái','Số dư','Thao tác'].map(h => (
                    <th key={h} style={{ padding: '8px 12px', textAlign: 'left', color: '#888', fontWeight: 600 }}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {vehicles.map(v => (
                  <>
                    <tr key={v.bienso} style={{ borderBottom: '1px solid #1e1e1e' }}>
                      <td style={{ padding: '10px 12px', fontFamily: 'monospace', fontWeight: 700, fontSize: 15 }}>
                        {v.bienso}
                      </td>
                      <td style={{ padding: '10px 12px' }}>{v.chuxe}</td>
                      <td style={{ padding: '10px 12px' }}>
                        <span className={`badge ${v.trangthai === 'active' ? 'badge-green' : 'badge-red'}`}>
                          {v.trangthai === 'active' ? '✓ Active' : '✗ Inactive'}
                        </span>
                      </td>
                      <td style={{ padding: '10px 12px', color: v.sodu >= 5000 ? '#00c853' : '#d50000', fontWeight: 600 }}>
                        {v.sodu?.toLocaleString()}đ
                      </td>
                      <td style={{ padding: '10px 12px' }}>
                        <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                          <button
                            className="btn btn-ghost btn-sm"
                            onClick={() => { setRechargeId(rechargeId === v.bienso ? null : v.bienso); setRechargeAmt('') }}
                          >
                            💳 Nạp tiền
                          </button>
                          <button className="btn btn-ghost btn-sm" onClick={() => toggleStatus(v)}>
                            {v.trangthai === 'active' ? '🔒 Khóa' : '🔓 Mở'}
                          </button>
                          <button className="btn btn-danger btn-sm" onClick={() => handleDelete(v.bienso)}>
                            🗑
                          </button>
                        </div>
                      </td>
                    </tr>
                    {rechargeId === v.bienso && (
                      <tr key={v.bienso + '_recharge'} style={{ background: '#0d1117', borderBottom: '1px solid #333' }}>
                        <td colSpan={5} style={{ padding: '8px 12px' }}>
                          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                            <span style={{ color: '#888', fontSize: 13 }}>Nạp thêm:</span>
                            <input
                              className="input" type="number" placeholder="Số tiền (đ)"
                              value={rechargeAmt}
                              onChange={e => setRechargeAmt(e.target.value)}
                              style={{ width: 140 }}
                            />
                            <button className="btn btn-primary btn-sm" onClick={() => handleRecharge(v.bienso)} disabled={saving}>
                              {saving ? '…' : 'Xác nhận'}
                            </button>
                            <button className="btn btn-ghost btn-sm" onClick={() => setRechargeId(null)}>Hủy</button>
                            <span style={{ color: '#666', fontSize: 12 }}>
                              Hiện tại: {v.sodu?.toLocaleString()}đ → Sau: {(v.sodu + (Number(rechargeAmt) || 0)).toLocaleString()}đ
                            </span>
                          </div>
                        </td>
                      </tr>
                    )}
                  </>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      <div className="card" style={{ marginTop: 12, background: '#0d1117', border: '1px solid #1e3a5f' }}>
        <div style={{ padding: '10px 16px', color: '#5b8dee', fontSize: 13 }}>
          <strong>ESP32 polling endpoint:</strong>
          <code style={{ background: '#111', padding: '2px 8px', borderRadius: 4, marginLeft: 8 }}>
            GET /api/etc/gate-status
          </code>
          <span style={{ color: '#666', marginLeft: 12 }}>
            Trả về <code style={{ background: '#111', padding: '2px 4px', borderRadius: 4 }}>{`{"action":"open"|"close","bienso":"...","timestamp":"..."}`}</code>
          </span>
        </div>
      </div>
    </div>
  )
}
