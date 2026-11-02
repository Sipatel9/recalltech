import { useEffect, useState } from 'react'
import './RecallTechFinance.css'

const currencyFormatter = new Intl.NumberFormat('en-GB', {
  style: 'currency',
  currency: 'GBP',
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
})

function money(amount) {
  const value = Number(amount)
  return Number.isFinite(value) ? currencyFormatter.format(value) : '—'
}

function monthLabel(isoDate) {
  if (!isoDate) return 'This month'
  const date = new Date(`${isoDate}T12:00:00Z`)
  return Number.isNaN(date.getTime())
    ? 'This month'
    : new Intl.DateTimeFormat('en-GB', { month: 'long', year: 'numeric', timeZone: 'UTC' }).format(date)
}

function FinanceIcon({ name }) {
  const common = {
    width: 21, height: 21, viewBox: '0 0 24 24', fill: 'none',
    stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round', strokeLinejoin: 'round',
    'aria-hidden': true,
  }
  const paths = {
    revenue: <><rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 10h18M7 15h3"/></>,
    profit: <><path d="M3 17 9 11l4 4 8-9"/><path d="M15 6h6v6"/></>,
    units: <><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="M3 8v9l9 5 9-5V8M12 13v9"/></>,
    growth: <><path d="M4 19V5M4 19h16M8 15l4-4 3 2 5-6"/></>,
  }
  return <svg {...common}>{paths[name] || paths.revenue}</svg>
}

function FinanceMetric({ icon, label, value, note, accent = 'blue' }) {
  return (
    <article className={`rtf-metric rtf-metric--${accent}`}>
      <div className="rtf-metric__top">
        <span>{label}</span>
        <span className="rtf-metric__icon"><FinanceIcon name={icon}/></span>
      </div>
      <strong className="rtf-metric__value">{value}</strong>
      <span className="rtf-metric__note">{note}</span>
    </article>
  )
}

