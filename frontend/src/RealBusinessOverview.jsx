import { useEffect, useState } from 'react'

const gbp = value => new Intl.NumberFormat('en-GB', {
  style: 'currency', currency: 'GBP'
}).format(Number(value || 0))

export default function RealBusinessOverview({ devices = [], loading = false, error = '', onNavigate }) {
  const [report, setReport] = useState(null)
  const [reportError, setReportError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    async function loadReport() {
      setReport(null)
      setReportError('')
      try {
        const response = await fetch('/api/reports/monthly?record_type=real', {
          signal: controller.signal
        })
        if (!response.ok) throw new Error('Unable to load real financial report.')
        const data = await response.json()
        if (!controller.signal.aborted) setReport(data)
      } catch (err) {
        if (!controller.signal.aborted) {
          setReportError(err.message || 'Unable to load real financial report.')
        }
      }
    }
    loadReport()
    return () => controller.abort()
  }, [])

  const available = devices.filter(device => device.status === 'in_stock').length
  const sold = devices.filter(device => device.status === 'sold').length
  const month = report?.current_month
  const profitIsIncomplete = month?.gross_profit == null

  return (
    <section className="rt-real-page" aria-label="Real business overview">
      <div className="rt-real-hero">
        <span className="rt-real-eyebrow">RECALLTECH · REAL BUSINESS</span>
        <h2>Your actual inventory, clearly separated.</h2>
        <p>This mode only shows devices classified as real. For now, it is read-only while we secure all business actions.</p>
        <button type="button" onClick={() => onNavigate('inventory')}>Explore real inventory →</button>
      </div>
      {loading && <p role="status">Loading real inventory…</p>}
      {error && <p role="alert" className="rt-real-error">{error}</p>}
      <div className="rt-real-section-heading">
        <span>LIVE INVENTORY</span><h3>Business at a glance</h3>
      </div>
      <div className="rt-real-grid">
        <div className="rt-real-card"><span>Total real devices</span><strong>{devices.length}</strong><small>Physical stock only</small></div>
        <div className="rt-real-card"><span>Available</span><strong>{available}</strong><small>Ready to sell</small></div>
        <div className="rt-real-card"><span>Marked sold</span><strong>{sold}</strong><small>Real inventory only</small></div>
      </div>
      <div className="rt-real-section-heading">
        <span>FINANCIAL OVERVIEW</span><h3>This month's real sales</h3>
      </div>
      {reportError && <p role="alert" className="rt-real-error">{reportError}</p>}
      <div className="rt-real-grid">
        <div className="rt-real-card"><span>Revenue</span><strong>{month ? gbp(month.revenue) : '—'}</strong><small>Completed, confirmed real sales</small></div>
        <div className="rt-real-card"><span>Gross profit</span><strong>{month ? (profitIsIncomplete ? 'Incomplete' : gbp(month.gross_profit)) : '—'}</strong><small>{profitIsIncomplete && month ? `${month.missing_purchase_costs} missing purchase costs` : 'Before expenses and taxes'}</small></div>
        <div className="rt-real-card"><span>Devices sold this month</span><strong>{month?.devices_sold ?? '—'}</strong><small>Confirmed real transactions</small></div>
      </div>
      <p className="rt-real-footnote">Real Business mode is a development preview, not an access-control or data-security boundary. Real device entry, sale recording and assistant access are disabled in this view until the backend enforces mode separation.</p>
    </section>
  )
}
