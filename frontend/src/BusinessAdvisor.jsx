import { useEffect, useState } from 'react'
import './RecallTechRelease2.css'

// Daily summary and practical tips (dead stock, what to sell first, missing
// prices or locations). Read-only; numbers come from the selected mode only.

const money = value =>
  new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' }).format(Number(value) || 0)

const ICON = { warn: '⚠', good: '✓', info: '💡' }

function Stat({ label, period }) {
  return (
    <div className="rt2-advisor-stat">
      <span>{label}</span>
      <strong>{money(period?.revenue)}</strong>
      <small>
        {period?.items || 0} sold · profit {money(period?.profit)}
        {period?.profit_unknown_items ? ' (some costs missing)' : ''}
      </small>
    </div>
  )
}

export default function BusinessAdvisor({ recordType = 'real', refreshToken = 0 }) {
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setError('')
      try {
        const response = await fetch(`/api/advisor?record_type=${encodeURIComponent(recordType)}`, {
          signal: controller.signal
        })
        const body = await response.json()
        if (!response.ok) throw new Error(typeof body.detail === 'string' ? body.detail : 'Unable to load the summary.')
        if (!controller.signal.aborted) setData(body)
      } catch (err) {
        if (err.name !== 'AbortError') setError(err.message)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    load()
    return () => controller.abort()
  }, [recordType, refreshToken, reload])

  return (
    <section className="rt2-card rt2-advisor" aria-labelledby="rt2-advisor-title">
      <div className="rt2-card-head">
        <div>
          <span className="rtd-kicker">BUSINESS ADVISOR</span>
          <h3 id="rt2-advisor-title">Today's summary and tips</h3>
          <p className="rt2-muted">Worked out from your {recordType === 'real' ? 'Real Business' : 'Demo'} records.</p>
        </div>
        <button type="button" className="rt2-btn" onClick={() => setReload(x => x + 1)} disabled={loading}>
          {loading ? 'Checking…' : 'Refresh'}
        </button>
      </div>

      {error && <p className="rt2-error" role="alert">{error}</p>}

      {data && (
        <>
          <div className="rt2-advisor-summary">
            <Stat label="Today" period={data.periods.today} />
            <Stat label="This week" period={data.periods.this_week} />
            <Stat label="This month" period={data.periods.this_month} />
            <div className="rt2-advisor-stat">
              <span>Stock on hand</span>
              <strong>{data.stock.available} available</strong>
              <small>
                {money(data.stock.cost)} at cost
                {data.stock.reserved ? ` · ${data.stock.reserved} reserved` : ''}
              </small>
            </div>
          </div>

          {data.tips.length > 0 ? (
            <ul className="rt2-tips">
              {data.tips.map((tip, index) => (
                <li key={index} className={`rt2-tip rt2-tip--${tip.kind}`}>
                  <span className="rt2-tip-icon" aria-hidden="true">{ICON[tip.kind] || '•'}</span>
                  <span>{tip.text}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="rt2-ok">Everything looks tidy. No tips right now.</p>
          )}
        </>
      )}
    </section>
  )
}
