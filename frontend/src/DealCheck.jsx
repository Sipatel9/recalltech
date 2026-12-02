import { useEffect, useRef, useState } from 'react'
import './RecallTechDealCheck.css'
import './RecallTechAuthenticityRisk.css'

const initialForm = {
  brand: '',
  model: '',
  storage_capacity: '128GB',
  device_condition: 'good',
  asking_price: '',
  target_margin_percent: '20',
  estimated_costs: '0',
  imei: '',
  serial_number: '',
  box_imei: '',
  device_imei: '',
  box_serial: '',
  device_serial: '',
  operating_system: 'unknown',
  receipt_status: 'unknown',
  seller_id_status: 'unknown',
  activation_lock: 'unknown',
}

const money = value => {
  if (value === null || value === undefined || value === '') return 'Not available'
  const number = Number(value)
  return Number.isFinite(number)
    ? new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' }).format(number)
    : 'Not available'
}

const displayVerdict = verdict => ({
  buy: 'Buy — provisional',
  negotiate: 'Negotiate',
  walk_away: 'Walk away',
  insufficient_data: 'Insufficient data',
}[verdict] || 'Needs review')

export default function DealCheck({ recordType = 'test' }) {
  const [form, setForm] = useState(initialForm)
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const requestRef = useRef(null)
  const imeiRef = useRef(null)

  // Clear results and terminate any pending check when switching Demo/Real modes.
  useEffect(() => {
    requestRef.current?.abort()
    setResult(null)
    setError('')
    setLoading(false)
    return () => requestRef.current?.abort()
  }, [recordType])

  function update(event) {
    const { name, value } = event.target
    setForm(previous => ({ ...previous, [name]: value }))
    setResult(null) // A price shown for the previous inputs must not remain visible.
    setError('')
  }

  async function analyse(event) {
    event.preventDefault()
    if (loading) return
    const asking = Number(form.asking_price)
    const margin = Number(form.target_margin_percent)
    const costs = Number(form.estimated_costs)

    if (!form.brand.trim() || !form.model.trim() || !form.storage_capacity.trim() ||
        !Number.isFinite(asking) || asking <= 0 || !Number.isFinite(margin) ||
        margin < 0 || margin >= 100 || !Number.isFinite(costs) || costs < 0) {
      setError('Enter a device, a valid asking price, a margin below 100%, and non-negative costs.')
      return
    }

    const controller = new AbortController()
    requestRef.current = controller
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const response = await fetch('/api/deal-check/evaluate', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          brand: form.brand.trim(),
          model: form.model.trim(),
          storage_capacity: form.storage_capacity.trim(),
          device_condition: form.device_condition,
          asking_price: asking,
          target_margin_percent: margin,
          estimated_costs: costs,
          imei: form.imei.trim() || null,
          serial_number: form.serial_number.trim() || null,
          box_imei: form.box_imei.trim() || null,
          device_imei: form.device_imei.trim() || null,
          box_serial: form.box_serial.trim() || null,
          device_serial: form.device_serial.trim() || null,
          operating_system: form.operating_system,
          receipt_status: form.receipt_status,
          seller_id_status: form.seller_id_status,
          activation_lock: form.activation_lock,
          record_type: recordType,
        }),
        signal: controller.signal,
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        const detail = typeof data.detail === 'string' ? data.detail : ''
        throw new Error(detail || `Deal Check could not complete (HTTP ${response.status}).`)
      }
      if (data.record_type !== recordType || data.read_only !== true) {
        throw new Error('The response failed the expected mode/read-only checks.')
      }
      setResult(data)
    } catch (failure) {
      if (failure.name !== 'AbortError') setError(failure.message || 'Could not contact the Deal Check API.')
    } finally {
      if (requestRef.current === controller) {
        requestRef.current = null
        setLoading(false)
      }
    }
  }

  const comparisonCount = Number(result?.comparison_count || 0)
  const required = Number(result?.minimum_comparisons || 3)
  const enoughData = Boolean(result && comparisonCount >= required && result.estimated_resale_price != null)
  const imeiConcern = Boolean(result?.duplicate_imei_in_selected_mode || result?.imei_validation === 'invalid_checksum_or_format')
  const risk = result?.authenticity_risk
  const hasHighRisk = risk?.status === 'high_risk_flags'
  const verdict = hasHighRisk ? 'walk_away' : (!enoughData && !imeiConcern ? 'insufficient_data' : result?.verdict || 'insufficient_data')
  const warnings = Array.isArray(result?.warnings) ? result.warnings : []

  return (
    <section className="rt-deal" aria-label="Deal Check">
      <div className="rt-deal__hero">
        <div>
          <div className="rt-deal__eyebrow">RECALLTECH · BUYING INTELLIGENCE</div>
          <h2>Deal Check<span>.</span></h2>
          <p>Know your numbers before you buy. Compare an offer against your own completed sales and target margin.</p>
          <div className="rt-deal__hero-tags"><span>◈ Historical sales</span><span>✓ IMEI warnings</span><span>£ Margin-based pricing</span></div>
        </div>
        <div className="rt-deal__hero-mark" aria-hidden="true">£<span>✓</span></div>
      </div>

      <div className="rt-deal__mode" role="status">
        <span className="rt-deal__mode-dot" />
        {recordType === 'test' ? 'Demo Mode — uses test sales only' : 'Real Business — uses real sales only'}
        <span> · Read-only check</span>
      </div>

      <div className="rt-deal__layout">
        <form className="rt-deal__card rt-deal__form" onSubmit={analyse}>
          <div className="rt-deal__section-title"><span className="rt-deal__section-icon">01</span><div><h3>Check a potential purchase</h3><p>Enter the seller's offer and product details.</p></div></div>
          <div className="rt-deal__fields">
            <label>Brand
              <input name="brand" placeholder="e.g. Apple" value={form.brand} onChange={update} maxLength={100} required disabled={loading} />
            </label>
            <label>Model
              <input name="model" placeholder="e.g. iPhone 15 Pro" value={form.model} onChange={update} maxLength={150} required disabled={loading} />
            </label>
            <label>Storage
              <input name="storage_capacity" placeholder="e.g. 128GB" value={form.storage_capacity} onChange={update} maxLength={30} required disabled={loading} />
            </label>
            <label>Condition
              <select name="device_condition" value={form.device_condition} onChange={update} disabled={loading}>
                <option value="new">New</option>
                <option value="like_new">Like new</option>
                <option value="good">Good</option>
                <option value="fair">Fair</option>
                <option value="poor">Poor</option>
              </select>
            </label>
            <label>Seller's asking price (£)
              <input type="number" name="asking_price" value={form.asking_price} onChange={update} min="0.01" step="0.01" placeholder="e.g. 300" required disabled={loading} />
            </label>
            <label>Target gross margin (%)
              <input type="number" name="target_margin_percent" value={form.target_margin_percent} onChange={update} min="0" max="99.99" step="0.01" required disabled={loading} />
            </label>
            <label className="rt-deal__wide">Expected direct costs (£)
              <input type="number" name="estimated_costs" value={form.estimated_costs} onChange={update} min="0" step="0.01" required disabled={loading} />
              <small>Include estimated repairs, fees and other direct resale costs.</small>
            </label>
            <label className="rt-deal__wide">IMEI <span className="rt-deal__optional">(optional)</span>
              <div className="rt-deal__imei-row">
                <input ref={imeiRef} name="imei" value={form.imei} onChange={update} maxLength={50} inputMode="numeric" autoComplete="off" placeholder="Paste or scan a 15-digit IMEI" disabled={loading} />
                <button type="button" className="rt-deal__scanner-button" onClick={() => imeiRef.current?.focus()} disabled={loading}>Focus scanner</button>
              </div>
              <small>Hardware scanner supported. No external IMEI blacklist or manufacturer authenticity check is performed.</small>
            </label>
          </div>
          <div className="rt-risk-inputs">
            <h3>03 · Authenticity &amp; scam warning signs</h3>
            <p>Optional checks before buying. Only enter details you inspected; leave unknowns as <strong>Not checked</strong>. This is not an authenticity certificate.</p>
            <div className="rt-risk-fields">
              <label>Box IMEI (if visible)
                <input name="box_imei" value={form.box_imei} onChange={update} maxLength={50} inputMode="numeric" placeholder="IMEI printed on box" disabled={loading} autoComplete="off" />
              </label>
              <label>Device IMEI (from phone settings)
                <input name="device_imei" value={form.device_imei} onChange={update} maxLength={50} inputMode="numeric" placeholder="IMEI shown on phone" disabled={loading} autoComplete="off" />
              </label>
              <label>Box serial number
                <input name="box_serial" value={form.box_serial} onChange={update} maxLength={80} placeholder="Serial printed on box" disabled={loading} autoComplete="off" />
              </label>
              <label>Device serial number
                <input name="device_serial" value={form.device_serial} onChange={update} maxLength={80} placeholder="Serial shown in settings" disabled={loading} autoComplete="off" />
              </label>
              <label>Serial to check for duplicates <span className="rt-deal__optional">(optional)</span>
                <input name="serial_number" value={form.serial_number} onChange={update} maxLength={80} placeholder="Optional inventory serial search" disabled={loading} autoComplete="off" />
              </label>
              <label>Operating system observed
                <select name="operating_system" value={form.operating_system} onChange={update} disabled={loading}>
                  <option value="unknown">Not checked</option>
                  <option value="ios">iOS reported</option>
                  <option value="android">Android reported</option>
                  <option value="other">Other</option>
                </select>
              </label>
              <label>Activation Lock status
                <select name="activation_lock" value={form.activation_lock} onChange={update} disabled={loading}>
                  <option value="unknown">Not checked</option>
                  <option value="yes">Lock reported enabled</option>
                  <option value="no">Lock reported disabled</option>
                </select>
              </label>
              <label>Receipt review
                <select name="receipt_status" value={form.receipt_status} onChange={update} disabled={loading}>
                  <option value="unknown">Not checked</option>
                  <option value="not_provided">Not provided</option>
                  <option value="appears_consistent">Appears consistent (not verified)</option>
                  <option value="suspicious">Suspicious or inconsistent</option>
                </select>
              </label>
              <label>Seller details / ownership
                <select name="seller_id_status" value={form.seller_id_status} onChange={update} disabled={loading}>
                  <option value="unknown">Not checked</option>
                  <option value="consistent">Appears consistent (not verified)</option>
                  <option value="inconsistent">Inconsistent information</option>
                </select>
              </label>
            </div>
          </div>
          {error && <div className="rt-deal__error" role="alert">{error}</div>}
          <button type="submit" className="rt-deal__submit" disabled={loading}>{loading ? 'Checking recorded sales…' : 'Analyse deal →'}</button>
          <p className="rt-deal__footnote">Analysis does not purchase, reserve, sell or register the device.</p>
        </form>

        <aside className="rt-deal__card rt-deal__results" aria-label="Buying analysis" aria-live="polite">
          <div className="rt-deal__section-title"><span className="rt-deal__section-icon">02</span><div><h3>Buying analysis</h3><p>Based only on completed {recordType === 'test' ? 'demo' : 'real'} sales.</p></div></div>
          {!result ? (
            <div className="rt-deal__empty"><div className="rt-deal__empty-icon" aria-hidden="true">⌁</div><h4>Ready when you are</h4><p>Enter the phone details and asking price, then select <strong>Analyse deal</strong>.</p><p>No sample prices or fabricated predictions will appear here.</p></div>
          ) : (
            <div className="rt-deal__analysis">
              <div className={`rt-deal__verdict rt-deal__verdict--${verdict}`}>
                <small>DEAL VERDICT</small>
                <strong>{displayVerdict(verdict)}</strong>
                <span>{hasHighRisk ? 'High-risk warning signs — pause purchase and investigate.' : imeiConcern ? 'IMEI concern — do not proceed before verification.' : !enoughData ? `Only ${comparisonCount} of ${required} required matching completed sales.` : 'Provisional estimate, not a guarantee.'}</span>
              </div>
              <div className="rt-deal__stats">
                <div><small>Historical resale estimate</small><strong>{enoughData ? money(result.estimated_resale_price) : 'Unavailable'}</strong></div>
                <div><small>Maximum buying price</small><strong>{enoughData ? money(result.max_purchase_price) : 'Unavailable'}</strong></div>
                <div><small>Comparable sales</small><strong>{comparisonCount} <span>/ {required} minimum</span></strong></div>
                <div><small>Estimated days to sell</small><strong>Unavailable</strong></div>
                <div><small>Estimated gross profit</small><strong>{enoughData ? money(result.estimated_gross_profit_at_asking_price) : 'Unavailable'}</strong></div>
                <div><small>Data confidence</small><strong>{String(result.data_confidence || 'Not rated').replaceAll('_', ' ')}</strong></div>
              </div>
              {risk ? <section className="rt-risk-results" aria-label="Scam and authenticity risk assessment">
                <h4>Authenticity &amp; scam risk review</h4>
                <strong className={`rt-risk-status rt-risk-status--${risk.status === 'high_risk_flags' ? 'high' : risk.status === 'review_required' ? 'review' : 'unknown'}`}>
                  {risk.status === 'high_risk_flags' ? 'High-risk flags — investigate before buying' : risk.status === 'review_required' ? 'Warning signs — further review required' : 'No reported warning flags — authenticity NOT verified'}
                </strong>
                {Array.isArray(risk.flags) && risk.flags.length > 0 && <ul className="rt-risk-flag-list">
                  {risk.flags.map((flag, index) => <li key={`${flag.code || 'flag'}-${index}`}>
                    <strong>{flag.severity === 'high' ? 'High risk' : 'Review'}: {flag.message}</strong>
                    {flag.action && <p>{flag.action}</p>}
                  </li>)}
                </ul>}
                {Array.isArray(risk.checks) && risk.checks.length > 0 && <div className="rt-risk-details"><strong>Reported checks</strong><ul>{risk.checks.map((check, index) => <li key={index}>{check}</li>)}</ul></div>}
                {Array.isArray(risk.recommended_checks) && risk.recommended_checks.length > 0 && <div className="rt-risk-details"><strong>Still verify independently</strong><ul>{risk.recommended_checks.map((check, index) => <li key={index}>{check}</li>)}</ul></div>}
                <p className="rt-risk-disclaimer">{risk.notice || 'This is only a risk assessment, not proof of authenticity.'}</p>
              </section> : <p className="rt-risk-legacy" role="status">Authenticity risk results are unavailable from this backend version. Price and basic IMEI checks only. Check that Authenticity Risk V1 is installed.</p>}
              <p className="rt-deal__explanation">{result.explanation}</p>
              {warnings.length > 0 && <div className="rt-deal__warnings"><h4>Checks and warnings</h4><ul>{warnings.map((warning, i) => <li key={`${i}-${warning}`}>{warning}</li>)}</ul></div>}
              <div className="rt-deal__disclaimer">IMEI checksum validation is <strong>not</strong> a stolen/lost-device or ownership check. Compare the device condition and ownership documents yourself.</div>
            </div>
          )}
        </aside>
      </div>
    </section>
  )
}
