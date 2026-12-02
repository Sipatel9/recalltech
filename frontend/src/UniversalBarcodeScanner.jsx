import { useEffect, useRef, useState } from 'react'
import { BrowserMultiFormatReader } from '@zxing/browser'
import './UniversalBarcodeScanner.css'
import './RecallTechCatalogLookup.css'

// Use bounded, in-memory image variants to help ZXing with small printed barcodes.
// Never modifies the source photo or uploads it anywhere.
async function scanSmallBarcodes(file) {
  const reader = new BrowserMultiFormatReader()
  async function decode(url) {
    const result = await reader.decodeFromImageUrl(url)
    const value = result.getText()?.trim()
    if (!value) throw new Error('Empty barcode')
    return result
  }

  const originalUrl = URL.createObjectURL(file)
  try {
    // Always try the unchanged file first: fast, and avoids needless reprocessing.
    try { return await decode(originalUrl) } catch (_) { /* Try photo variants. */ }

    const img = new Image()
    await new Promise((resolve, reject) => {
      img.onload = resolve
      img.onerror = () => reject(new Error('Cannot open this photograph'))
      img.src = originalUrl
    })
    const w = img.naturalWidth, h = img.naturalHeight
    if (!w || !h) throw new Error('Empty photograph')
    // Crop zones include the full barcode width where possible; skip huge canvases.
    const regions = [
      [0, 0.10, 1, 0.65],    // box label in upper/middle portion
      [0, 0.34, 1, 0.55],    // barcode row in central portion
      [0, 0.55, 1, 0.45],    // lower portion
      [0, 0, 0.68, 0.80],   // left-side label
      [0.32, 0, 0.68, 0.80] // right-side label
    ]
    // First try clean, enlarged crops, then high-contrast full-width label crops.
    for (let i = 0; i < regions.length + 2; i++) {
      const contrast = i >= regions.length
      const region = regions[contrast ? i - regions.length : i]
      const [rx, ry, rw, rh] = region
      const sw = Math.max(1, Math.floor(w * rw))
      const sh = Math.max(1, Math.floor(h * rh))
      const targetScale = Math.min(2.5, 2200 / sw, 2200 / sh)
      const canvas = document.createElement('canvas')
      canvas.width = Math.max(1, Math.round(sw * targetScale))
      canvas.height = Math.max(1, Math.round(sh * targetScale))
      const ctx = canvas.getContext('2d', { willReadFrequently: contrast })
      if (!ctx) continue
      ctx.imageSmoothingEnabled = true
      ctx.imageSmoothingQuality = 'high'
      ctx.drawImage(img, Math.round(w * rx), Math.round(h * ry), sw, sh, 0, 0, canvas.width, canvas.height)
      if (contrast) {
        const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height)
        const data = pixels.data
        for (let k = 0; k < data.length; k += 4) {
          const gray = 0.299 * data[k] + 0.587 * data[k + 1] + 0.114 * data[k + 2]
          const value = Math.max(0, Math.min(255, (gray - 128) * 1.65 + 128))
          data[k] = data[k + 1] = data[k + 2] = value
        }
        ctx.putImageData(pixels, 0, 0)
      }
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/png'))
      // Release each intermediate image immediately; mobile memory is limited.
      canvas.width = canvas.height = 0
      if (!blob) continue
      const url = URL.createObjectURL(blob)
      try { return await decode(url) }
      catch (_) { /* Continue with the next crop. */ }
      finally { URL.revokeObjectURL(url) }
    }
    throw new Error('No decodable barcode in photo')
  } finally {
    URL.revokeObjectURL(originalUrl)
  }
}

// A barcode is an identifier, NOT proof of authenticity or a product catalogue.
function checkImei(value) {
  if (!/^\d{15}$/.test(value)) return false
  let sum = 0
  for (let i = 0; i < 15; i += 1) {
    let digit = Number(value[i])
    if (i % 2 === 1) { digit *= 2; if (digit > 9) digit -= 9 }
    sum += digit
  }
  return sum % 10 === 0
}

