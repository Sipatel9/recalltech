/**
 * RecallTech: read EVERY barcode on a photographed box label (in the browser).
 *
 * Phone boxes carry several barcodes: product code (EAN), IMEI 1, IMEI 2,
 * serial number, sometimes an EID. ZXing reads one barcode per image, so the
 * photo is scanned in overlapping horizontal strips; each strip usually holds
 * one barcode row. Nothing is uploaded; nothing is saved automatically.
 */
import {
  BarcodeFormat,
  BinaryBitmap,
  DecodeHintType,
  DataMatrixReader,
  HybridBinarizer,
  MultiFormatOneDReader,
  QRCodeReader,
  RGBLuminanceSource,
} from '@zxing/library'

const LINEAR_FORMATS = [
  BarcodeFormat.EAN_13, BarcodeFormat.EAN_8, BarcodeFormat.UPC_A, BarcodeFormat.UPC_E,
  BarcodeFormat.CODE_128, BarcodeFormat.CODE_39, BarcodeFormat.CODE_93, BarcodeFormat.ITF,
  BarcodeFormat.CODABAR,
]

function makeReaders() {
  const hints = new Map()
  hints.set(DecodeHintType.TRY_HARDER, true)
  hints.set(DecodeHintType.POSSIBLE_FORMATS, LINEAR_FORMATS)
  // Using the 1D reader directly keeps "not found" quiet (no console noise)
  // and is much faster for strips; 2D codes are tried on the whole photo.
  return { linear: new MultiFormatOneDReader(hints), hints, twoD: [new QRCodeReader(), new DataMatrixReader()] }
}

/** RGBA pixels -> one grey byte per pixel. */
export function toLuminance(rgba, width, height) {
  const out = new Uint8ClampedArray(width * height)
  for (let i = 0, p = 0; p < out.length; i += 4, p += 1) {
    out[p] = (rgba[i] * 299 + rgba[i + 1] * 587 + rgba[i + 2] * 114) / 1000
  }
  return out
}

/** Crop rows [y0, y0+h) and resize to (tw x th) with bilinear filtering. */
function cropResize(lum, width, height, x0, y0, w, h, tw, th) {
  const out = new Uint8ClampedArray(tw * th)
  const sx = w / tw
  const sy = h / th
  for (let y = 0; y < th; y += 1) {
    const fy = y0 + (y + 0.5) * sy - 0.5
    const yA = Math.max(0, Math.min(height - 1, Math.floor(fy)))
    const yB = Math.min(height - 1, yA + 1)
    const wy = Math.max(0, Math.min(1, fy - yA))
    for (let x = 0; x < tw; x += 1) {
      const fx = x0 + (x + 0.5) * sx - 0.5
      const xA = Math.max(0, Math.min(width - 1, Math.floor(fx)))
      const xB = Math.min(width - 1, xA + 1)
      const wx = Math.max(0, Math.min(1, fx - xA))
      const top = lum[yA * width + xA] * (1 - wx) + lum[yA * width + xB] * wx
      const bottom = lum[yB * width + xA] * (1 - wx) + lum[yB * width + xB] * wx
      out[y * tw + x] = top * (1 - wy) + bottom * wy
    }
  }
  return out
}

function rotate90(lum, width, height) {
  const out = new Uint8ClampedArray(width * height)
  for (let y = 0; y < height; y += 1) {
    for (let x = 0; x < width; x += 1) {
      out[x * height + (height - 1 - y)] = lum[y * width + x]
    }
  }
  return out
}

function tryDecode(reader, lum, w, h, hints) {
  try {
    const bitmap = new BinaryBitmap(new HybridBinarizer(new RGBLuminanceSource(lum, w, h)))
    const result = reader.decode(bitmap, hints)
    const text = String(result.getText() || '').trim()
    return text ? { text, format: BarcodeFormat[result.getBarcodeFormat()] || String(result.getBarcodeFormat()) } : null
  } catch (_) {
    return null
  } finally {
    reader.reset?.()
  }
}

