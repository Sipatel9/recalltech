import { useState } from 'react'
import DevicePhoto from './DevicePhoto'
import './RecordSalePremium.css'
import DemoInvoiceHistory from './DemoInvoiceHistory'
import RealSalesHistory from './RealSalesHistory'

import './RecallTechRecordSaleRefinement.css'


const formatMoney = amount =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP'
  }).format(amount)

const hasSelected = (selected, id) =>
  Object.prototype.hasOwnProperty.call(selected, id)

export default function RecordSale({ devices = [], onSaved, recordType = 'test' }) {
  const [customerName, setCustomerName] = useState('')
  const [customerType, setCustomerType] = useState('shopkeeper')
  const [shopName, setShopName] = useState('')
  const [billingAddress, setBillingAddress] = useState('')
  const [channel, setChannel] = useState('shopkeeper')
  const [selected, setSelected] = useState({})
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [messageType, setMessageType] = useState('')
  const [lastRecordedSaleId, setLastRecordedSaleId] = useState(null)
  const [deviceSearch, setDeviceSearch] = useState('')

  const available = devices.filter(device => device.status === 'in_stock')

  const filteredDevices = available.filter(device => {
    const search = deviceSearch.trim().toLowerCase()
    const searchable = [
      device.device_id,
      device.brand,
      device.model,
      device.colour,
      device.storage_capacity,
      device.storage_name,
      device.category
    ].filter(value => value != null).join(' ').toLowerCase()

    return searchable.includes(search)
  })

  const selectedDevices = available.filter(device =>
    hasSelected(selected, device.device_id)
  )

  const hasInvalidPrice = selectedDevices.some(device => {
    const value = selected[device.device_id]
    return String(value).trim() === '' ||
      !Number.isFinite(Number(value)) || Number(value) < 0
  })

  const total = selectedDevices.reduce((sum, device) => {
    const value = Number(selected[device.device_id])
    return sum + (Number.isFinite(value) && value >= 0 ? value : 0)
  }, 0)

  function toggleDevice(deviceId, checked) {
    setSelected(previous => {
      const updated = { ...previous }
      if (checked) {
        const device = available.find(item => item.device_id === deviceId)
        updated[deviceId] = String(device?.asking_price ?? '')
      } else {
        delete updated[deviceId]
      }
      return updated
    })
  }

  function updatePrice(deviceId, value) {
    setSelected(previous => ({ ...previous, [deviceId]: value }))
  }

  async function submitSale(event) {
    event.preventDefault()
    setMessage('')
    setMessageType('')

    if (!customerName.trim()) {
      setMessage('Please enter the buyer name.')
      setMessageType('error')
      return
    }

    if (selectedDevices.length === 0) {
      setMessage('Please select at least one device.')
      setMessageType('error')
      return
    }

    if (hasInvalidPrice) {
      setMessage('Please enter a valid selling price for every selected device.')
      setMessageType('error')
      return
    }

    const items = selectedDevices.map(device => ({
      device_id: device.device_id,
      sale_price: Number(selected[device.device_id])
    }))

    if (!window.confirm(
      `Confirm sale of ${items.length} device(s) for ${formatMoney(total)}?`
    )) return

    setSaving(true)

    try {
      const response = await fetch('/api/sales', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        
        body: JSON.stringify({
        record_type: recordType,
        customer_name: customerName.trim(),
         customer_type: customerType,
         shop_name: customerType === 'shopkeeper'
          ? shopName.trim() || null
           : null,
         billing_address: recordType === 'real'
         ? billingAddress.trim() || null
         : null,
         sale_channel: channel,
         items
        })
      })

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Unable to record sale.'
        )
      }

      setMessage(`Sale #${data.sale_id} recorded successfully!`)
      setLastRecordedSaleId(data.sale_id)
      setMessageType('success')
      setCustomerName('')
      setShopName('')
      setBillingAddress('')
       setSelected({})
       setDeviceSearch('')
      onSaved?.()
    } catch (error) {
      setMessage(error.message || 'Unable to record sale.')
      setMessageType('error')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="rs-page" aria-label="Record a sale">
      <div className="rs-hero">
        <div className="rs-hero-content">
          <span className="rs-eyebrow"><span className="rs-live-dot" /> SALES DESK</span>
          <h2>Every sale, <span>beautifully recorded.</span></h2>
          <p>Choose your devices, enter buyer details, and keep your inventory up to date.</p>
          <div className="rs-hero-chips">
            <span>✦ Buyer history</span>
            <span>✦ Multiple devices</span>
            <span>✦ Instant stock updates</span>
          </div>
        </div>
        <div className="rs-hero-art" aria-hidden="true">
          <div className="rs-orbit rs-orbit-outer" />
          <div className="rs-orbit rs-orbit-inner" />
          <div className="rs-art-square">£</div>
          <div className="rs-art-check">✓</div>
        </div>
      </div>

      <div className="rs-metrics" aria-label="Current sales selection">
        <div className="rs-metric">
          <div className="rs-metric-icon rs-blue">▦</div>
          <div><span>Devices available</span><strong>{available.length}</strong></div>
        </div>
        <div className="rs-metric">
          <div className="rs-metric-icon rs-purple">◈</div>
          <div><span>Selected to sell</span><strong>{selectedDevices.length}</strong></div>
        </div>
        <div className="rs-metric">
          <div className="rs-metric-icon rs-mint">£</div>
          <div><span>Sale total</span><strong>{formatMoney(total)}</strong></div>
        </div>
      </div>

      <form className="rs-form" onSubmit={submitSale}>
        <div className="rs-layout">
          <div className="rs-column-main">
            <section className="rs-panel" aria-labelledby="rs-buyer-heading">
              <div className="rs-section-heading">
                <div className="rs-step">01</div>
                <div>
                  <h3 id="rs-buyer-heading">Buyer information</h3>
                  <p>Who is purchasing these devices?</p>
                </div>
              </div>
              <div className="rs-form-grid">
                <label className="rs-field">
                  <span>Customer name <span className="rs-required">*</span></span>
                  <input
                    type="text"
                    required
                    value={customerName}
                    onChange={e => setCustomerName(e.target.value)}
                    placeholder="Enter buyer's name"
                    disabled={saving}
                    autoComplete="name"
                  />
                </label>
                <label className="rs-field">
                  <span>Customer type</span>
                  <select
                    value={customerType}
                    onChange={e => {
                      const type = e.target.value
                      setCustomerType(type)
                      setChannel(type === 'shopkeeper' ? 'shopkeeper' : 'facebook')
                    }}
                    disabled={saving}
                  >
                    <option value="shopkeeper">Shopkeeper</option>
                    <option value="individual">Individual buyer</option>
                  </select>
                </label>
                {customerType === 'shopkeeper' && (
                  <label className="rs-field">
                    <span>Shop name <span className="rs-optional">(optional)</span></span>
                    <input
                      value={shopName}
                      onChange={e => setShopName(e.target.value)}
                      placeholder="Enter shop name"
                      disabled={saving}
                    />
                  </label>
                )}
                {recordType === 'real' && (
                <label className="rs-field">
                  <span>
                  Customer Billing Address
                 <span className="rs-optional"> (optional for now)</span>
                 </span>
                 <input
                 type="text"
                 value={billingAddress}
                 onChange={e => setBillingAddress(e.target.value)}
                 placeholder="Street address, town, postcode"
                 autoComplete="street-address"
                 disabled={saving}
                 />
                </label>
                 )}
                  <label className="rs-field">
                  <span>Sales channel</span>
                  <select
                    value={channel}
                    onChange={e => setChannel(e.target.value)}
                    disabled={saving}
                  >
                    <option value="shopkeeper">Shopkeeper</option>
                    <option value="facebook">Facebook</option>
                    <option value="direct">Direct sale</option>
                    <option value="other">Other</option>
                  </select>
                </label>
              </div>
            </section>

            <section className="rs-panel" aria-labelledby="rs-devices-heading">
              <div className="rs-section-heading rs-heading-space">
                <div className="rs-step">02</div>
                <div>
                  <h3 id="rs-devices-heading">Choose your devices</h3>
                  <p>Select one phone or several for a bulk sale.</p>
                </div>
              </div>
              <label className="rs-search-wrap">
                <span className="rs-sr-only">Search available devices</span>
                <span aria-hidden="true">⌕</span>
                <input
                  type="search"
                  value={deviceSearch}
                  onChange={e => setDeviceSearch(e.target.value)}
                  placeholder="Search model, colour, storage, location or ID..."
                  disabled={saving}
                />
              </label>
              <div className="rs-list-meta">
                <span>Showing <strong>{filteredDevices.length}</strong> of {available.length} available devices</span>
                <span>{selectedDevices.length} selected</span>
              </div>

              <div className="rs-device-list">
                {available.length === 0 && (
                  <div className="rs-empty">There are no devices in stock right now.</div>
                )}
                {available.length > 0 && filteredDevices.length === 0 && (
                  <div className="rs-empty">No devices match your search.</div>
                )}
                {filteredDevices.map(device => {
                  const checked = hasSelected(selected, device.device_id)
                  return (
                    <div
                      key={device.device_id}
                      className={`rs-device ${checked ? 'rs-device-selected' : ''}`}
                    >
                      <div className="rs-device-top">
                        <input
                          className="rs-device-checkbox"
                          type="checkbox"
                          id={`rs-device-${device.device_id}`}
                          checked={checked}
                          onChange={e => toggleDevice(device.device_id, e.target.checked)}
                          disabled={saving}
                        />
                        <div className="rs-device-picture">
                          <DevicePhoto deviceId={device.device_id} size="small" />
                        </div>
                        <label className="rs-device-info" htmlFor={`rs-device-${device.device_id}`}>
                          <strong>{device.brand} {device.model}</strong>
                          <span>
                            #{device.device_id}
                            {device.storage_capacity ? ` · ${device.storage_capacity}` : ''}
                            {device.colour ? ` · ${device.colour}` : ''}
                          </span>
                          <span className="rs-device-location">⌖ {device.storage_name || 'Location not assigned'}</span>
                        </label>
                        <div className="rs-device-aside">
                          <span className="rs-stock-badge">● In stock</span>
                          <small>Asking price</small>
                          <strong>{device.asking_price != null ? formatMoney(Number(device.asking_price)) : 'Not set'}</strong>
                        </div>
                      </div>
                      {checked && (
                        <label className="rs-price-field" htmlFor={`rs-price-${device.device_id}`}>
                          <span>Selling price for this device (£)</span>
                          <input
                            id={`rs-price-${device.device_id}`}
                            type="number"
                            min="0"
                            step="0.01"
                            inputMode="decimal"
                            required
                            value={selected[device.device_id]}
                            onChange={e => updatePrice(device.device_id, e.target.value)}
                            placeholder="Enter agreed selling price"
                            disabled={saving}
                          />
                        </label>
                      )}
                    </div>
                  )
                })}
              </div>
            </section>
          </div>

          <aside className="rs-column-aside">
            <section className="rs-summary" aria-labelledby="rs-summary-heading">
              <div className="rs-summary-head">
                <span className="rs-summary-icon">◈</span>
                <div>
                  <h3 id="rs-summary-heading">Sale summary</h3>
                  <p>Review before recording</p>
                </div>
              </div>
              <div className="rs-summary-body">
                {selectedDevices.length === 0 ? (
                  <div className="rs-summary-empty">
                    <span aria-hidden="true">▣</span>
                    <strong>No devices selected yet</strong>
                    <p>Choose a device from the list to start a sale.</p>
                  </div>
                ) : (
                  <div className="rs-summary-items">
                    {selectedDevices.map(device => (
                      <div className="rs-summary-item" key={device.device_id}>
                        <span>{device.brand} {device.model}<small>#{device.device_id}</small></span>
                        <strong>{selected[device.device_id] === '' ? 'Enter price' : formatMoney(Number(selected[device.device_id]) || 0)}</strong>
                      </div>
                    ))}
                  </div>
                )}
                <div className="rs-total-row">
                  <span>Devices</span>
                  <strong>{selectedDevices.length}</strong>
                </div>
                <div className="rs-total-row rs-grand-total">
                  <span>Total sale</span>
                  <strong>{formatMoney(total)}</strong>
                </div>
                <p className="rs-summary-note">This is sales revenue, not profit. The sale is recorded only after you confirm.</p>
                <button
                  type="submit"
                  className="rs-submit"
                  disabled={saving || selectedDevices.length === 0}
                >
                  {saving ? 'Recording sale...' : 'Confirm & record sale'}
                  <span aria-hidden="true">→</span>
                </button>
                {message && (
                  <p className={`rs-message ${messageType === 'success' ? 'rs-message-success' : 'rs-message-error'}`} role="status" aria-live="polite">
                    {message}
                  </p>
                )}
                <p className="rs-secure-note">✓ Connected to RecallTech sales records</p>
              </div>
            </section>
          </aside>
        </div>
      </form>
      {recordType === 'test' && <DemoInvoiceHistory onSalesChanged={onSaved} />}
      {recordType === 'real' && (
  <RealSalesHistory refreshToken={lastRecordedSaleId} onSalesChanged={onSaved} />
)}
    </section>
  )
}
