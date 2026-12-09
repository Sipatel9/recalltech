import { useState } from 'react'
import './RecallTechRelease2.css'

// Edit a sale's buyer details / channel / prices (before an invoice is issued),
// or cancel the sale: its devices go back in stock and any invoice is voided.

const CHANNELS = [
  ['shopkeeper', 'Shopkeeper'],
  ['direct', 'Direct'],
  ['facebook', 'Facebook'],
  ['other', 'Other']
]

export default function SaleActions({ sale, recordType = 'real', onChanged }) {
  const [editing, setEditing] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [form, setForm] = useState(null)

  const invoiced = sale.invoice_status === 'issued'

  function startEdit() {
    setError('')
    setForm({
      customer_name: sale.customer_name === 'Buyer not recorded' ? '' : (sale.customer_name || ''),
      shop_name: sale.shop_name || '',
      billing_address: sale.billing_address || '',
      sale_channel: sale.sale_channel || 'direct'
    })
    setEditing(true)
  }

  // Only send what was actually changed, so nothing is blanked by accident.
  function changedFields() {
    const original = {
      customer_name: sale.customer_name === 'Buyer not recorded' ? '' : (sale.customer_name || ''),
      shop_name: sale.shop_name || '',
      billing_address: sale.billing_address || '',
      sale_channel: sale.sale_channel || 'direct'
    }
    const body = { record_type: recordType }
    for (const key of Object.keys(form)) {
      if (form[key].trim() !== original[key].trim()) body[key] = form[key].trim()
    }
    return body
  }

  async function saveEdit(event) {
    event.preventDefault()
    if (!form.customer_name.trim()) {
      setError("The buyer's name can't be empty.")
      return
    }
    setBusy(true)
    setError('')
    try {
      const response = await fetch(`/api/sales/${sale.sale_id}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(changedFields())
      })
      const data = await response.json()
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not save the sale.')
      setEditing(false)
      onChanged?.(data.changed?.length ? `Sale #${sale.sale_id} updated.` : 'Nothing changed.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  async function cancelSale() {
    setError('')
    const reason = window.prompt(
      `Cancel sale #${sale.sale_id}?\n\n` +
      'The devices go back in stock' + (invoiced ? ` and invoice ${sale.invoice_number} will be voided` : '') + '.\n' +
      'The sale is kept in the records as cancelled.\n\n' +
      'Reason (optional), then press OK to cancel the sale:',
      ''
    )
    if (reason === null) return
    setBusy(true)
    try {
      const response = await fetch(`/api/sales/${sale.sale_id}/cancel`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ record_type: recordType, reason: reason.trim() || null })
      })
      const data = await response.json()
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not cancel the sale.')
      onChanged?.(data.message)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="rt2-sale-actions">
      {error && <p className="rt2-error" role="alert">{error}</p>}

      {editing && form ? (
        <form className="rt2-form" onSubmit={saveEdit}>
          <div className="rt2-grid">
            <label>Buyer name<input value={form.customer_name} onChange={e => setForm({ ...form, customer_name: e.target.value })} /></label>
            <label>Shop name<input value={form.shop_name} onChange={e => setForm({ ...form, shop_name: e.target.value })} /></label>
            <label>Sales channel
              <select value={form.sale_channel} onChange={e => setForm({ ...form, sale_channel: e.target.value })}>
                {CHANNELS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </label>
            <label className="rt2-wide">Billing address (needed for an invoice)
              <textarea rows={2} value={form.billing_address} onChange={e => setForm({ ...form, billing_address: e.target.value })} />
            </label>
          </div>
          <div className="rt2-actions">
            <button type="submit" className="rt2-btn rt2-btn--primary" disabled={busy}>{busy ? 'Saving…' : 'Save sale'}</button>
            <button type="button" className="rt2-btn" disabled={busy} onClick={() => setEditing(false)}>Close</button>
          </div>
        </form>
      ) : (
        <div className="rt2-actions">
          {!invoiced && (
            <button type="button" className="rt2-btn" disabled={busy} onClick={startEdit}>Edit sale</button>
          )}
          <button type="button" className="rt2-btn rt2-btn--danger" disabled={busy} onClick={cancelSale}>
            {busy ? 'Working…' : 'Cancel sale'}
          </button>
        </div>
      )}
    </div>
  )
}
