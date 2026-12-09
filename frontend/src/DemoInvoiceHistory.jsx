import { useEffect, useState } from 'react'
import './DemoInvoiceHistory.css'
import SaleActions from './SaleActions'

const money = value => new Intl.NumberFormat('en-GB', {
  style: 'currency', currency: 'GBP'
}).format(Number(value) || 0)

function dateLabel(value) {
  if (!value) return 'Date not recorded'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Date not recorded'
    : new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }).format(date)
}

export default function DemoInvoiceHistory({ onSalesChanged }) {
  const [sales, setSales] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reviewingId, setReviewingId] = useState(null)
  const [confirmedId, setConfirmedId] = useState(null)
  const [reload, setReload] = useState(0)

  useEffect(() => {
    let active = true
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setError('')
      try {
        const response = await fetch('/api/invoices/demo-sales', { signal: controller.signal })
        const data = await response.json()
        if (!response.ok) throw new Error(data.detail || 'Could not load demo sales.')
        if (active) setSales(Array.isArray(data.sales) ? data.sales : [])
      } catch (err) {
        if (active && err.name !== 'AbortError') setError(err.message || 'Could not load demo sales.')
      } finally {
        if (active) setLoading(false)
      }
    }
    load()
    return () => { active = false; controller.abort() }
  }, [reload])

  const reviewSale = sales.find(sale => sale.sale_id === reviewingId)

  return (
    <section className="rsih" aria-labelledby="rsih-title">
      <div className="rsih-heading">
        <div>
          <span className="rsih-eyebrow">DEMONSTRATION INVOICES</span>
          <h3 id="rsih-title">Recent demo sales</h3>
          <p>Review a completed test sale, confirm its details, then download a sample PDF.</p>
        </div>
        <button type="button" className="rsih-refresh" onClick={() => {
          setReviewingId(null); setConfirmedId(null); setReload(x => x + 1)
        }} disabled={loading}>
          {loading ? 'Loading…' : '↻ Refresh sales'}
        </button>
      </div>
      <div className="rsih-banner" role="note">
        Sample documents only. These are fictional transactions, not genuine customer invoices.
      </div>
      {error && <p className="rsih-error" role="alert">{error}</p>}
      {loading && <p className="rsih-state" role="status">Loading completed demo sales…</p>}
      {!loading && !error && sales.length === 0 && (
        <p className="rsih-state">No completed demo sales found. Only sales marked “test” appear here.</p>
      )}
      {!loading && !error && sales.length > 0 && (
        <div className="rsih-list">
          {sales.map(sale => (
            <article key={sale.sale_id} className="rsih-sale">
              <div className="rsih-sale-info">
                <div className="rsih-sale-title">
                  <strong>Sale #{sale.sale_id}</strong>
                  <span className="rsih-demo-pill">DEMO</span>
                </div>
                <div className="rsih-device-names">{sale.device_names || 'Devices not listed'}</div>
                <p>
                  {sale.shop_name ? `${sale.customer_name} · ${sale.shop_name}` : sale.customer_name}
                  {' · '}{dateLabel(sale.sold_at)}
                  {' · '}{sale.device_count} {sale.device_count === 1 ? 'device' : 'devices'}
                </p>
              </div>
              <div className="rsih-sale-actions">
                <strong>{money(sale.total_amount)}</strong>
                <button type="button" className="rsih-review" onClick={() => {
                  setReviewingId(sale.sale_id)
                  setConfirmedId(null)
                }}>Review invoice</button>
              </div>
              <SaleActions sale={sale} recordType="test" onChanged={() => { setReload(x => x + 1); onSalesChanged?.() }} />
            </article>
          ))}
        </div>
      )}
      {reviewSale && (
        <div className="rsih-overlay" role="presentation" onMouseDown={event => {
          if (event.target === event.currentTarget) { setReviewingId(null); setConfirmedId(null) }
        }}>
          <div className="rsih-modal" role="dialog" aria-modal="true" aria-labelledby="rsih-review-title">
            <div className="rsih-modal-top">
              <div>
                <span className="rsih-eyebrow">SAMPLE DOCUMENT · VERIFY DETAILS</span>
                <h3 id="rsih-review-title">Demo invoice · Sale #{reviewSale.sale_id}</h3>
              </div>
              <button type="button" className="rsih-close" aria-label="Close invoice review" onClick={() => {
                setReviewingId(null); setConfirmedId(null)
              }}>×</button>
            </div>
            <dl className="rsih-details">
              <div><dt>Buyer</dt><dd>{reviewSale.customer_name}</dd></div>
              {reviewSale.shop_name && <div><dt>Shop</dt><dd>{reviewSale.shop_name}</dd></div>}
              <div><dt>Device(s)</dt><dd>{reviewSale.device_names}</dd></div>
              <div><dt>Date</dt><dd>{dateLabel(reviewSale.sold_at)}</dd></div>
              <div><dt>Recorded total</dt><dd>{money(reviewSale.total_amount)}</dd></div>
            </dl>
            <p className="rsih-warning">This PDF is for testing only. The download does not create a new sale or change inventory.</p>
            {confirmedId === reviewSale.sale_id ? (
              <a className="rsih-download" href={`/api/invoices/sales/${reviewSale.sale_id}/pdf`} download={`RecallTech-DEMO-${String(reviewSale.sale_id).padStart(5, '0')}.pdf`}>
                ↓ Download sample PDF invoice
              </a>
            ) : (
              <button type="button" className="rsih-download" onClick={() => setConfirmedId(reviewSale.sale_id)}>
                ✓ Confirm details
              </button>
            )}
            <button type="button" className="rsih-cancel" onClick={() => {
              setReviewingId(null); setConfirmedId(null)
            }}>Cancel / Close</button>
          </div>
        </div>
      )}
    </section>
  )
}
