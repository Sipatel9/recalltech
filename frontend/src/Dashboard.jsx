import DevicePhoto from './DevicePhoto'
import './RecallTechDashboard.css'

import UnifiedFinancialOverview from './UnifiedFinancialOverview'
import BusinessAdvisor from './BusinessAdvisor'


// RecallTech dashboard: presentation only. Numbers come from the devices prop.
function Icon({ name, size = 20 }) {
  const common = {
    width: size, height: size, viewBox: '0 0 24 24', fill: 'none',
    stroke: 'currentColor', strokeWidth: 1.8, strokeLinecap: 'round',
    strokeLinejoin: 'round', 'aria-hidden': true
  }
  const shapes = {
    grid: <><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/></>,
    box: <><path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="M3 8v9l9 5 9-5V8"/><path d="M12 13v9"/></>,
    check: <><circle cx="12" cy="12" r="9"/><path d="m8 12 2.5 2.5L16 9"/></>,
    receipt: <><path d="M5 3h14v18l-3-2-4 2-4-2-3 2V3Z"/><path d="M9 8h6M9 12h6"/></>,
    camera: <><path d="M3 8h4l2-3h6l2 3h4v12H3V8Z"/><circle cx="12" cy="13" r="3"/></>,
    mic: <><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M6 11a6 6 0 0 0 12 0M12 17v4M9 21h6"/></>,
    arrow: <><path d="M5 12h14M13 6l6 6-6 6"/></>,
    map: <><path d="M20 10c0 5-8 11-8 11S4 15 4 10a8 8 0 0 1 16 0Z"/><circle cx="12" cy="10" r="2.5"/></>,
    spark: <><path d="m12 3 1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7L12 3ZM19 17l.7 1.3L21 19l-1.3.7L19 21l-.7-1.3L17 19l1.3-.7L19 17Z"/></>
  }
  return <svg {...common}>{shapes[name] || shapes.box}</svg>
}

function Metric({ label, value, note, icon, tone }) {
  return (
    <article className={`rtd-metric rtd-metric--${tone}`}>
      <div className="rtd-metric__top">
        <span className="rtd-metric__label">{label}</span>
        <span className="rtd-metric__icon"><Icon name={icon} size={19}/></span>
      </div>
      <strong className="rtd-metric__value">{value}</strong>
      <span className="rtd-metric__note">{note}</span>
    </article>
  )
}