/**
 * Find all barcodes in a greyscale image. Returns [{ text, format, position }]
 * ordered top-to-bottom (position 0..1), duplicates removed.
 */
export function findAllBarcodesInLuminance(lum, width, height, { maxWidth = 1800 } = {}) {
  const { linear, hints, twoD } = makeReaders()
  const found = new Map()
  const add = (hit, position) => {
    if (!hit) return
    const existing = found.get(hit.text)
    const sightings = (existing?.sightings || 0) + 1
    const best = !existing || position < existing.position ? position : existing.position
    found.set(hit.text, { ...hit, position: best, sightings })
  }

  // 1) Whole image: linear barcodes plus 2D codes (QR / Data Matrix).
  add(tryDecode(linear, lum, width, height, hints), 0.5)
  for (const reader of twoD) add(tryDecode(reader, lum, width, height, hints), 0.5)

  // 2) Overlapping horizontal strips at two heights. Each strip is read
  //    whole, then as left and right halves, because phone boxes often print
  //    two barcodes side by side (e.g. IMEI 1 and IMEI 2 on one row).
  const columns = [[0, 1], [0, 0.58], [0.42, 0.58]]
  for (const fraction of [0.12, 0.22]) {
    const stripH = Math.max(24, Math.round(height * fraction))
    const step = Math.max(8, Math.round(stripH / 2))
    for (let y = 0; y < height; y += step) {
      const h = Math.min(stripH, height - y)
      if (h < 16) break
      for (const [cx, cw] of columns) {
        const x0 = Math.round(width * cx)
        const w = Math.round(width * cw)
        const scale = Math.max(1, Math.min(2.5, maxWidth / w))
        const tw = Math.round(w * scale)
        const th = Math.max(16, Math.round(h * scale))
        add(tryDecode(linear, cropResize(lum, width, height, x0, y, w, h, tw, th), tw, th, hints),
          (y + h / 2) / height + cx * 0.001)
      }
      if (y + h >= height) break
    }
  }

  // 3) Sideways labels: one rotated pass.
  add(tryDecode(linear, rotate90(lum, width, height), height, width, hints), 0.5)

  // A blurry photo can occasionally produce a wrong reading of ANY barcode
  // type (seen in testing even with Code 128). Real barcodes are read in
  // several overlapping strips; a one-off reading is discarded. 2D codes are
  // only tried once on the whole photo and carry strong error correction.
  const twoDFormats = new Set(['QR_CODE', 'DATA_MATRIX'])
  return [...found.values()]
    .filter(hit => twoDFormats.has(hit.format) || hit.sightings >= 2)
    .sort((a, b) => a.position - b.position)
    .map(({ sightings, ...hit }) => hit)
}

// -----------------------------------
// What does each barcode probably mean?
// -----------------------------------

export function isValidImei(value) {
  if (!/^\d{15}$/.test(value)) return false
  let sum = 0
  for (let i = 0; i < 15; i += 1) {
    let digit = Number(value[i])
    if (i % 2 === 1) { digit *= 2; if (digit > 9) digit -= 9 }
    sum += digit
  }
  return sum % 10 === 0
}

export function isValidProductCode(value) {
  if (!/^(?:\d{8}|\d{12,14})$/.test(value)) return false
  const digits = value.split('').map(Number)
  const check = digits.pop()
  const sum = digits.reverse().reduce((total, d, i) => total + d * (i % 2 === 0 ? 3 : 1), 0)
  return (10 - (sum % 10)) % 10 === check
}

