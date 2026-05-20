function confClass(v) {
  const n = parseFloat(v) * 100
  if (n >= 80) return 'conf-high'
  if (n >= 50) return 'conf-mid'
  return 'conf-low'
}

export default function ResultsTable({ rows }) {
  if (!rows || rows.length === 0)
    return <p className="text-muted" style={{ padding: '12px 0' }}>Chưa có kết quả.</p>

  const cols = [
    { key: 'plate_display',      label: 'Biển số',    cls: 'mono' },
    { key: 'pred_text',          label: 'Chuẩn hoá',  cls: 'mono' },
    { key: 'ocr_confidence',     label: 'OCR Conf',   fmt: v => (parseFloat(v) * 100).toFixed(1) + '%', confKey: true },
    { key: 'detect_confidence',  label: 'Det Conf',   fmt: v => (parseFloat(v) * 100).toFixed(1) + '%', confKey: true },
    { key: 'is_valid_vn_plate',  label: 'Hợp lệ',    fmt: v => {
      const valid = v === true || v === 'True' || v === 1 || v === '1'
      return valid
        ? <span className="badge badge-green">✓ Hợp lệ</span>
        : <span className="badge badge-red">✗</span>
    }},
  ]

  return (
    <div className="results-table-wrap">
      <table>
        <thead>
          <tr>
            <th>#</th>
            {cols.map(c => <th key={c.key}>{c.label}</th>)}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              <td>{i + 1}</td>
              {cols.map(c => (
                <td
                  key={c.key}
                  className={c.confKey ? confClass(row[c.key]) : (c.cls || '')}
                >
                  {c.fmt ? c.fmt(row[c.key]) : (row[c.key] ?? '—')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
