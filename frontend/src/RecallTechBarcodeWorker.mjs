// Background thread: read all barcodes without freezing the page.
import { findAllBarcodesInLuminance } from './RecallTechMultiBarcode.mjs'

self.onmessage = event => {
  const { id, lum, width, height } = event.data || {}
  try {
    const barcodes = findAllBarcodesInLuminance(new Uint8ClampedArray(lum), width, height)
    self.postMessage({ id, barcodes })
  } catch (error) {
    self.postMessage({ id, error: String(error?.message || error) })
  }
}
