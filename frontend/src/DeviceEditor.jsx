import { useEffect, useState } from 'react'
import './RecallTechRelease2.css'

// Edit a device's details, reserve it, or delete it if it was added by mistake.
// Every change is written to the device history by the server.

const CONDITIONS = [
  ['new', 'New'],
  ['like_new', 'Like new'],
  ['good', 'Good'],
  ['fair', 'Fair'],
  ['poor', 'Poor']
]

const asText = value => (value === null || value === undefined ? '' : String(value))

function formFrom(device) {
  return {
    category: asText(device.category),
    brand: asText(device.brand),
    model: asText(device.model),
    colour: asText(device.colour),
    storage_capacity: asText(device.storage_capacity),
    imei: asText(device.imei),
    serial_number: asText(device.serial_number),
    device_condition: asText(device.device_condition) || 'good',
    purchase_price: device.purchase_price === null || device.purchase_price === undefined ? '' : String(Number(device.purchase_price)),
    asking_price: device.asking_price === null || device.asking_price === undefined ? '' : String(Number(device.asking_price)),
    storage_id: asText(device.storage_id),
    notes: asText(device.notes),
    status: asText(device.status)
  }
}

export default function DeviceEditor({ device, recordType = 'test', onSaved, onDeleted }) {
  const [open, setOpen] = useState(false)
  const [form, setForm] = useState(() => formFrom(device))
  const [locations, setLocations] = useState([])
  const [categories, setCategories] = useState([])
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [duplicate, setDuplicate] = useState('')

  useEffect(() => {
    setForm(formFrom(device))
  }, [device])

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    Promise.all([
      fetch('/api/storage-locations', { signal: controller.signal }).then(r => (r.ok ? r.json() : { locations: [] })),
      fetch('/api/product-categories', { signal: controller.signal }).then(r => (r.ok ? r.json() : { categories: [] }))
    ])
      .then(([loc, cat]) => {
        setLocations(loc.locations || [])
        setCategories(cat.categories || [])
      })
      .catch(() => {})
    return () => controller.abort()
  }, [open])

  // Warn straight away if the IMEI or serial already belongs to another device.
  useEffect(() => {
    if (!open) return
    const imei = form.imei.replace(/\s+/g, '')
    const serial = form.serial_number.replace(/\s+/g, '')
    if ((imei.length < 15) && serial.length < 4) {
      setDuplicate('')
      return
    }
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams({ exclude_id: String(device.device_id) })
        if (imei.length >= 15) params.set('imei', imei)
        if (serial.length >= 4) params.set('serial', serial)
        const response = await fetch(`/api/devices/lookup?${params}`, { signal: controller.signal })
        const data = await response.json()
        setDuplicate((data.matches || []).map(m => m.message).join(' '))
      } catch {
        /* ignore */
      }
    }, 400)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [open, form.imei, form.serial_number, device.device_id])

  const isSold = device.status === 'sold'

  function update(field, value) {
    setForm(current => ({ ...current, [field]: value }))
  }

  async function save(event) {
    event.preventDefault()
    setError('')
    setMessage('')
    const original = formFrom(device)
    const body = { record_type: recordType, clear: [] }
    const nullable = ['colour', 'storage_capacity', 'imei', 'serial_number', 'purchase_price', 'asking_price', 'storage_id', 'notes']

    for (const field of Object.keys(form)) {
      if (field === 'status' && isSold) continue
      const value = form[field].trim()
      if (value === original[field].trim()) continue
      if (value === '') {
        if (nullable.includes(field)) body.clear.push(field)
        else {
          setError('Brand, model and category cannot be empty.')
          return
        }
        continue
      }
      if (field === 'purchase_price' || field === 'asking_price') {
        const number = Number(value)
        if (!Number.isFinite(number) || number < 0) {
          setError('Prices must be numbers like 450 or 449.99.')
          return
        }
        body[field] = number
      } else if (field === 'storage_id') {
        body[field] = Number(value)
      } else {
        body[field] = value
      }
    }

    if (Object.keys(body).length === 2 && body.clear.length === 0) {
      setMessage('Nothing changed.')
      return
    }

    setSaving(true)
    try {
      const response = await fetch(`/api/devices/${device.device_id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      })
      const data = await response.json()
      if (!response.ok) {
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not save the changes.')
      }
      setMessage(data.changes?.length ? `Saved: ${data.changes.join(', ')}.` : 'Nothing changed.')
      setOpen(false)
      onSaved?.()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  async function remove() {
    setError('')
    const name = [device.brand, device.model].filter(Boolean).join(' ')
    const confirmed = window.confirm(
      `Delete ${name} (device #${device.device_id})?\n\n` +
      'Only do this if it was added by mistake. Its history and photo are removed too. This cannot be undone.'
    )
    if (!confirmed) return
    setSaving(true)
    try {
      const response = await fetch(
        `/api/devices/${device.device_id}?record_type=${encodeURIComponent(recordType)}`,
        { method: 'DELETE' }
      )
      const data = await response.json()
      if (!response.ok) {
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not delete the device.')
      }
      onDeleted?.(data.message)
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="rt2-card" aria-label="Edit device">
      <div className="rt2-card-head">
        <div>
          <h3>✎ Fix or update this device</h3>
          <p className="rt2-muted">Change the price, location, IMEI, condition or any detail. Every change is kept in the history.</p>
        </div>
        {!open && (
          <button type="button" className="rt2-btn" onClick={() => { setOpen(true); setMessage('') }}>
            Edit details
          </button>
        )}
      </div>

      {message && <p className="rt2-ok" role="status">{message}</p>}
      {error && <p className="rt2-error" role="alert">{error}</p>}

      {open && (
        <form className="rt2-form" onSubmit={save}>
          <div className="rt2-grid">
            <label>Brand<input value={form.brand} onChange={e => update('brand', e.target.value)} required /></label>
            <label>Model<input value={form.model} onChange={e => update('model', e.target.value)} required /></label>
            <label>Category
              <select value={form.category} onChange={e => update('category', e.target.value)}>
                {categories.length === 0 && <option value={form.category}>{form.category}</option>}
                {categories.map(c => <option key={c.category_key} value={c.category_key}>{c.category_name}</option>)}
              </select>
            </label>
            <label>Colour<input value={form.colour} onChange={e => update('colour', e.target.value)} /></label>
            <label>Storage<input value={form.storage_capacity} onChange={e => update('storage_capacity', e.target.value)} placeholder="e.g. 128GB" /></label>
            <label>Condition
              <select value={form.device_condition} onChange={e => update('device_condition', e.target.value)}>
                {CONDITIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label>IMEI<input value={form.imei} inputMode="numeric" onChange={e => update('imei', e.target.value)} placeholder="15 digits" /></label>
            <label>Serial number<input value={form.serial_number} onChange={e => update('serial_number', e.target.value)} /></label>
            <label>Purchase price (£)<input value={form.purchase_price} inputMode="decimal" onChange={e => update('purchase_price', e.target.value)} /></label>
            <label>Asking price (£)<input value={form.asking_price} inputMode="decimal" onChange={e => update('asking_price', e.target.value)} /></label>
            <label>Location
              <select value={form.storage_id} onChange={e => update('storage_id', e.target.value)}>
                <option value="">Not assigned</option>
                {locations.map(l => <option key={l.storage_id} value={String(l.storage_id)}>{l.storage_name}</option>)}
              </select>
            </label>
            {!isSold && (
              <label>Status
                <select value={form.status} onChange={e => update('status', e.target.value)}>
                  <option value="in_stock">In stock</option>
                  <option value="reserved">Reserved for a customer</option>
                  <option value="in_transit">In transit</option>
                </select>
              </label>
            )}
            <label className="rt2-wide">Notes<textarea rows={2} value={form.notes} onChange={e => update('notes', e.target.value)} /></label>
          </div>

          {duplicate && <p className="rt2-warning" role="alert">⚠ {duplicate}</p>}
          {isSold && (
            <p className="rt2-muted">This device is sold. To put it back in stock, cancel its sale in Record Sale → Sales History.</p>
          )}

          <div className="rt2-actions">
            <button type="submit" className="rt2-btn rt2-btn--primary" disabled={saving}>
              {saving ? 'Saving…' : 'Save changes'}
            </button>
            <button type="button" className="rt2-btn" disabled={saving} onClick={() => { setOpen(false); setForm(formFrom(device)); setError('') }}>
              Cancel
            </button>
            {!isSold && (
              <button type="button" className="rt2-btn rt2-btn--danger" disabled={saving} onClick={remove}>
                Delete device
              </button>
            )}
          </div>
        </form>
      )}
    </section>
  )
}