/** Suggested meaning only - the person confirms against the printed label. */
export function classifyBarcode(text) {
  const value = String(text || '').trim()
  if (isValidImei(value)) return 'imei'
  if (/^\d{32}$/.test(value) || /^89\d{30}$/.test(value)) return 'eid'
  if (isValidProductCode(value)) return 'product_code'
  // Device serials are upper-case letters and digits (no lower case).
  if (/^(?=.*[A-Z])(?=.*\d)[A-Z0-9]{8,18}$/.test(value)) return 'serial_number'
  return 'other'
}

/**
 * Turn decoded barcodes into labelled suggestions:
 * IMEI 1 / IMEI 2 (top to bottom), serial number, product code, EID (ignored).
 */
export function suggestBarcodeMeanings(barcodes) {
  let imeiCount = 0
  let serialCount = 0
  return barcodes.map(b => {
    const kind = classifyBarcode(b.text)
    let label = 'Unknown identifier'
    if (kind === 'imei') { imeiCount += 1; label = imeiCount === 1 ? 'IMEI 1' : `IMEI ${imeiCount}` }
    else if (kind === 'serial_number') { serialCount += 1; label = serialCount === 1 ? 'Serial number' : 'Possible serial number' }
    else if (kind === 'product_code') label = 'Product barcode (EAN/UPC)'
    else if (kind === 'eid') label = 'EID (SIM chip ID) - not needed'
    return { ...b, kind, label, primary: (kind === 'imei' && imeiCount === 1) || (kind === 'serial_number' && serialCount === 1) }
  })
}

/** Browser helper: read all barcodes from an image File. */
export async function findAllBarcodesInFile(file, { maxSide = 2400 } = {}) {
  const url = URL.createObjectURL(file)
  try {
    const img = new Image()
    await new Promise((resolve, reject) => {
      img.onload = resolve
      img.onerror = () => reject(new Error('Cannot open this photograph'))
      img.src = url
    })
    return await findAllBarcodesInDrawable(img, img.naturalWidth, img.naturalHeight, { maxSide })
  } finally {
    URL.revokeObjectURL(url)
  }
}

/** Browser helper: read all barcodes from a video frame (live camera snapshot). */
export function findAllBarcodesInVideoFrame(video, { maxSide = 2400 } = {}) {
  if (!video?.videoWidth || !video?.videoHeight) return Promise.resolve([])
  return findAllBarcodesInDrawable(video, video.videoWidth, video.videoHeight, { maxSide })
}

async function findAllBarcodesInDrawable(source, sourceWidth, sourceHeight, { maxSide = 2400 } = {}) {
  {
    const ratio = Math.min(1, maxSide / Math.max(sourceWidth, sourceHeight))
    const w = Math.max(1, Math.round(sourceWidth * ratio))
    const h = Math.max(1, Math.round(sourceHeight * ratio))
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(source, 0, 0, w, h)
    const lum = toLuminance(ctx.getImageData(0, 0, w, h).data, w, h)
    canvas.width = canvas.height = 0
    // Prefer a background worker so the page never freezes; fall back to
    // reading here if workers are unavailable.
    try {
      return await readInWorker(lum, w, h)
    } catch (_) {
      await new Promise(resolve => setTimeout(resolve, 30))
      return findAllBarcodesInLuminance(lum, w, h)
    }
  }
}


function readInWorker(lum, width, height) {
  return new Promise((resolve, reject) => {
    let worker
    try {
      worker = new Worker(new URL('./RecallTechBarcodeWorker.mjs', import.meta.url), { type: 'module' })
    } catch (error) {
      reject(error)
      return
    }
    const timer = setTimeout(() => { worker.terminate(); reject(new Error('Barcode reading timed out')) }, 45000)
    worker.onmessage = event => {
      clearTimeout(timer)
      worker.terminate()
      if (event.data?.error) reject(new Error(event.data.error))
      else resolve(event.data?.barcodes || [])
    }
    worker.onerror = error => { clearTimeout(timer); worker.terminate(); reject(error) }
    worker.postMessage({ id: 1, lum: lum.buffer, width, height }, [lum.buffer])
  })
}
