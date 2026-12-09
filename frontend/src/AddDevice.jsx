
import { useEffect, useState } from 'react'
import { createWorker } from 'tesseract.js'
import { parseBoxLabel, mergeLabelPasses } from './RecallTechLabelParser.mjs'
import { enhancedLabelCanvas } from './RecallTechOCRImage.mjs'
import { extractElectronicsLabelEvidence } from './RecallTechElectronicsLabel.mjs'
import { findAllBarcodesInFile, suggestBarcodeMeanings } from './RecallTechMultiBarcode.mjs'
import BarcodeFindings from './RecallTechBarcodeFindings.jsx'
import CameraCapture from './CameraCapture'
import UniversalBarcodeScanner from './UniversalBarcodeScanner'
import './AddDevice.css'
import './RecallTechAddDevicePremium.css'
import './RecallTechRelease2.css'

const emptyDevice = {
  category: 'phone',
  brand: '',
  model: '',
  colour: '',
  storage_capacity: '',
  imei: '',
  serial_number: '',
  device_condition: 'good',
  purchase_price: '',
  asking_price: '',
  storage_id: '',
  notes: ''
}

function validIMEI(value) {
  if (!/^\d{15}$/.test(value)) return false

  let total = 0

  for (let i = 0; i < 15; i++) {
    let digit = Number(value[i])

    if (i % 2 === 1) {
      digit *= 2
      if (digit > 9) digit -= 9
    }

    total += digit
  }

  return total % 10 === 0
}