export default function Dashboard({ devices = [], loading = false, error = '', onNavigate, onRefresh, recordType = 'test' }) {
  const available = devices.filter(device => device.status === 'in_stock')
  const sold = devices.filter(device => device.status === 'sold')
  const reserved = devices.filter(device => device.status === 'reserved')
  const other = devices.length - available.length - sold.length - reserved.length
  const total = devices.length
  const inStockPercent = total ? (available.length / total) * 100 : 0
  const soldPercent = total ? (sold.length / total) * 100 : 0
  const reservedPercent = total ? (reserved.length / total) * 100 : 0

  // The visual uses real status counts, not projected revenue or sales figures.
  const ring = total
    ? `conic-gradient(#2563eb 0 ${inStockPercent}%, #38bda6 ${inStockPercent}% ${inStockPercent + soldPercent}%, #f0b65c ${inStockPercent + soldPercent}% ${inStockPercent + soldPercent + reservedPercent}%, #cbd5e1 ${inStockPercent + soldPercent + reservedPercent}% 100%)`
    : 'conic-gradient(#e7edf5 0 100%)'

  const featured = [...available].sort((a, b) => b.device_id - a.device_id).slice(0, 4)

  return (
    <div className="rtd-dashboard">
      <section className="rtd-hero">
        <div className="rtd-hero__content">
          <span className="rtd-eyebrow"><span className="rtd-live-dot"/> RECALLTECH CONTROL CENTRE</span>
          <h2>Your inventory.<br/><span>All in One Place.</span></h2>
          <p>Track every device, find stock in seconds and keep your electronics business moving.</p>
          <div className="rtd-hero__actions">
            <button type="button" className="rtd-btn rtd-btn--white" onClick={() => onNavigate('add')}>
              <Icon name="camera" size={18}/> Add a device <Icon name="arrow" size={17}/>
            </button>
            <button type="button" className="rtd-btn rtd-btn--ghost" onClick={() => onNavigate('inventory')}>
              Explore inventory <Icon name="arrow" size={17}/>
            </button>
          </div>
        </div>
        <div className="rtd-hero__art" aria-hidden="true">
          <div className="rtd-orbit rtd-orbit--one"/><div className="rtd-orbit rtd-orbit--two"/>
          <div className="rtd-floating rtd-floating--large"><Icon name="box" size={66}/></div>
          <div className="rtd-floating rtd-floating--tiny"><Icon name="check" size={25}/></div>
          <div className="rtd-floating rtd-floating--spark"><Icon name="spark" size={30}/></div>
        </div>
      </section>

      {loading && <p className="rtd-notice" role="status">Loading your inventory…</p>}
      {error && <p className="rtd-notice rtd-notice--error" role="alert">{error}</p>}

      <div className="rtd-section-label"><div><span>OVERVIEW</span><h3>Business at a glance</h3></div><span className="rtd-section-label__hint">Based on registered device statuses</span></div>
      <section className="rtd-metrics" aria-label="Inventory overview">
        <Metric label="Total devices" value={total} note="Registered in RecallTech" icon="grid" tone="blue"/>
        <Metric label="Available stock" value={available.length} note="Ready to sell" icon="box" tone="purple"/>
        <Metric label="Devices sold" value={sold.length} note="Marked as sold" icon="check" tone="green"/>
        <Metric label="Reserved" value={reserved.length} note="Awaiting completion" icon="receipt" tone="amber"/>
      </section>
      <BusinessAdvisor recordType={recordType} refreshToken={devices.length} />
       <UnifiedFinancialOverview recordType={recordType} onRefresh={onRefresh} />

      <div className="rtd-content-grid">
        <section className="rtd-panel rtd-stock-panel">
          <div className="rtd-panel__heading">
            <div><span className="rtd-kicker">YOUR PRODUCTS</span><h3>Available now</h3><p>Devices currently ready for a buyer.</p></div>
            <button type="button" className="rtd-link" onClick={() => onNavigate('inventory')}>View all <Icon name="arrow" size={16}/></button>
          </div>
          {featured.length > 0 ? (
            <div className="rtd-products">
              {featured.map(device => (
                <article className="rtd-product" key={device.device_id}>
                  <div className="rtd-product__media">
                    <DevicePhoto deviceId={device.device_id} size="small"/>
                  </div>
                  <div className="rtd-product__details">
                    <strong>{[device.brand, device.model].filter(Boolean).join(' ')}</strong>
                    <span>{[device.storage_capacity, device.colour].filter(Boolean).join(' · ') || 'Details not recorded'}</span>
                    <small><Icon name="map" size={13}/> {device.storage_name || 'Location not assigned'}</small>
                  </div>
                  <span className="rtd-stock-pill">In stock</span>
                </article>
              ))}
            </div>
          ) : (
            <div className="rtd-empty"><Icon name="box" size={31}/><strong>No available devices yet</strong><p>Newly registered stock will appear here.</p></div>
          )}
        </section>
        <div className="rtd-side-column">
          <section className="rtd-panel rtd-mix-panel">
            <div className="rtd-panel__heading"><div><span className="rtd-kicker">STOCK SNAPSHOT</span><h3>Inventory mix</h3><p>Where your devices stand today.</p></div></div>
            <div className="rtd-ring-wrap">
              <div className="rtd-ring" style={{ background: ring }} role="img" aria-label={`${available.length} in stock, ${sold.length} sold, ${reserved.length} reserved, ${other} other`}>
                <div className="rtd-ring__inner"><strong>{total}</strong><span>devices</span></div>
              </div>
            </div>
            <div className="rtd-legend">
              <div><span className="rtd-legend-dot rtd-legend-dot--stock"/> In stock <strong>{available.length}</strong></div>
              <div><span className="rtd-legend-dot rtd-legend-dot--sold"/> Sold <strong>{sold.length}</strong></div>
              <div><span className="rtd-legend-dot rtd-legend-dot--reserved"/> Reserved <strong>{reserved.length}</strong></div>
              {other > 0 && <div><span className="rtd-legend-dot rtd-legend-dot--other"/> Other <strong>{other}</strong></div>}
            </div>
          </section>
          <section className="rtd-assistant-panel">
            <div className="rtd-assistant-icon"><Icon name="mic" size={23}/></div>
            <div><span className="rtd-kicker">YOUR SMART ASSISTANT</span><h3>Need an answer?</h3><p>Ask RecallTech about stock, buyers, sales or where a phone was last stored.</p></div>
            <button type="button" className="rtd-btn rtd-btn--white rtd-assistant-btn" onClick={() => onNavigate('voice')}>Ask RecallTech <Icon name="arrow" size={17}/></button>
          </section>
        </div>
      </div>
      <section className="rtd-quick">
        <div><span className="rtd-kicker">SHORTCUTS</span><h3>Get things done</h3></div>
        <div className="rtd-quick__actions">
          <button type="button" onClick={() => onNavigate('add')}><span><Icon name="camera"/></span><strong>Scan a device</strong><Icon name="arrow" size={17}/></button>
          <button type="button" onClick={() => onNavigate('sales')}><span><Icon name="receipt"/></span><strong>Record a sale</strong><Icon name="arrow" size={17}/></button>
          <button type="button" onClick={() => onNavigate('inventory')}><span><Icon name="box"/></span><strong>Find inventory</strong><Icon name="arrow" size={17}/></button>
        </div>
      </section>
    </div>
  )
}
