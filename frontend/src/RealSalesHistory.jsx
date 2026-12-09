
import { useEffect, useState } from 'react'
import './DemoInvoiceHistory.css'
import SaleActions from './SaleActions'


const money = value =>
  new Intl.NumberFormat('en-GB', {
    style: 'currency',
    currency: 'GBP'
  }).format(Number(value) || 0)

function dateLabel(value) {
  if (!value) return 'Date not recorded'

  const date = new Date(value)
  return Number.isNaN(date.getTime())
    ? 'Date not recorded'
    : new Intl.DateTimeFormat('en-GB', {
        day: 'numeric',
        month: 'short',
        year: 'numeric'
      }).format(date)
}

export default function RealSalesHistory({ refreshToken, onSalesChanged }) {
  const [sales, setSales] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [downloadingId, setDownloadingId] = useState(null)
  const [issuingId, setIssuingId] = useState(null)
  const [invoiceError, setInvoiceError] = useState('')
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function loadSales() {
      setLoading(true)
      setError('')

      try {
        const response = await fetch(
          '/api/invoices/real-sales',
          { signal: controller.signal }
        )

        const data = await response.json()

        if (!response.ok) {
          throw new Error(
            data.detail || 'Unable to load real sales.'
          )
        }

        setSales(Array.isArray(data.sales) ? data.sales : [])
      } catch (err) {
        if (err.name !== 'AbortError') {
          setError(err.message || 'Unable to load sales.')
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }

    loadSales()

    return () => controller.abort()
  },  [reload, refreshToken])
  

async function issueInvoice(sale) {
  const saleId = sale.sale_id
  setInvoiceError('')

  if (!sale.billing_address?.trim()) {
    setInvoiceError(
      `Sale #${saleId} has no billing address. ` +
      'Customer details must be completed before issuing an invoice.'
    )
    return
  }

  const confirmed = window.confirm(
    `REVIEW INVOICE - SALE #${saleId}\n\n` +
    `Customer: ${sale.customer_name}\n` +
    `Billing address: ${sale.billing_address}\n` +
    `Devices: ${sale.device_names || 'Not specified'}\n` +
    `Total: ${money(sale.total_amount)}\n\n` +
    'Please verify the customer details, seller information, ' +
    'prices and applicable VAT treatment.\n\n' +
    'Issue this permanent invoice?'
  )

  if (!confirmed) return

  setIssuingId(saleId)

  try {
    const response = await fetch(
      `/api/invoices/real-sales/${saleId}/issue`,
      { method: 'POST' }
    )

    const data = await response.json()

    if (!response.ok) {
      throw new Error(
        typeof data.detail === 'string'
          ? data.detail
          : 'Unable to issue invoice.'
      )
    }

    setReload(value => value + 1)

  } catch (error) {
    setInvoiceError(
      error.message || 'Invoice issuance failed.'
    )
  } finally {
    setIssuingId(null)
  }
}


  
async function downloadInvoice(sale) {
  const saleId = sale.sale_id
  setInvoiceError('')
  setDownloadingId(saleId)

  try {
    const response = await fetch(
      `/api/invoices/real-sales/${saleId}/pdf`
    )

    if (!response.ok) {
      let message = 'Unable to download invoice.'

      try {
        const data = await response.json()
        if (typeof data.detail === 'string') {
          message = data.detail
        }
      } catch {
        message = `Invoice request failed (${response.status}).`
      }

      throw new Error(message)
    }

    const contentType = response.headers.get('content-type') || ''

    if (!contentType.includes('application/pdf')) {
      throw new Error('The server did not return a PDF.')
    }

    const blob = await response.blob()
    const url = URL.createObjectURL(blob)

    const link = document.createElement('a')
    link.href = url
    link.download = `${sale.invoice_number}.pdf`

    document.body.appendChild(link)
    link.click()
    link.remove()

    setTimeout(() => URL.revokeObjectURL(url), 1000)

  } catch (error) {
    setInvoiceError(error.message || 'Invoice download failed.')
  } finally {
    setDownloadingId(null)
  }
}

  return (
    <section className="rsih" aria-labelledby="real-sales-title">
      <div className="rsih-heading">
        <div>
          <span className="rsih-eyebrow">
            REAL BUSINESS
          </span>

          <h3 id="real-sales-title">
            Sales History & Invoices
          </h3>

          <p>
            Review completed sales, customers,
            devices and transaction amounts.
          </p>
        </div>

        <button
          type="button"
          className="rsih-refresh"
          disabled={loading}
          onClick={() => setReload(value => value + 1)}
        >
          Refresh sales
        </button>
      </div>

      {error && (
        <p className="rsih-error" role="alert">
          {error}
        </p>
      )}
      
    {invoiceError && (
     <p className="rsih-error" role="alert">
    {invoiceError}
     </p>
    )}

    {notice && (
      <p className="rt2-ok" role="status">{notice}</p>
    )}


      {loading && (
        <p className="rsih-state">
          Loading real business sales...
        </p>
      )}

      {!loading && !error && sales.length === 0 && (
        <p className="rsih-state">
          No real sales recorded yet.
          Completed customer sales will appear here.
        </p>
      )}

      {!loading && !error && sales.length > 0 && (
        <div style={{ display: 'grid', gap: '14px' }}>
          {sales.map(sale => (
            <article
              key={sale.sale_id}
              style={{
                border: '1px solid #dce6f4',
                borderRadius: '14px',
                padding: '18px',
                background: '#ffffff'
              }}
            >
              <div style={{
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                gap: '12px',
                flexWrap: 'wrap'
              }}>
                <div>
                  <strong>
                    Sale #{sale.sale_id}
                  </strong>

                  <p style={{ margin: '5px 0', color: '#667892' }}>
                    {dateLabel(sale.sold_at)}
                  </p>
                </div>

                <strong style={{
                  color: '#142b4b',
                  fontSize: '20px'
                }}>
                  {money(sale.total_amount)}
                </strong>
              </div>

              <p>
                <strong>Customer:</strong>{' '}
                {sale.customer_name}
              </p>
              <p>
              <strong>Billing address:</strong>{' '}
              {sale.billing_address || 'Not provided'}
                </p>
               {sale.shop_name && (
                <p>
                  <strong>Shop:</strong>{' '}
                  {sale.shop_name}
                </p>
              )}

              <p>
                <strong>Devices:</strong>{' '}
                {sale.device_names || 'Not specified'}
              </p>

              <p>
                <strong>Quantity:</strong>{' '}
                {sale.device_count}
              </p>

              <p>
                <strong>Sales channel:</strong>{' '}
                {sale.sale_channel}
              </p>
              
<div style={{
  marginTop: '14px',
  marginBottom: '14px'
}}>
  <p>
    <strong>Invoice status:</strong>{' '}
    {sale.invoice_status === 'issued'
      ? 'Issued'
      : sale.invoice_status === 'void'
        ? 'Voided'
        : 'Not issued'}
         </p>
         {sale.invoice_number && (
         <p>
         <strong>Invoice number:</strong>{' '}
         {sale.invoice_number}
         </p>
         )}
        {sale.invoice_issued_at && (
         <p>
        <strong>Issued on:</strong>{' '}
        {dateLabel(sale.invoice_issued_at)}
         </p>
         )}
          </div>
         {sale.invoice_status === 'issued' ? (
              <button
              type="button"
              className="rsih-download"
              disabled={downloadingId !== null || issuingId !== null}
              onClick={() => downloadInvoice(sale)}
               >
              {downloadingId === sale.sale_id
              ? 'Preparing invoice...'
              : `Download ${sale.invoice_number || 'Invoice'} PDF`}
              </button>
             ) : sale.invoice_status === 'void' ? (
              <p className="rsih-error">
               This invoice has been voided.
               </p>
              ) : (
             <button
              type="button"
              className="rsih-download"
              disabled={issuingId !== null || downloadingId !== null}
              onClick={() => issueInvoice(sale)}
              >
            {issuingId === sale.sale_id
            ? 'Issuing invoice...'
             : 'Issue Invoice'}
             </button>
      )}
              <SaleActions
                sale={sale}
                recordType="real"
                onChanged={message => {
                  setNotice(message)
                  setReload(value => value + 1)
                  onSalesChanged?.()
                }}
              />
       </article>
          ))}
        </div>
        )}
       </section>
    )
}