export default function AddDevice({ onSaved, recordType = "test" }) {
  const [mode, setMode] = useState('camera')
  const [device, setDevice] = useState(emptyDevice)
  const [storageLocations, setStorageLocations] = useState([])
  const [storageError, setStorageError] = useState('')
  // The form is always visible: scan to fill it, or just type.
  const [showForm, setShowForm] = useState(true)
  const [duplicates, setDuplicates] = useState([])
  const [lastSaved, setLastSaved] = useState(null)
  const [reading, setReading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [recognizedText, setRecognizedText] = useState('')
  const [scanWarnings, setScanWarnings] = useState([])
  const [scanFields, setScanFields] = useState([])
  const [reviewCandidates, setReviewCandidates] = useState({ storage_capacity: [], serial_number: [] })
  // Barcodes read from the Camera Scan photo (IMEI, serial, product code...).
  const [cameraBarcodes, setCameraBarcodes] = useState([])
  const [cameraBarcodesKey, setCameraBarcodesKey] = useState(0)
  const [electronicsEvidence, setElectronicsEvidence] = useState(null)

const [categories, setCategories] = useState([])
const [categoryError, setCategoryError] = useState('')

const [showCategoryCreator, setShowCategoryCreator] = useState(false)
const [newCategoryName, setNewCategoryName] = useState('')
const [creatingCategory, setCreatingCategory] = useState(false)
const [categoryMessage, setCategoryMessage] = useState('')

useEffect(() => {
  const controller = new AbortController()

  async function loadStorageLocations() {
    try {
      const response = await fetch('/api/storage-locations', {
        signal: controller.signal
      })

      if (!response.ok) {
        throw new Error('Unable to load storage locations')
      }

      const data = await response.json()
      setStorageLocations(data.locations || [])
    } catch (error) {
      if (error.name !== 'AbortError') {
        setStorageError('Could not load storage locations.')
      }
    }
  }

  loadStorageLocations()

  return () => controller.abort()
}, [])


useEffect(() => {
  const controller = new AbortController()

  async function loadCategories() {
    try {
      const response = await fetch('/api/product-categories', {
        signal: controller.signal
      })

      if (!response.ok) {
        throw new Error('Unable to load categories')
      }

      const data = await response.json()
      setCategories(data.categories || [])

    } catch (error) {
      if (error.name !== 'AbortError') {
        setCategoryError('Could not load product categories.')
      }
    }
  }

  loadCategories()

  return () => controller.abort()
}, [])


const [devicePhoto, setDevicePhoto] = useState(null)
const [photoPreview, setPhotoPreview] = useState('')

useEffect(() => {
  if (!devicePhoto) {
    setPhotoPreview('')
    return
  }

  const previewUrl = URL.createObjectURL(devicePhoto)
  setPhotoPreview(previewUrl)

  return () => URL.revokeObjectURL(previewUrl)
}, [devicePhoto])

function selectDevicePhoto(event) {
  const file = event.target.files?.[0]

  if (!file) return

  const allowedTypes = [
    'image/jpeg',
    'image/png',
    'image/webp'
  ]

  if (!allowedTypes.includes(file.type)) {
    setMessage('Please choose a JPG, PNG or WebP photo.')
    event.target.value = ''
    return
  }

  if (file.size > 8 * 1024 * 1024) {
    setMessage('The photo must be smaller than 8MB.')
    event.target.value = ''
    return
  }

  setDevicePhoto(file)
  setMessage('')
}


async function createNewCategory() {
  const name = newCategoryName.trim()

  if (name.length < 2) {
    setCategoryError('Enter a category name.')
    return
  }

  setCreatingCategory(true)
  setCategoryError('')
  setCategoryMessage('')

  try {
    const response = await fetch('/api/product-categories', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        category_name: name
      })
    })

    const data = await response.json()

    if (!response.ok) {
      throw new Error(
        typeof data.detail === 'string'
          ? data.detail
          : 'Could not create category'
      )
    }

    setCategories(previous =>
      [...previous, {
        category_id: data.category_id,
        category_key: data.category_key,
        category_name: data.category_name
      }].sort((a, b) =>
        a.category_name.localeCompare(b.category_name)
      )
    )

    // Automatically select the newly created category
    changeCategory(data.category_key)

    setCategoryMessage(
      `${data.category_name} added successfully!`
    )

    setNewCategoryName('')
    setShowCategoryCreator(false)

  } catch (error) {
    setCategoryError(error.message)
  } finally {
    setCreatingCategory(false)
  }
}

    function onBarcodeConfirmed({ field, value, format }) {
    if (field === 'catalog_match') {
      // Optional, unverified community-catalogue suggestion. Never overwrite
      // seller-entered brand/model. Preserve source and barcode in editable Notes.
      const match = value || {}
      setDevice(previous => {
        const entry = `Catalogue suggestion (${match.source || 'public source'}): ${match.barcode || ''} — ${[match.brand, match.model].filter(Boolean).join(' ')}${match.source_url ? ' — ' + match.source_url : ''}`
        return { ...previous,
          brand: previous.brand || match.brand || '',
          model: previous.model || match.model || '',
          notes: previous.notes.includes(entry) ? previous.notes : [previous.notes, entry].filter(Boolean).join('\n')
        }
      })
      setShowForm(true)
      setMessage('Community catalogue suggestion added for review. Verify the exact product and variant before saving.')
      return
    }
    if (field === 'imei' || field === 'serial_number') {
      // A user explicitly identified the printed label. Keep other fields intact.
      setDevice(previous => ({ ...previous, [field]: value }))
      setShowForm(true)
      setMessage(`Barcode confirmed as ${field === 'imei' ? 'IMEI' : 'serial number'}. Verify against the device before saving.`)
    } else if (field === 'product_code') {
      // The current DB schema has no product_code column. Store only after
      // explicit confirmation in editable Notes, not as a model or IMEI.
      setDevice(previous => {
        const entry = `Product barcode (${format}): ${value}`
        return { ...previous, notes: previous.notes.includes(entry) ? previous.notes : [previous.notes, entry].filter(Boolean).join('\n') }
      })
      setShowForm(true)
      setMessage('Product barcode copied into Notes for review. No product details were guessed.')
    } else if (field === 'note') {
      // e.g. "IMEI 2: ..." from a multi-barcode photo - kept as editable text.
      setDevice(previous => ({ ...previous, notes: previous.notes.includes(value) ? previous.notes : [previous.notes, value].filter(Boolean).join('\n') }))
      setShowForm(true)
      setMessage('Added to Notes. Check it against the printed label before saving.')
    } else {
      setMessage('Barcode recognised but its meaning is unknown. Check the product label before using it.')
    }
  }

  // Warn as soon as an IMEI or serial is already recorded (Real or Demo).
  useEffect(() => {
    const imei = device.imei.replace(/\s+/g, '')
    const serial = device.serial_number.replace(/\s+/g, '')
    if (imei.length < 15 && serial.length < 4) {
      setDuplicates([])
      return
    }
    const controller = new AbortController()
    const timer = setTimeout(async () => {
      try {
        const params = new URLSearchParams()
        if (imei.length >= 15) params.set('imei', imei)
        if (serial.length >= 4) params.set('serial', serial)
        const response = await fetch(`/api/devices/lookup?${params}`, { signal: controller.signal })
        if (!response.ok) return
        const data = await response.json()
        setDuplicates(Array.isArray(data.matches) ? data.matches : [])
      } catch {
        /* the check is a convenience; saving still checks on the server */
      }
    }, 350)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [device.imei, device.serial_number])

  // Hardware barcode scanners type the code and press Enter. In the IMEI and
  // serial boxes, Enter moves to the next box instead of saving the form.
  function enterMovesOn(event) {
    if (event.key !== 'Enter') return
    event.preventDefault()
    const fields = Array.from(event.currentTarget.form?.elements || [])
      .filter(el => ['INPUT', 'SELECT', 'TEXTAREA'].includes(el.tagName) && !el.disabled && el.type !== 'file')
    const next = fields[fields.indexOf(event.currentTarget) + 1]
    next?.focus()
  }

  function addAnotherLikeThis() {
    if (!lastSaved) return
    setDevice({ ...lastSaved, imei: '', serial_number: '', notes: '' })
    setDevicePhoto(null)
    setShowForm(true)
    setMessage(`Copied the details of device #${lastSaved.savedId}. Scan or type the new IMEI / serial, check the rest, then save.`)
    setLastSaved(null)
  }

function update(field, value) {
    setDevice(previous => ({
      ...previous,
      [field]: value
    }))
  }

function changeCategory(category) {
  const storageCategories = [
    'phone',
    'tablet',
    'laptop',
    'gaming_console'
  ]

  setDevice(previous => ({
    ...previous,
    category,

    imei:
      category === 'phone'
        ? previous.imei
        : '',

    storage_capacity:
      storageCategories.includes(category)
        ? previous.storage_capacity
        : ''
  }))
}


async function scanPhoto(event) {
  const file = event.target.files?.[0]

  await processPhoto(file)

  event.target.value = ''
}



async function processPhoto(file, options = {}) {
  if (!file) return

  setReading(true)
  setMessage('Reading device label...')
  setReviewCandidates({ storage_capacity: [], serial_number: [] })

  // Camera Scan: read every barcode on the same photo while the text is read
  // (runs in a background worker). The barcode scanner panel already does
  // this itself, so it passes deferImei and is skipped here.
  setCameraBarcodes([])
  const barcodePromise = options.deferImei ? null : findAllBarcodesInFile(file).catch(() => [])
  async function showCameraBarcodes() {
    if (!barcodePromise) return []
    const list = suggestBarcodeMeanings(await barcodePromise)
    setCameraBarcodes(list)
    setCameraBarcodesKey(k => k + 1)
    return list
  }

  let worker = null

  try {
    worker = await createWorker('eng')

    // First read the original image, retaining its full detail.
    const firstRead = await worker.recognize(file)
    const originalText = firstRead.data.text || ''

    // Second pass: contrast-enhanced image makes tiny box-label text easier
    // to recognise. If enhancement fails, the original result still works.
    let enhancedText = ''
    try {
      const canvas = await enhancedLabelCanvas(file)
      if (canvas) {
        await worker.setParameters({ tessedit_pageseg_mode: '6' })
        const secondRead = await worker.recognize(canvas)
        enhancedText = secondRead.data.text || ''
      }
    } catch (enhancementError) {
      // Keep the original scan rather than failing the whole workflow.
      console.warn('RecallTech enhanced OCR was unavailable.')
    }

    if (!originalText.trim() && !enhancedText.trim()) {
      const barcodes = await showCameraBarcodes()
      if (barcodes.length) {
        setMessage(`No readable text, but ${barcodes.length} barcode${barcodes.length === 1 ? '' : 's'} found below. Check them against the label.`)
        setScanWarnings([])
        setScanFields([])
        setShowForm(true)
        return
      }
      setMessage('No readable text found. Photograph the small printed label closely, in good light, and try again.')
      setScanWarnings([])
      setScanFields([])
      return
    }

    // Extract from each OCR pass separately, then reconcile. Never invent
    // numbers, and never auto-fill conflicting IMEI / serial readings.
    const parsed = mergeLabelPasses(
      parseBoxLabel(originalText),
      parseBoxLabel(enhancedText)
    )
    const details = parsed.details
    setReviewCandidates(parsed.reviewCandidates || { storage_capacity: [], serial_number: [] })
    // Additional conservative Apple/electronics OCR review. Suggestions are never
    // applied automatically and cannot overwrite manually entered values.
    const electronic = extractElectronicsLabelEvidence([originalText, enhancedText].join('\n'))
    setElectronicsEvidence(electronic)
    setRecognizedText(
      `Original OCR:\n${originalText}\n\nEnhanced OCR:\n${enhancedText || '(not available)'}`
    )

    const displayedNames = {
      brand: 'brand', model: 'model', colour: 'colour',
      storage_capacity: 'storage', imei: 'IMEI', serial_number: 'serial number'
    }
    const identified = Object.entries(displayedNames)
      .filter(([key]) => Boolean(details[key]))
      .map(([, label]) => label)
    const missing = ['imei', 'serial_number', 'storage_capacity', 'colour']
      .filter(key => !details[key])
      .map(key => displayedNames[key])
    // Barcodes are far more reliable than reading tiny printed digits.
    const barcodes = await showCameraBarcodes()
    const barcodeImei = barcodes.some(b => b.kind === 'imei')
    const barcodeSerial = barcodes.find(b => b.kind === 'serial_number' && b.primary)?.text || ''
    const serialChoices = parsed.reviewCandidates?.serial_number || []
    const barcodeNotes = []
    if (barcodes.length) barcodeNotes.push(`${barcodes.length} barcode${barcodes.length === 1 ? '' : 's'} read from the label — see "barcodes found" below.`)
    if (barcodeSerial && serialChoices.includes(barcodeSerial)) {
      barcodeNotes.push(`The serial barcode confirms ${barcodeSerial} (one of the two text readings).`)
    }
    const stillMissing = missing.filter(label =>
      !(label === 'IMEI' && barcodeImei) && !(label === 'serial number' && barcodeSerial))

    setScanFields(identified)
    setScanWarnings([
      ...parsed.warnings,
      ...barcodeNotes,
      ...(stillMissing.length ? [`Review or manually enter: ${stillMissing.join(', ')}.`] : []),
      'Verify the IMEI, serial number, colour and storage against the actual label before saving.'
    ])

    setDevice(previous => {
      const updated = { ...previous }

      for (const [field, value] of Object.entries(details)) {
        // One-photo barcode workflow must explicitly confirm a printed IMEI.
        if (options.deferImei && field === 'imei') continue
        if (
          value &&
          (!updated[field] ||
           updated[field] === emptyDevice[field])
        ) {
          updated[field] = value
        }
      }

      return updated
    })

    setShowForm(true)

    setMessage(
      identified.length
        ? `Scan completed. Detected: ${identified.join(', ')}. Check every field before saving.`
        : 'Text detected, but details need manual entry. Try a closer photograph of the box label.'
    )
    // Only return a parser-validated IMEI, not an inferred EID/MEID/serial.
    return { imeiCandidate: details.imei || '' }

  } catch (error) {
    console.error('RecallTech OCR error:', error)

    // Text reading failed, but the barcodes may still have been read.
    const barcodes = await showCameraBarcodes().catch(() => [])
    if (barcodes.length) {
      setShowForm(true)
      setMessage(`Text reading failed, but ${barcodes.length} barcode${barcodes.length === 1 ? '' : 's'} found below. Check them against the label.`)
    } else {
      setMessage(
        'Scan failed: ' + (error.message || 'Unknown error')
      )
    }

  } finally {
    if (worker) {
      await worker.terminate()
    }

    setReading(false)
  }
}

  async function saveDevice(event) {
    event.preventDefault()
    setMessage('')

    const imei = device.imei.trim()

    if (imei && !validIMEI(imei)) {
      setMessage('Please check the 15-digit IMEI.')
      return
    }

    if (duplicates.length > 0) {
      setMessage(duplicates.map(match => match.message).join(' ') + ' Check the label before saving.')
      return
    }

    setSaving(true)

    try {
      const response = await fetch('/api/devices', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
         body: JSON.stringify({
         ...device,
         record_type: recordType,
         brand: device.brand.trim(),
         model: device.model.trim(),
          colour: device.colour.trim() || null,
          storage_capacity:
            device.storage_capacity.trim() || null,
          imei: imei || null,
          serial_number:
            device.serial_number.trim() || null,
          purchase_price:
            device.purchase_price === ''
              ? null
              : Number(device.purchase_price),
          asking_price:
            device.asking_price === ''
              ? null
              : Number(device.asking_price),
          storage_id: Number(device.storage_id),
          notes: device.notes.trim() || null
        })
      })

      const data = await response.json()

      if (!response.ok) {
        if (response.status === 409) {
          throw new Error('This IMEI or serial number is already recorded on another device. Search for it in Inventory.')
        }
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not save device. Check the details.')
      }


      // Upload the photograph after saving the device
      let photoUploadFailed = false

      if (devicePhoto) {
        try {
          const formData = new FormData()
          formData.append('file', devicePhoto)

          const imageResponse = await fetch(
            `/api/devices/${data.device_id}/image`,
            {
              method: 'POST',
              body: formData
            }
          )

          if (!imageResponse.ok) {
            throw new Error('Photo upload failed')
          }
        } catch (photoError) {
          console.error(
            'Device photo upload failed:',
            photoError
          )

          photoUploadFailed = true
        }
      }

      // Show the result
      if (photoUploadFailed) {
        setMessage(
          `Device #${data.device_id} saved, but the photo upload failed.`
        )
      } else if (devicePhoto) {
        setMessage(
          `Device #${data.device_id} and photo saved successfully!`
        )
      } else {
        setMessage(
          `Device #${data.device_id} saved successfully!`
        )
      }

      // Reset the form, but remember the details for "Add another like this"
      setLastSaved({ ...device, savedId: data.device_id })
      setDevice(emptyDevice)
      setDevicePhoto(null)
      setShowForm(true)
      setDuplicates([])
      setRecognizedText('')
      setScanWarnings([])
      setScanFields([])
      onSaved?.()

    } catch (error) {
      setMessage(error.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    
<section className="add-device-panel">
  <p className="rt-form-intro">
    Choose how you would like to register your product.
  </p>


      <div className="add-device-tabs">
        <button
          className={mode === 'camera' ? 'active' : ''}
          onClick={() => {
            setMode('camera')
            setShowForm(true)
          }}
        >
          📷 Scan label
        </button>

        <button
          className={mode === 'manual' ? 'active' : ''}
          onClick={() => {
            setMode('manual')
            setShowForm(true)
          }}
        >
          ⌨️ Type details only
        </button>
      </div>

      {mode === 'camera' && (
        <div className="camera-upload">
            <CameraCapture onCapture={processPhoto} disabled={reading} />
          <h3>Scan Device Box Label</h3>
          <p>
            Photograph the small printed box label as closely and sharply as possible.
            Keep the IMEI, serial, colour and storage text in focus.
          </p>

          <input
            type="file"
            accept="image/*"
            capture="environment"
            onChange={scanPhoto}
            disabled={reading}
          />

          {reading && <p>Reading label...</p>}
        </div>
      )}

      <UniversalBarcodeScanner onUseIdentifier={onBarcodeConfirmed} onPhotoForOCR={(file) => processPhoto(file, { deferImei: true })} disabled={reading || saving} />

      {message && <p role="status">{message}</p>}

      {lastSaved && (
        <div className="rt2-ok" role="status">
          Saved device #{lastSaved.savedId}: {[lastSaved.brand, lastSaved.model, lastSaved.storage_capacity, lastSaved.colour].filter(Boolean).join(' ')}.
          <div className="rt2-actions">
            <button type="button" className="rt2-btn rt2-btn--primary" onClick={addAnotherLikeThis}>
              + Add another like this
            </button>
            <button type="button" className="rt2-btn" onClick={() => setLastSaved(null)}>
              Add a different device
            </button>
          </div>
        </div>
      )}

      {mode === 'camera' && cameraBarcodes.length > 0 && (
        <BarcodeFindings key={cameraBarcodesKey} found={cameraBarcodes} onUseIdentifier={onBarcodeConfirmed}
          disabled={saving} title={`Barcodes found on this label (${cameraBarcodes.length}) — check each against the box`} />
      )}

      {mode === 'camera' && scanWarnings.length > 0 && (
        <div className="rt-scanner-review" role="status" style={{
          border: '1px solid #cbdcf4', borderRadius: '12px',
          background: '#f4f8ff', color: '#183761', padding: '14px 18px',
          margin: '12px 0', lineHeight: '1.55'
        }}>
          <strong>OCR review — {scanFields.length} fields detected</strong>
          <ul style={{ margin: '8px 0 0', paddingLeft: '22px' }}>
            {scanWarnings.map((warning, index) => <li key={index}>{warning}</li>)}
          </ul>
        </div>
      )}

      {mode === 'camera' && (reviewCandidates.storage_capacity.length > 0 || reviewCandidates.serial_number.length > 0) && (
        <div className="rt-ocr-review-candidates" style={{border:'1px solid #b9cfee', borderRadius:12, padding:18, margin:'14px 0', background:'#fff'}}>
          <h3 style={{marginTop:0}}>Uncertain label readings — verify before applying</h3>
          <p>These are possible readings, not confirmed specifications. Compare each one with the printed box before selecting it. Nothing is saved automatically.</p>
          {reviewCandidates.storage_capacity.length > 0 && (
            <div style={{marginBottom:14}}>
              <strong>Storage — OCR may have confused GB with numbers</strong>
              <div style={{display:'flex', gap:8, flexWrap:'wrap', marginTop:8}}>
                {reviewCandidates.storage_capacity.map(value => <button key={value} type="button" disabled={saving || Boolean(device.storage_capacity)} onClick={() => {
                  setDevice(previous => previous.storage_capacity ? previous : {...previous, storage_capacity:value})
                  setMessage('Possible storage selected. Verify against the printed label before saving.')
                }}>Use {value} after checking label</button>)}
              </div>
            </div>
          )}
          {reviewCandidates.serial_number.length > 0 && (
            <div>
              <strong>Serial — the two OCR passes disagree</strong>
              <p>Check every character on the box. Particularly check 5/S, 0/O, 1/I and 8/B.</p>
              <div style={{display:'flex', gap:8, flexWrap:'wrap'}}>
                {reviewCandidates.serial_number.map(value => <button key={value} type="button" disabled={saving || Boolean(device.serial_number)} onClick={() => {
                  setDevice(previous => previous.serial_number ? previous : {...previous, serial_number:value})
                  setMessage('Serial candidate selected. Verify every character against the label before saving.')
                }}>Use serial: {value}</button>)}
              </div>
            </div>
          )}
          <p style={{fontSize:13}}>If neither candidate matches the box, enter the correct value manually in Review Product Details.</p>
        </div>
      )}

      {mode === 'camera' && electronicsEvidence && (
        <div className="rt-electronics-review" style={{border:'1px solid #b9cfee',borderRadius:12,padding:18,margin:'16px 0',background:'#f5f9ff'}}>
          <h3 style={{marginTop:0}}>Electronics box label — review suggestions</h3>
          <p>Only text detected on the photographed label is suggested. Check every value against the physical box. Existing entries will not be replaced.</p>
          {Object.entries(electronicsEvidence.fields).length ? (
            <>
              <ul>
                {Object.entries(electronicsEvidence.fields).map(([field,value]) => (
                  <li key={field}><strong>{field.replaceAll('_',' ')}:</strong> {field === 'imei' ? `•••• ${value.slice(-4)} (checksum passed)` : value}</li>
                ))}
              </ul>
              <button type="button" onClick={() => {
                setDevice(previous => {
                  const next = {...previous}
                  Object.entries(electronicsEvidence.fields).forEach(([key,value]) => { if (!next[key] || next[key] === emptyDevice[key]) next[key] = value })
                  return next
                })
                setShowForm(true)
                setMessage('Electronics suggestions copied into empty fields only. Verify every value before saving.')
              }}>Apply suggestions to empty fields</button>
            </>
          ) : <p>No reliable electronics details detected in this photo.</p>}
          {electronicsEvidence.warnings.map((warning,index) => <p key={index} style={{color:'#925300'}}>{warning}</p>)}
          <p style={{fontSize:13}}>An IMEI checksum is not an authenticity or blacklist check. No IMEI or serial was sent to an external catalogue.</p>
        </div>
      )}

      {showForm && (
        <form onSubmit={saveDevice} className="device-form">
          <h3>Review Product Details</h3>


<label>
  Product Category

  <select
    value={device.category}
    onChange={e => changeCategory(e.target.value)}
    disabled={categories.length === 0}
    required
  >
    {categories.length === 0 && (
      <option value="">
        Loading categories...
      </option>
    )}

    {categories.map(category => (
      <option
        key={category.category_id}
        value={category.category_key}
      >
        {category.category_name}
      </option>
    ))}
  </select>
</label>

<div className="rt-category-creator">
  <button
    type="button"
    className="rt-add-category-button"
    onClick={() =>
      setShowCategoryCreator(previous => !previous)
    }
  >
    + Create New Category
  </button>

  {showCategoryCreator && (
    <div className="rt-category-form">
      <label htmlFor="new-category-name">
        New Category Name
      </label>

      <input
        id="new-category-name"
        type="text"
        placeholder="e.g. Smart Home Devices"
        value={newCategoryName}
        onChange={event =>
          setNewCategoryName(event.target.value)
        }
        onKeyDown={event => {
          if (event.key === 'Enter') {
            event.preventDefault()
            if (!creatingCategory) {
              createNewCategory()
            }
          }
        }}
      />

      <button
        type="button"
        onClick={createNewCategory}
        disabled={creatingCategory || !newCategoryName.trim()}
      >
        {creatingCategory
          ? 'Adding...'
          : 'Save Category'}
      </button>
    </div>
  )}

  {categoryMessage && (
    <p role="status" className="rt-category-success">
      {categoryMessage}
    </p>
  )}
</div>

{categoryError && (
  <p role="alert" className="error">
    {categoryError}
  </p>
)}



{[
  ['brand', 'Brand', true],
  ['model', 'Model / Product Name', true],
  ['colour', 'Colour', false],

  ...(
    ['phone', 'tablet', 'laptop', 'gaming_console']
      .includes(device.category)
      ? [['storage_capacity', 'Storage Capacity', false]]
      : []
  ),

  ...(
    device.category === 'phone'
      ? [['imei', 'IMEI', false]]
      : []
  ),

  [
    'serial_number',
    'Serial Number (Optional)',
    false
  ]
].map(([field, label, required]) => (

            <label key={field}>
              {label}
              <input
                value={device[field]}
                onChange={e => update(field, e.target.value)}
                required={required}
                placeholder={field === 'imei' ? '15 digits - scan or type' : label}
                autoComplete="off"
                inputMode={field === 'imei' ? 'numeric' : undefined}
                onKeyDown={field === 'imei' || field === 'serial_number' ? enterMovesOn : undefined}
              />
            </label>
          ))}

          <label>
            Condition
            <select
              value={device.device_condition}
              onChange={e =>
                update('device_condition', e.target.value)
              }
            >
              <option value="new">New</option>
              <option value="like_new">Like New</option>
              <option value="good">Good</option>
              <option value="fair">Fair</option>
              <option value="poor">Poor</option>
            </select>
          </label>

          <label>
            Purchase Price (£)
            <input
              type="number"
              min="0"
              step="0.01"
              value={device.purchase_price}
              onChange={e =>
                update('purchase_price', e.target.value)
              }
            />
          </label>

          <label>
            Asking Price (£)
            <input
              type="number"
              min="0"
              step="0.01"
              value={device.asking_price}
              onChange={e =>
                update('asking_price', e.target.value)
              }
            />
          </label>

          
            
           
          

<div className="rt-storage-field">
  <label htmlFor="rt-storage-location">
    Storage Location
  </label>

  <select
    id="rt-storage-location"
    value={device.storage_id}
    onChange={e =>
      update('storage_id', e.target.value)
    }
    required
  >
    <option value="">Select storage location</option>

    {storageLocations.map(location => (
      <option
        key={location.storage_id}
        value={location.storage_id}
      >
        {location.storage_name}
      </option>
    ))}
  </select>

  {storageError && (
    <p role="alert" className="error">
      {storageError}
    </p>
  )}
</div>

<label>
  Notes
  <textarea
    value={device.notes}
    onChange={e =>
      update('notes', e.target.value)
    }
    rows="3"
    placeholder="Additional product information..."
  />
</label>

                    {storageError && (
                    <p role="alert">{storageError}</p>
                     )}
            

<div className="rt-photo-upload-section">
  <h3>📸 Product Photograph</h3>

  <p>
    Add a clear photo of the actual product.
    This photograph will appear in RecallTech
    after the product is saved.
  </p>

  <label htmlFor="device-photo-upload">
    Choose Product Photo (Optional)
  </label>


<input
  id="device-photo-upload"
  type="file"
  accept="image/*"
  disabled={saving}
  onChange={(event) => {
    const file = event.target.files?.[0]

    if (file) {
      selectDevicePhoto(event)
    }
  }}
/>

  {photoPreview && (
    <div className="rt-photo-preview">
      <img
        src={photoPreview}
        alt="Selected device preview"
      />

      <button
        type="button"
        onClick={() => setDevicePhoto(null)}
        disabled={saving}
      >
        Remove Photo
      </button>
    </div>
  )}

  <p className="form-note">
    Use a photo without visible IMEI or serial
    number labels. Maximum size: 8MB.
     </p>
      </div>
      {duplicates.length > 0 && (
        <p className="rt2-warning" role="alert">
          ⚠ {duplicates.map(match => match.message).join(' ')}
        </p>
      )}

      <div className="rt2-card" aria-label="Check before saving">
        <strong>Check before saving</strong>
        <p className="rt2-muted">
          {[device.brand, device.model].filter(Boolean).join(' ') || 'Brand and model not entered'}
          {device.storage_capacity ? ` · ${device.storage_capacity}` : ''}
          {device.colour ? ` · ${device.colour}` : ''}
        </p>
        <p className="rt2-muted">
          IMEI: {device.imei.trim() || 'none'} · Serial: {device.serial_number.trim() || 'none'}
        </p>
        <p className="rt2-muted">
          Location: {storageLocations.find(l => String(l.storage_id) === String(device.storage_id))?.storage_name || 'not chosen'}
          {' · '}Paid: {device.purchase_price === '' ? 'not entered' : `£${device.purchase_price}`}
          {' · '}Asking: {device.asking_price === '' ? 'not entered' : `£${device.asking_price}`}
        </p>
      </div>

      <button type="submit" disabled={saving || duplicates.length > 0}>
            {saving ? 'Saving...' : 'Confirm & Save Product'}
          </button>
        </form>
      )}

      {recognizedText && mode === 'camera' && (
        <details className="recognized-text">
          <summary>View text recognised from photo</summary>
          <pre>{recognizedText}</pre>
        </details>
      )}
    </section>
  )

}