function validProductCode(value) {
  if (!/^(?:\d{8}|\d{12,14})$/.test(value)) return false
  const digits = value.split('').map(Number)
  const check = digits.pop()
  const sum = digits.reverse().reduce((total, d, i) => total + d * (i % 2 === 0 ? 3 : 1), 0)
  return (10 - sum % 10) % 10 === check
}

export default function UniversalBarcodeScanner({ onUseIdentifier, onPhotoForOCR, disabled = false }) {
  const videoRef = useRef(null)
  const controlsRef = useRef(null)
  const readerRef = useRef(null)
  const [active, setActive] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [rawValue, setRawValue] = useState('')
  const [format, setFormat] = useState('')
  const [assignment, setAssignment] = useState('')
  const [hardwareValue, setHardwareValue] = useState('')
  const [catalog, setCatalog] = useState(null)
  const [catalogLoading, setCatalogLoading] = useState(false)
  const [catalogError, setCatalogError] = useState('')
  const [readPrintedLabel, setReadPrintedLabel] = useState(true)
  const [photoResult, setPhotoResult] = useState('')
  const [ocrImeiCandidate, setOcrImeiCandidate] = useState('')

  function stop() {
    controlsRef.current?.stop()
    controlsRef.current = null
    readerRef.current = null
    const stream = videoRef.current?.srcObject
    stream?.getTracks?.().forEach(track => track.stop())
    if (videoRef.current) videoRef.current.srcObject = null
    setActive(false)
  }
  useEffect(() => () => {
    controlsRef.current?.stop()
    videoRef.current?.srcObject?.getTracks?.().forEach(track => track.stop())
  }, [])

  function accept(value, type) {
    const cleaned = String(value ?? '').trim()
    if (!cleaned) return
    stop()
    setCatalog(null)
    setCatalogError('')
    setRawValue(cleaned)
    setFormat(type || 'Unknown / hardware input')
    setAssignment('')
    setError('')
  }

  async function start() {
    if (disabled || active || busy) return
    setError('')
    if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
      setError('Live camera scanning requires HTTPS. On local HTTP, use Take barcode photo or the wired scanner instead.')
      return
    }
    setBusy(true)
    try {
      const reader = new BrowserMultiFormatReader()
      readerRef.current = reader
      const controls = await reader.decodeFromVideoDevice(undefined, videoRef.current, (result) => {
        if (result) accept(result.getText(), String(result.getBarcodeFormat()))
      })
      controlsRef.current = controls
      setActive(true)
    } catch (e) {
      stop()
      setError(`Cannot start barcode camera: ${e.message || 'Unknown error'}`)
    } finally { setBusy(false) }
  }

  async function scanImage(event) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return
    if (!file.type.startsWith('image/')) { setError('Select an image file.'); return }
    if (file.size > 12 * 1024 * 1024) { setError('Choose an image smaller than 12MB.'); return }
    setBusy(true)
    setError('')
    setPhotoResult('')
    setOcrImeiCandidate('')
    // Clear the previous scan so an old IMEI cannot be mistaken for this photo.
    setRawValue('')
    setFormat('')
    setAssignment('')
    setCatalog(null)
    setCatalogError('')
    let barcodeFound = false
    try {
      const result = await scanSmallBarcodes(file)
      accept(result.getText(), String(result.getBarcodeFormat()))
      barcodeFound = true
    } catch (_) {
      // OCR still runs, even if no barcode can be decoded from any crop.
      setError('No supported barcode decoded after trying enhanced image regions. Printed-label OCR may still find details.')
    }

    if (readPrintedLabel && onPhotoForOCR) {
      setPhotoResult('Reading printed box label from the same photo…')
      try {
        const ocr = await onPhotoForOCR(file)
        // OCR is not barcode decoding. Only show an explicitly labelled,
        // checksum-valid IMEI when the barcode itself was NOT decoded.
        if (!barcodeFound && checkImei(String(ocr?.imeiCandidate || ''))) {
          setOcrImeiCandidate(ocr.imeiCandidate)
          setError('Barcode not decoded. A valid IMEI candidate was read from printed text; verify it below.')
          setPhotoResult('Printed-label OCR finished. IMEI candidate needs your confirmation.')
        } else {
          setPhotoResult('Printed-label OCR finished. Review its results below the scanner before saving.')
        }
      } catch (e) {
        setPhotoResult('Printed-label OCR could not finish. You can still use a successfully decoded barcode.')
        console.warn('RecallTech one-photo OCR error:', e)
      }
    } else if (barcodeFound) {
      setPhotoResult('Barcode decoded. Check the printed label before confirming its meaning.')
    }
    setBusy(false)
  }

  const numeric15 = /^\d{15}$/.test(rawValue)
  const imeiCandidate = checkImei(rawValue)
  const eidCandidate = /^\d{32}$/.test(rawValue)
  const isProductCode = ['EAN_13', 'EAN_8', 'UPC_A', 'UPC_E'].some(f => format.includes(f))

  // Product codes only; never send IMEI, EID or serial numbers to public catalogues.
  // Barcode format may be a numeric ZXing enum; validate GTIN check digit.
  const productBarcodeCandidate = validProductCode(rawValue)

  async function lookupBarcode() {
    if (!productBarcodeCandidate || catalogLoading) return
    setCatalogLoading(true)
    setCatalogError('')
    setCatalog(null)
    try {
      const response = await fetch(`/api/catalog/lookup?code=${encodeURIComponent(rawValue)}`, {
        credentials: 'same-origin'
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(data.detail || `Catalogue request failed (${response.status}).`)
      setCatalog(data)
    } catch (e) {
      setCatalogError(e.message || 'Unable to check product catalogue.')
    } finally { setCatalogLoading(false) }
  }

  function applyCatalogMatch() {
    if (catalog?.status !== 'match') return
    onUseIdentifier?.({ field: 'catalog_match', value: {
      barcode: rawValue, brand: catalog.brand, model: catalog.name,
      source: catalog.source, source_url: catalog.source_url
    }, format })
    setCatalog(null)
  }



  function useValue() {
    if (!assignment || !rawValue || disabled) return
    if (assignment === 'imei' && !imeiCandidate) {
      setError('This is not a valid 15-digit IMEI. Please verify the label.')
      return
    }
    onUseIdentifier?.({ field: assignment, value: rawValue, format })
    setRawValue('')
    setFormat('')
    setAssignment('')
  }

  return (
    <section className="rt-ubs" aria-label="Universal barcode scanner">
      <div className="rt-ubs__heading"><div><strong>Universal barcode scanner</strong><p>Scan any product barcode, then verify what it identifies.</p></div><span>1D + 2D</span></div>
      <div className="rt-ubs__actions">
        <button type="button" onClick={active ? stop : start} disabled={disabled || busy}>{active ? 'Stop barcode camera' : 'Scan with live camera'}</button>
        <label className="rt-ubs__file">Take barcode photo / Choose image<input type="file" accept="image/*" capture="environment" onChange={scanImage} disabled={disabled || busy}/></label>
      </div>
      {onPhotoForOCR && <label style={{display:'flex',alignItems:'center',gap:8,margin:'12px 0',fontSize:14}}>
        <input type="checkbox" checked={readPrintedLabel} onChange={e => setReadPrintedLabel(e.target.checked)} disabled={disabled || busy}/>
        Also read model, storage and colour from the same photo (slower on phones)
      </label>}
      <video ref={videoRef} playsInline muted className="rt-ubs__video" style={{ display: active || busy ? 'block' : 'none' }}/>
      {photoResult && <p role="status" style={{color:'#183761'}}>{photoResult}</p>}
      <label className="rt-ubs__wedge">Hardware scanner or manual barcode input
        <div className="rt-ubs__wedge-row"><input type="text" inputMode="text" autoComplete="off" value={hardwareValue} onChange={e => setHardwareValue(e.target.value)} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); accept(hardwareValue, 'Scanner / manual'); setHardwareValue('') } }} placeholder="Click here, scan with Tera, then press Enter" disabled={disabled || busy}/><button type="button" onClick={() => { accept(hardwareValue, 'Scanner / manual'); setHardwareValue('') }} disabled={!hardwareValue.trim() || disabled || busy}>Read code</button></div>
      </label>
      {busy && <p role="status">Reading barcode…</p>}
      {error && <p role="alert" className="rt-ubs__error">{error}</p>}
      {ocrImeiCandidate && <div className="rt-ubs__review" aria-label="IMEI recovered from printed label">
        <strong>IMEI candidate recovered from printed text (not a decoded barcode)</strong>
        <div className="rt-ubs__value">{ocrImeiCandidate}</div>
        <p>The printed label OCR found a 15-digit checksum-valid candidate. Compare every digit with the physical box and the device. A checksum cannot verify authenticity, ownership, or blacklist status.</p>
        <button type="button" disabled={disabled || busy} onClick={() => {
          if (!checkImei(ocrImeiCandidate)) return
          onUseIdentifier?.({ field: 'imei', value: ocrImeiCandidate, format: 'Printed-label OCR — confirmed by user' })
          setOcrImeiCandidate('')
          setPhotoResult('IMEI candidate confirmed from printed text. Check the product form before saving.')
          setError('')
        }}>Use printed IMEI after checking the box</button>
      </div>}
      {rawValue && <div className="rt-ubs__review">
        <strong>Barcode decoded — review before using</strong>
        <div className="rt-ubs__value">{rawValue}</div>
        <p>Format: {format}</p>
        {imeiCandidate && <p>Valid IMEI checksum candidate — this does not prove the phone is genuine or unblocked.</p>}
        {numeric15 && !imeiCandidate && <p className="rt-ubs__error">15 digits found, but IMEI checksum failed.</p>}
        {eidCandidate && <p className="rt-ubs__error">32-digit EID-like value — do not treat it as an IMEI.</p>}
        {isProductCode && <p>Likely a product catalogue code (EAN/UPC). It doesn't reveal a unique device's IMEI or serial.</p>}
        <label>What does the printed label say this barcode identifies?
          <select value={assignment} onChange={e => setAssignment(e.target.value)}>
            <option value="">Choose only after checking the label</option>
            {imeiCandidate && <option value="imei">IMEI (15 digits)</option>}
            <option value="serial_number">Serial number</option>
            <option value="product_code">Product barcode (EAN/UPC/other)</option>
            <option value="other">Other identifier / unknown</option>
          </select>
        </label>
        <button type="button" onClick={useValue} disabled={!assignment || disabled}>Confirm selected identifier</button>
        <small>Confirmation never saves a device. An IMEI checksum, product code or receipt is not authentication.</small>
        {productBarcodeCandidate && <div className="rt-ubs__catalog">
          <strong>Optional public product lookup</strong>
          <p>Search community product databases for a suggested brand and product name. No IMEI or serial is sent.</p>
          <div className="rt-ubs__catalog-actions">
            <button type="button" onClick={lookupBarcode} disabled={catalogLoading || disabled}>
              {catalogLoading ? 'Searching…' : 'Find product details'}
            </button>
          </div>
          {catalogError && <p role="alert">{catalogError}</p>}
          {catalog && <div aria-live="polite">
            {catalog.status === 'match' ? <>
              <p><strong>Suggested:</strong> {[catalog.brand, catalog.name].filter(Boolean).join(' · ')}</p>
              <p><strong>Source:</strong> <a href={catalog.source_url} target="_blank" rel="noreferrer">{catalog.source}</a></p>
              <p className="rt-ubs__catalog-notice">{catalog.notice}</p>
              <div className="rt-ubs__catalog-actions">
                <button type="button" onClick={applyCatalogMatch} disabled={disabled}>Use suggested name and brand</button>
              </div>
            </> : <p>{catalog.notice}</p>}
          </div>}
        </div>}

      </div>}
    </section>
  )
}
