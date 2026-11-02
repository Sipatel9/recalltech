
import { useEffect, useState } from 'react'
import { createWorker } from 'tesseract.js'
import CameraCapture from './CameraCapture'
import './AddDevice.css'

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


function readLabel(text) {
  // Recognise Apple and Samsung models
  const modelMatch = text.match(
    /\b(iPhone\s*\d+\s*(?:Pro Max|Pro|Plus|mini)?|iPad\s*(?:Air|Pro|mini)?\s*\d*|Galaxy\s*[SAZ]\s*\d+)\b/i
  )

  const model = modelMatch?.[0]?.trim() || ''

  // Recognise storage capacity

const capacityMatch = text.match(
  /\b(64|128|256|512)\s*(GB|G8|G6)\b|\b(1|2|4)\s*(TB|T8)\b/i
)

let detectedStorage = ''

if (capacityMatch) {
  detectedStorage = capacityMatch[0]
    .replace(/\s+/g, '')
    .replace(/G[86]$/i, 'GB')
    .replace(/T8$/i, 'TB')
    .toUpperCase()
}


  // Recognise device colour

const colourMatch = text.match(
  /\b(Desert Titanium|Natural Titanium|White Titanium|Black Titanium|Blue Titanium|Space Black|Space Grey|Space Gray|Midnight|Starlight|Black|Blue|White|Silver|Gold|Pink|Green|Purple)\b/i
)

// Correct common OCR spelling mistakes
let detectedColour = colourMatch?.[0] || ''

if (!detectedColour && /Desert\s+Tit[a-z]{3,}/i.test(text)) {
  detectedColour = 'Desert Titanium'
}

if (!detectedColour && /Natural\s+Tit[a-z]{3,}/i.test(text)) {
  detectedColour = 'Natural Titanium'
}


  // Extract labelled IMEI1 and IMEI2 separately
  function labelledIMEI(label) {
    const match = text.match(
      new RegExp(label + '\\s*[:#-]?\\s*(\\d{15})', 'i')
    )

    return match && validIMEI(match[1])
      ? match[1]
      : ''
  }

  const imei1 = labelledIMEI('IMEI1') ||
    labelledIMEI('IMEI/MEID') ||
    labelledIMEI('IMEI(?![12])')

  const imei2 = labelledIMEI('IMEI2')

  // Extract a serial number when clearly labelled
  const serialMatch = text.match(
    /Serial\s*(?:No\.?|Number|#)?\s*[:#-]?\s*([A-Z0-9]{8,20})/i
  )

  let brand = ''
  let category = 'phone'

  if (/iPhone|iPad/i.test(model)) {
    brand = 'Apple'
  }

  if (/Galaxy/i.test(model)) {
    brand = 'Samsung'
  }

  if (/iPad/i.test(model)) {
    category = 'tablet'
  }

  return {
    category,
    brand,
    model,
    colour: detectedColour,
    storage_capacity: detectedStorage,
    imei: imei1 || imei2,
    serial_number: serialMatch?.[1] || ''
  }
}



export default function AddDevice({ onSaved }) {
  const [mode, setMode] = useState('camera')
  const [device, setDevice] = useState(emptyDevice)
  const [showForm, setShowForm] = useState(false)
  const [reading, setReading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [recognizedText, setRecognizedText] = useState('')

const [categories, setCategories] = useState([])
const [categoryError, setCategoryError] = useState('')

const [showCategoryCreator, setShowCategoryCreator] = useState(false)
const [newCategoryName, setNewCategoryName] = useState('')
const [creatingCategory, setCreatingCategory] = useState(false)
const [categoryMessage, setCategoryMessage] = useState('')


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



async function processPhoto(file) {
  if (!file) return

  setReading(true)
  setMessage('Reading device label...')

  let worker = null

  try {
    worker = await createWorker('eng')

    const result = await worker.recognize(file)
    const text = result.data.text || ''

    if (!text.trim()) {
      setMessage('No readable text found. Try a clearer photo.')
      return
    }

    setRecognizedText(text)

    const details = readLabel(text)

    setDevice(previous => {
      const updated = { ...previous }

      for (const [field, value] of Object.entries(details)) {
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
      'Scan completed! Review the device details.'
    )

  } catch (error) {
    console.error('RecallTech OCR error:', error)

    setMessage(
      'Scan failed: ' + (error.message || 'Unknown error')
    )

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

    setSaving(true)

    try {
      const response = await fetch('/api/devices', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify({
          ...device,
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
          storage_id: 1,
          notes: device.notes.trim() || null
        })
      })

      const data = await response.json()

      if (!response.ok) {
        if (response.status === 409) {
          throw new Error('This IMEI or serial number already exists.')
        }
        throw new Error('Could not save device. Check the details.')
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

      // Reset the form
      setDevice(emptyDevice)
      setDevicePhoto(null)
      setShowForm(false)
      setRecognizedText('')
      onSaved?.()

    } catch (error) {
      setMessage(error.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="add-device-panel">
      <h2>Add New Product</h2>
      <p>Scan a product label or enter its details manually.</p>

      <div className="add-device-tabs">
        <button
          className={mode === 'camera' ? 'active' : ''}
          onClick={() => {
            setMode('camera')
            setShowForm(false)
          }}
        >
          📷 Camera Scan
        </button>

        <button
          className={mode === 'manual' ? 'active' : ''}
          onClick={() => {
            setMode('manual')
            setShowForm(true)
          }}
        >
          ⌨️ Manual Entry
        </button>
      </div>

      {mode === 'camera' && (
        <div className="camera-upload">
            <CameraCapture onCapture={processPhoto} disabled={reading} />
          <h3>Scan Device Box Label</h3>
          <p>
            Take a clear photo showing the model,
            IMEI and serial-number information.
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

      {message && <p role="status">{message}</p>}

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
        placeholder="e.g. Bicycles"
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
    device.category === 'bicycle'
      ? 'Frame Number / Serial Number'
      : 'Serial Number (Optional)',
    false
  ]
].map(([field, label, required]) => (

            <label key={field}>
              {label}
              <input
                value={device[field]}
                onChange={e => update(field, e.target.value)}
                required={required}
                placeholder={label}
                autoComplete="off"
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

          <label>
            Notes
            <textarea
              value={device.notes}
              onChange={e => update('notes', e.target.value)}
              rows="3"
            />
          </label>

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
      alert('Photo selected: ' + file.name)
      selectDevicePhoto(event)
    } else {
      alert('No photo selected')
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
      <button type="submit" disabled={saving}>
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
