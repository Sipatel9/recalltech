import { useState } from 'react'

/**
 * List of barcodes read from one box label, each with a suggested meaning
 * (IMEI 1, IMEI 2, serial, product code, EID). Nothing is used until the
 * person clicks, after checking the printed label.
 */
export default function BarcodeFindings({ found, onUseIdentifier, onFindProduct, disabled = false, title }) {
  const [usedValues, setUsedValues] = useState([])
  if (!found?.length) return null

  function use(field, barcode, noteText) {
    if (disabled) return
    onUseIdentifier?.({ field, value: noteText || barcode.text, format: barcode.format })
    setUsedValues(previous => [...new Set([...previous, barcode.text])])
  }

  function useSuggested() {
    let imeiNumber = 0
    for (const b of found) {
      if (usedValues.includes(b.text)) continue
      if (b.kind === 'imei') {
        imeiNumber += 1
        if (imeiNumber === 1) use('imei', b)
        else use('note', b, `IMEI ${imeiNumber}: ${b.text}`)
      } else if (b.kind === 'serial_number' && b.primary) use('serial_number', b)
      else if (b.kind === 'product_code') use('product_code', b)
    }
  }

  const canUseSuggested = found.some(b => b.primary && !usedValues.includes(b.text))

  return (
    <div className="rt-ubs__review" aria-label="Barcodes found on the label">
      <strong>{title || `${found.length} barcode${found.length === 1 ? '' : 's'} found — check each against the printed label`}</strong>
      <ul className="rt-ubs__multi">
        {found.map(b => {
          const used = usedValues.includes(b.text)
          return <li key={b.text} className={used ? 'is-used' : ''}>
            <span className="rt-ubs__multi-label">{b.label}</span>
            <span className="rt-ubs__value">{b.text}</span>
            <span className="rt-ubs__multi-actions">
              {used ? <em>✓ Added</em> : <>
                {b.kind === 'imei' && <button type="button" onClick={() => use('imei', b)} disabled={disabled}>Use as IMEI</button>}
                {b.kind === 'imei' && <button type="button" onClick={() => use('note', b, `${b.label}: ${b.text}`)} disabled={disabled}>Add to notes</button>}
                {b.kind === 'serial_number' && <button type="button" onClick={() => use('serial_number', b)} disabled={disabled}>Use as serial</button>}
                {b.kind === 'product_code' && <button type="button" onClick={() => use('product_code', b)} disabled={disabled}>Add to notes</button>}
                {b.kind === 'product_code' && onFindProduct && <button type="button" onClick={() => onFindProduct(b)} disabled={disabled}>Find product details</button>}
                {b.kind === 'other' && <button type="button" onClick={() => use('note', b, `Barcode: ${b.text}`)} disabled={disabled}>Add to notes</button>}
              </>}
            </span>
          </li>
        })}
      </ul>
      {canUseSuggested &&
        <button type="button" className="rt-ubs__use-all" onClick={useSuggested} disabled={disabled}>Use IMEI 1 and serial number (after checking the box)</button>}
      <small>Suggestions come from the barcode type and checksums. An IMEI checksum does not prove a phone is genuine or unblocked.</small>
    </div>
  )
}
