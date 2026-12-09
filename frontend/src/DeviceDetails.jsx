import DevicePhoto from './DevicePhoto'
import MoveDevice from './MoveDevice'
import MovementHistory from './MovementHistory'
import DeviceEditor from './DeviceEditor'
import './RecallTechDeviceDetails.css'

const displayText = (value, fallback = 'Not recorded') => {
  if (value === null || value === undefined || String(value).trim() === '') {
    return fallback
  }
  return String(value).replaceAll('_', ' ')
}

const prettyText = (value, fallback = 'Not recorded') => {
  const text = displayText(value, fallback)
  return text.charAt(0).toUpperCase() + text.slice(1)
}

const money = value => {
  const number = Number(value)
  if (value === null || value === undefined || value === '' || !Number.isFinite(number)) {
    return 'Not recorded'
  }
  return new Intl.NumberFormat('en-GB', { style: 'currency', currency: 'GBP' }).format(number)
}

const saleDate = value => {
  if (!value) return 'Not recorded'
  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Not recorded'
    : date.toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Europe/London' })
}

export default function DeviceDetails({ details, onClose, onMoved, onUpdated, onDeleted, recordType = 'test', historyToken = 0 }) {
  const device = details?.device
  if (!device) return null

  const sales = Array.isArray(details.sales_history) ? details.sales_history : []
  const productName = [device.brand, device.model].filter(Boolean).join(' ') || `Product #${device.device_id}`
  const specs = [
    ['Category', prettyText(device.category)],
    ['Colour', displayText(device.colour)],
    ['Storage capacity', displayText(device.storage_capacity)],
    ['Condition', prettyText(device.device_condition)],
    ['Status', prettyText(device.status)],
    ['Storage location', displayText(device.storage_name, 'Not assigned')],
    ['IMEI', displayText(device.imei)],
    ['Serial number', displayText(device.serial_number)],
    ['Purchase price', money(device.purchase_price)],
    ['Asking price', money(device.asking_price)],
    ...(device.notes ? [['Notes', String(device.notes)]] : [])
  ]

  return (
    <section className="rtd-details" aria-label={`Product details: ${productName}`}>
      <div className="rtd-topbar">
        <div>
          <p className="rtd-eyebrow">PRODUCT PROFILE</p>
          <h2>Product details<span className="rtd-blue-dot">.</span></h2>
          <p className="rtd-subtitle">View specifications, location and recorded activity.</p>
        </div>
        <button type="button" className="rtd-close" onClick={onClose}>
          <span aria-hidden="true">←</span> Back to inventory
        </button>
      </div>

      <div className="rtd-hero">
        <div className="rtd-image-area">
          <div className="rtd-image-glow" aria-hidden="true" />
          <div className="rtd-image-frame">
            <DevicePhoto key={device.device_id} deviceId={device.device_id} size="large" />
          </div>
          <span className="rtd-image-caption">Saved product image</span>
        </div>
        <div className="rtd-hero-content">
          <div className="rtd-hero-badges">
            <span className="rtd-product-id">Product #{device.device_id}</span>
            <span className={`rtd-status rtd-status--${device.status || 'unknown'}`}>
              <span className="rtd-status-dot" /> {prettyText(device.status, 'Unknown status')}
            </span>
          </div>
          <h3>{productName}</h3>
          <p className="rtd-model-description">
            {[device.storage_capacity, device.colour].filter(Boolean).join(' · ') || 'Product specifications'}
          </p>
          <div className="rtd-hero-divider" />
          <div className="rtd-hero-facts">
            <div>
              <span>LAST RECORDED LOCATION</span>
              <strong>⌖ {displayText(device.storage_name, 'Not assigned')}</strong>
            </div>
            <div>
              <span>PRODUCT CONDITION</span>
              <strong>{prettyText(device.device_condition)}</strong>
            </div>
          </div>
          <p className="rtd-location-note">Location is based on the latest saved RecallTech record, not live GPS tracking.</p>
        </div>
      </div>

      <section className="rtd-card rtd-specs" aria-labelledby="rtd-specs-heading">
        <div className="rtd-section-heading">
          <span className="rtd-heading-icon" aria-hidden="true">▦</span>
          <div>
            <h3 id="rtd-specs-heading">Product specifications</h3>
            <p>Details recorded when the product was registered.</p>
          </div>
        </div>
        <div className="rtd-spec-grid">
          {specs.map(([label, value]) => (
            <div key={label} className="rtd-spec">
              <span>{label}</span>
              <strong>{value}</strong>
            </div>
          ))}
        </div>
      </section>

      <DeviceEditor
        device={device}
        recordType={recordType}
        onSaved={onUpdated || onMoved}
        onDeleted={onDeleted}
      />

      <div className="rtd-activity-grid">
        <div className="rtd-card rtd-move-card">
          <MoveDevice device={device} onMoved={onMoved} recordType={recordType} />
          {device.status !== 'in_stock' && (
            <div className="rtd-readonly-location">
              This product is not marked in stock. Its last saved location is {displayText(device.storage_name, 'not assigned')}.
            </div>
          )}
        </div>
        <div className="rtd-card rtd-history-card">
          <MovementHistory deviceId={device.device_id} recordType={recordType} refreshToken={historyToken} />
        </div>
      </div>

      <section className="rtd-card rtd-sales" aria-labelledby="rtd-sales-heading">
        <div className="rtd-section-heading">
          <span className="rtd-heading-icon rtd-heading-icon--mint" aria-hidden="true">£</span>
          <div>
            <h3 id="rtd-sales-heading">Sales history</h3>
            <p>Sales linked to this product in RecallTech.</p>
          </div>
          <span className="rtd-count">{sales.length} {sales.length === 1 ? 'record' : 'records'}</span>
        </div>

        {sales.length === 0 ? (
          <div className="rtd-empty">No sales recorded for this product.</div>
        ) : (
          <div className="rtd-sales-list">
            {sales.map((sale, index) => (
              <article className="rtd-sale-row" key={`${sale.sale_id ?? 'sale'}-${index}`}>
                <div className="rtd-sale-main">
                  <span className="rtd-sale-title">{sale.shop_name || sale.customer_name || 'Buyer not recorded'}</span>
                  <span>{saleDate(sale.sold_at)} · {prettyText(sale.sale_channel, 'Channel not recorded')}</span>
                </div>
                <div className="rtd-sale-amount">
                  <strong>{money(sale.sale_price)}</strong>
                  <span>{prettyText(sale.sale_status, 'Unknown status')}</span>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </section>
  )
}
