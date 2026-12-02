/**
 * Improve legibility of tiny dark text on white device-box labels.
 * Runs in the browser; does not upload the label or change business records.
 */
export async function enhancedLabelCanvas(file) {
  if (!file) return null
  let bitmap = null
  let image = null
  let url = null
  try {
    if (typeof createImageBitmap === 'function') {
      bitmap = await createImageBitmap(file)
      image = bitmap
    } else {
      url = URL.createObjectURL(file)
      image = new Image()
      await new Promise((resolve, reject) => {
        image.onload = resolve
        image.onerror = reject
        image.src = url
      })
    }
    const sourceWidth = image.width || image.naturalWidth
    const sourceHeight = image.height || image.naturalHeight
    if (!sourceWidth || !sourceHeight) return null
    // Upscale small photos; never stretch so far that a phone runs out of memory.
    const scale = Math.min(2.3, 3200 / Math.max(sourceWidth, sourceHeight))
    const targetScale = Math.max(0.55, scale)
    const canvas = document.createElement('canvas')
    canvas.width = Math.max(1, Math.round(sourceWidth * targetScale))
    canvas.height = Math.max(1, Math.round(sourceHeight * targetScale))
    const ctx = canvas.getContext('2d', { willReadFrequently: true })
    if (!ctx) return null
    ctx.imageSmoothingEnabled = true
    ctx.imageSmoothingQuality = 'high'
    ctx.drawImage(image, 0, 0, canvas.width, canvas.height)
    const pixels = ctx.getImageData(0, 0, canvas.width, canvas.height)
    for (let i = 0; i < pixels.data.length; i += 4) {
      const gray = pixels.data[i] * 0.299 + pixels.data[i + 1] * 0.587 + pixels.data[i + 2] * 0.114
      // Avoid binary thresholding: it can erase thin IMEI numerals.
      const enhanced = Math.max(0, Math.min(255, (gray - 125) * 1.55 + 135))
      pixels.data[i] = enhanced
      pixels.data[i + 1] = enhanced
      pixels.data[i + 2] = enhanced
      pixels.data[i + 3] = 255
    }
    ctx.putImageData(pixels, 0, 0)
    return canvas
  } finally {
    bitmap?.close?.()
    if (url) URL.revokeObjectURL(url)
  }
}
