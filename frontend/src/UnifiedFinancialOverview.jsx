import { useEffect, useState } from 'react'
import './RecallTechUnifiedFinance.css'

// Use only the explicitly selected Demo/Real record type for every request.
const money = value => {
  if (value == null) return '—'
  const numeric = Number(value)
  return Number.isFinite(numeric)
    ? new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' }).format(numeric)
    : '—'
}

function FinanceCard({ label, value, note }) {
  return (
    <article className="rtuf-card">
      <span className="rtuf-card__label">{label}</span>
      <strong className="rtuf-card__value">{value}</strong>
      <small className="rtuf-card__note">{note}</small>
    </article>
  )
}

const channelNames = {
  shopkeeper: 'Shopkeepers',
  facebook: 'Facebook',
  direct: 'Direct sales',
  other: 'Other sales'
}

export default function UnifiedFinancialOverview({ recordType = 'test', onRefresh }) {
  const [refreshKey, setRefreshKey] = useState(0)
  const [monthly, setMonthly] = useState(null)
  const [summary, setSummary] = useState(null)
  const [monthlyError, setMonthlyError] = useState('')
  const [summaryError, setSummaryError] = useState('')
  const [loading, setLoading] = useState(true)

  const mode = recordType === 'real' ? 'real' : 'test'
  const label = mode === 'real' ? 'Real Business' : 'Demo Mode'

  useEffect(() => {
    const controller = new AbortController()
    setLoading(true)
    setMonthly(null)
    setSummary(null)
    setMonthlyError('')
    setSummaryError('')

    const getReport = async path => {
      const response = await fetch(`/api${path}?record_type=${mode}`, {
        signal: controller.signal,
        credentials: 'same-origin',
        cache: 'no-store'
      })
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      return response.json()
    }

    Promise.allSettled([
      getReport('/reports/monthly'),
      getReport('/reports/summary')
    ]).then(results => {
      if (controller.signal.aborted) return
      if (results[0].status === 'fulfilled') setMonthly(results[0].value)
      else setMonthlyError(`Monthly report unavailable (${results[0].reason?.message || 'connection error'}).`)
      if (results[1].status === 'fulfilled') setSummary(results[1].value)
      else setSummaryError(`Financial summary unavailable (${results[1].reason?.message || 'connection error'}).`)
      setLoading(false)
    })

    return () => controller.abort()
  }, [mode, refreshKey])

  const current = monthly?.current_month
  const allTime = summary?.all_time
  const channels = Array.isArray(summary?.by_channel) ? summary.by_channel : []
  const incompleteCurrentProfit = current && current.gross_profit == null
  const incompleteAllTimeProfit = allTime && allTime.gross_profit == null

  const refresh = () => {
    setRefreshKey(n => n + 1)
    onRefresh?.()
  }

  return (
    <section className="rtuf-finance" aria-label={`${label} financial overview`}>
      <header className="rtd-section-label rtuf-heading">
        <div>
          <span>FINANCIAL OVERVIEW · {label.toUpperCase()}</span>
          <h3>Sales performance</h3>
        </div>
        <button type="button" className="rtuf-refresh" onClick={refresh}>
          ↻ Refresh dashboard
        </button>
      </header>
      {loading && <p role="status" className="rtd-notice">Loading {label.toLowerCase()} financial reports…</p>}
      {monthlyError && <p role="alert" className="rtd-notice rtd-notice--error">{monthlyError}</p>}
      {summaryError && <p role="alert" className="rtd-notice rtd-notice--error">{summaryError}</p>}

      <div className="rtuf-subheading">
        <h4>This month's sales</h4>
        <span>Completed {label.toLowerCase()} transactions only</span>
      </div>
      <div className="rtuf-grid rtuf-grid--three">
        <FinanceCard label="Monthly revenue" value={money(current?.revenue)} note="Revenue, not profit" />
        <FinanceCard
          label="Monthly gross profit"
          value={incompleteCurrentProfit ? 'Incomplete' : money(current?.gross_profit)}
          note={incompleteCurrentProfit
            ? `${current.missing_purchase_costs ?? 'Some'} device(s) missing purchase cost`
            : 'Before other expenses and taxes'}
        />
        <FinanceCard
          label="Devices sold this month"
          value={current?.devices_sold ?? '—'}
          note={current ? `${current.transactions ?? 0} completed transaction(s)` : 'Awaiting monthly report'}
        />
      </div>

      <div className="rtuf-subheading">
        <h4>All-time performance</h4>
        <span>Recorded sales in {label.toLowerCase()}</span>
      </div>
      <div className="rtuf-grid rtuf-grid--four">
        <FinanceCard
          label="Total sales revenue"
          value={money(allTime?.revenue)}
          note="Completed sales only"
        />
        <FinanceCard
          label="Known purchase costs"
          value={money(allTime?.known_purchase_costs)}
          note={allTime?.missing_purchase_costs
            ? `${allTime.missing_purchase_costs} device(s) missing purchase cost`
            : 'Recorded costs of sold devices'}
        />
        <FinanceCard
          label="Gross profit"
          value={incompleteAllTimeProfit ? 'Incomplete' : money(allTime?.gross_profit)}
          note={incompleteAllTimeProfit
            ? `Profit on known costs: ${money(allTime?.profit_on_known_costs)}`
            : 'Before other expenses and taxes'}
        />
        <FinanceCard
          label="Devices sold"
          value={allTime?.devices_sold ?? '—'}
          note={allTime ? `${allTime.transactions ?? 0} completed transaction(s)` : 'Awaiting summary'}
        />
      </div>

      <div className="rtuf-subheading">
        <h4>Sales channels</h4>
        <span>Breakdown of completed {label.toLowerCase()} sales</span>
      </div>
      {summary && channels.length === 0 && (
        <div className="rtuf-empty">No completed sales have been recorded in {label} yet.</div>
      )}
      <div className="rtuf-grid rtuf-grid--channels">
        {channels.map((channel, index) => (
          <FinanceCard
            key={`${channel.channel || 'channel'}-${index}`}
            label={channelNames[channel.channel] || channel.channel || 'Other channel'}
            value={money(channel.revenue)}
            note={`${channel.transactions ?? 0} transaction(s) · ${channel.devices_sold ?? 0} device(s) · Gross profit: ${channel.gross_profit == null ? 'Incomplete' : money(channel.gross_profit)}`}
          />
        ))}
      </div>
      <p className="rtuf-footnote">
        {label} figures exclude the other mode. Revenue is not profit. Gross profit excludes
        other expenses and taxes; missing purchase costs are flagged. No projected sales are included.
      </p>
    </section>
  )
}