export default function FinancialOverview() {
  const [recordType, setRecordType] = useState('real')
  const [report, setReport] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function loadReport() {
      setLoading(true)
      setError('')
      setReport(null)

      try {
        const response = await fetch(
          `/api/reports/monthly?record_type=${encodeURIComponent(recordType)}`,
          { signal: controller.signal }
        )
        if (!response.ok) throw new Error(`Financial report unavailable (${response.status})`)
        const data = await response.json()
        if (!controller.signal.aborted) setReport(data)
      } catch (err) {
        if (err.name !== 'AbortError' && !controller.signal.aborted) {
          setError(err.message || 'Unable to load financial reports')
        }
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }

    loadReport()
    return () => controller.abort()
  }, [recordType])

  const current = report?.current_month
  const previous = report?.previous_month
  const missingCosts = Number(current?.missing_purchase_costs || 0)
  const hasCompleteProfit = current && current.gross_profit !== null
  const growth = report?.revenue_growth_percent
  const growthValue = growth === null || growth === undefined ? null : Number(growth)
  const demo = recordType === 'test'

  const currentRevenue = Number(current?.revenue || 0)
  const previousRevenue = Number(previous?.revenue || 0)
  const maxRevenue = Math.max(currentRevenue, previousRevenue, 1)
  const currentBar = currentRevenue === 0 ? 0 : Math.max(3, (currentRevenue / maxRevenue) * 100)
  const previousBar = previousRevenue === 0 ? 0 : Math.max(3, (previousRevenue / maxRevenue) * 100)

  return (
    <section className="rtf-finance" aria-label="Monthly financial overview">
      <div className="rtf-finance__heading">
        <div>
          <span className="rtf-kicker">BUSINESS INTELLIGENCE</span>
          <h3>Financial overview</h3>
          <p>Revenue, gross profit and monthly sales performance.</p>
        </div>
        <div className="rtf-mode" role="group" aria-label="Financial data mode">
          <button
            type="button"
            aria-pressed={!demo}
            className={!demo ? 'rtf-mode__button rtf-mode__button--active' : 'rtf-mode__button'}
            onClick={() => setRecordType('real')}
          >
            Real business
          </button>
          <button
            type="button"
            aria-pressed={demo}
            className={demo ? 'rtf-mode__button rtf-mode__button--active' : 'rtf-mode__button'}
            onClick={() => setRecordType('test')}
          >
            Demo data
          </button>
        </div>
      </div>

      <div className={`rtf-banner ${demo ? 'rtf-banner--demo' : ''}`} role="status">
        <span className="rtf-banner__dot"/>
        <div>
          <strong>{demo ? 'Demonstration mode' : 'Real business mode'}</strong>
          <span>
            {demo
              ? 'These are fictional test transactions, not your uncle’s earnings.'
              : 'Only completed sales marked “real” count towards these figures.'}
          </span>
        </div>
      </div>

      {loading && <div className="rtf-state" role="status">Loading monthly financial report…</div>}
      {!loading && error && <div className="rtf-state rtf-state--error" role="alert">{error}. Check that the FastAPI server is running and Vite proxies /api to the backend.</div>}

      {!loading && !error && current && (
        <>
          <div className="rtf-month"><span>{monthLabel(current.month)}</span><span>{demo ? 'Demo figures' : 'Verified business figures'}</span></div>
          <div className="rtf-metrics">
            <FinanceMetric
              icon="revenue" label="Monthly revenue" value={money(current.revenue)}
              note={`${current.transactions} completed transaction${current.transactions === 1 ? '' : 's'}`}
              accent="blue"
            />
            <FinanceMetric
              icon="profit" label="Gross profit"
              value={hasCompleteProfit ? money(current.gross_profit) : 'Incomplete'}
              note={hasCompleteProfit
                ? 'Before fees, expenses and taxes'
                : `${missingCosts} device${missingCosts === 1 ? '' : 's'} missing purchase cost`}
              accent="green"
            />
            <FinanceMetric
              icon="units" label="Devices sold" value={current.devices_sold}
              note="In completed sales this month" accent="purple"
            />
            <FinanceMetric
              icon="growth" label="Revenue growth"
              value={growthValue === null || !Number.isFinite(growthValue)
                ? 'N/A'
                : `${growthValue > 0 ? '+' : ''}${growthValue.toFixed(2)}%`}
              note={growthValue === null
                ? 'No revenue in previous month'
                : 'Compared with previous month'}
              accent="amber"
            />
          </div>

          {missingCosts > 0 && (
            <div className="rtf-cost-warning" role="note">
              <strong>Profit is incomplete.</strong> {missingCosts} sold device{missingCosts === 1 ? ' has' : 's have'} no purchase cost recorded.
              {' '}Profit from devices with known costs: <strong>{money(current.profit_on_known_costs)}</strong>.
              Do not treat this partial amount as total gross profit.
            </div>
          )}

          <div className="rtf-comparison">
            <div className="rtf-comparison__head">
              <div>
                <span className="rtf-kicker">MONTHLY COMPARISON</span>
                <h4>Revenue performance</h4>
              </div>
              <span className="rtf-comparison__unit">GBP · Completed sales</span>
            </div>
            <div className="rtf-bars">
              <div className="rtf-bar-row">
                <div className="rtf-bar-row__labels"><span>{monthLabel(previous?.month)}</span><strong>{money(previous?.revenue)}</strong></div>
                <div className="rtf-bar-track" aria-label={`Previous month: ${money(previous?.revenue)}`}>
                  <div className="rtf-bar-fill rtf-bar-fill--previous" style={{ width: `${previousBar}%` }}/>
                </div>
              </div>
              <div className="rtf-bar-row">
                <div className="rtf-bar-row__labels"><span>{monthLabel(current.month)}</span><strong>{money(current.revenue)}</strong></div>
                <div className="rtf-bar-track" aria-label={`Current month: ${money(current.revenue)}`}>
                  <div className="rtf-bar-fill rtf-bar-fill--current" style={{ width: `${currentBar}%` }}/>
                </div>
              </div>
            </div>
          </div>
        </>
      )}
    </section>
  )
}
