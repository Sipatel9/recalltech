import { useEffect, useRef, useState } from 'react'
import './RecallTechCameraCapture.css'

// Capture is deliberately separate from OCR and saving.
// AddDevice.jsx still receives a File through onCapture(file).
export default function CameraCapture({ onCapture, disabled }) {
  const videoRef = useRef(null)
  const streamRef = useRef(null)
  const previewRef = useRef(null)
  const dragStartRef = useRef(null)

  const [cameraOpen, setCameraOpen] = useState(false)
  const [capturing, setCapturing] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [photo, setPhoto] = useState(null)
  const [previewUrl, setPreviewUrl] = useState('')
  const [crop, setCrop] = useState(null)
  const [zoom, setZoom] = useState(null)
  const [zoomValue, setZoomValue] = useState(1)
  const [cameraSize, setCameraSize] = useState('')
  const [photoSize, setPhotoSize] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    if (!photo) {
      setPreviewUrl('')
      return
    }
    const objectUrl = URL.createObjectURL(photo)
    setPreviewUrl(objectUrl)
    return () => URL.revokeObjectURL(objectUrl)
  }, [photo])

  useEffect(() => {
    return () => {
      streamRef.current?.getTracks().forEach(track => track.stop())
      streamRef.current = null
    }
  }, [])

  function stopCamera() {
    const stream = streamRef.current
    streamRef.current = null
    if (stream) stream.getTracks().forEach(track => track.stop())
    if (videoRef.current) videoRef.current.srcObject = null
    setCameraOpen(false)
    setZoom(null)
  }

  async function openCamera() {
    if (disabled || capturing || submitting) return
    setError('')
    setPhoto(null)
    setCrop(null)
    setPhotoSize('')
    setCameraSize('')
    setZoom(null)
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Camera access is unavailable. Try the Choose File option below.')
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1920 },
          height: { ideal: 1080 }
        },
        audio: false
      })
      streamRef.current = stream
      const video = videoRef.current
      if (!video) throw new Error('Camera preview is unavailable.')
      video.srcObject = stream
      await video.play()
      setCameraSize(`${video.videoWidth} × ${video.videoHeight}`)
      setCameraOpen(true)

      const track = stream.getVideoTracks()[0]
      if (track?.getCapabilities) {
        const capabilities = track.getCapabilities()
        if (capabilities.focusMode?.includes?.('continuous')) {
          try {
            await track.applyConstraints({ advanced: [{ focusMode: 'continuous' }] })
          } catch (_) {
            // Focusing is not user-controllable on every camera.
          }
        }
        const limits = capabilities.zoom
        if (limits && Number.isFinite(limits.min) && Number.isFinite(limits.max) && limits.max > limits.min) {
          setZoom({ min: limits.min, max: limits.max, step: limits.step || 0.1 })
          setZoomValue(track.getSettings()?.zoom || limits.min)
        }
      }
    } catch (err) {
      stopCamera()
      setError(`Unable to open camera: ${err.message || 'Unknown error'}`)
    }
  }

  async function changeZoom(value) {
    const next = Number(value)
    setZoomValue(next)
    const track = streamRef.current?.getVideoTracks()?.[0]
    if (!track) return
    try {
      await track.applyConstraints({ advanced: [{ zoom: next }] })
    } catch (_) {
      setError('This camera cannot change its zoom. Move closer and keep the label in focus.')
    }
  }

  function canvasFrame(video) {
    return new Promise((resolve, reject) => {
      const canvas = document.createElement('canvas')
      canvas.width = video.videoWidth
      canvas.height = video.videoHeight
      const context = canvas.getContext('2d')
      if (!context) {
        reject(new Error('Camera image processing is unavailable.'))
        return
      }
      context.drawImage(video, 0, 0, canvas.width, canvas.height)
      canvas.toBlob(blob => {
        if (blob) resolve(blob)
        else reject(new Error('The photo could not be captured.'))
      }, 'image/jpeg', 0.98)
    })
  }

  async function capturePhoto() {
    const video = videoRef.current
    if (!video?.videoWidth || !streamRef.current || disabled || capturing) {
      setError('Camera is not ready. Please try again.')
      return
    }
    setCapturing(true)
    setError('')
    try {
      let blob = null
      const track = streamRef.current.getVideoTracks()[0]
      // Photo mode can offer more pixels than the live video preview.
      if (typeof window.ImageCapture === 'function' && track) {
        try {
          blob = await new window.ImageCapture(track).takePhoto()
        } catch (_) {
          // Fall back to a full-native-resolution video frame.
        }
      }
      if (!blob) blob = await canvasFrame(video)
      const extension = blob.type === 'image/png' ? 'png' : 'jpg'
      const captured = new File([blob], `device-box-label.${extension}`, {
        type: blob.type || 'image/jpeg'
      })
      const dimensions = await getImageDimensions(captured)
      setPhotoSize(`${dimensions.width} × ${dimensions.height}`)
      stopCamera()
      setPhoto(captured)
      setCrop(null)
    } catch (err) {
      setError(`Could not capture photo: ${err.message || 'Unknown error'}`)
    } finally {
      setCapturing(false)
    }
  }

  function coordinates(event) {
    const img = previewRef.current
    if (!img) return null
    const bounds = img.getBoundingClientRect()
    if (!bounds.width || !bounds.height) return null
    const clamp = value => Math.min(1, Math.max(0, value))
    return {
      x: clamp((event.clientX - bounds.left) / bounds.width),
      y: clamp((event.clientY - bounds.top) / bounds.height)
    }
  }

  function startCrop(event) {
    if (disabled || submitting) return
    const point = coordinates(event)
    if (!point) return
    event.preventDefault()
    dragStartRef.current = point
    event.currentTarget.setPointerCapture?.(event.pointerId)
    setCrop({ x: point.x, y: point.y, width: 0, height: 0 })
  }

  function moveCrop(event) {
    if (!dragStartRef.current) return
    const point = coordinates(event)
    if (!point) return
    const start = dragStartRef.current
    setCrop({
      x: Math.min(start.x, point.x),
      y: Math.min(start.y, point.y),
      width: Math.abs(point.x - start.x),
      height: Math.abs(point.y - start.y)
    })
  }

  function finishCrop(event) {
    if (!dragStartRef.current) return
    moveCrop(event)
    dragStartRef.current = null
    try {
      event.currentTarget.releasePointerCapture?.(event.pointerId)
    } catch (_) { /* Pointer may have already been released. */ }
  }

  async function scanPhoto(useCrop) {
    if (!photo || disabled || submitting) return
    if (useCrop && (!crop || crop.width < 0.04 || crop.height < 0.04)) {
      setError('Drag across the label to select a larger area, or scan the full photo.')
      return
    }
    setSubmitting(true)
    setError('')
    try {
      const file = useCrop ? await croppedPhoto(photo, crop) : photo
      await onCapture(file)
    } catch (err) {
      setError(`Unable to scan the photo: ${err.message || 'Unknown error'}`)
    } finally {
      setSubmitting(false)
    }
  }

  const cropReady = crop && crop.width >= 0.04 && crop.height >= 0.04

  return (
    <div className="camera-capture rt-camera-capture">
      {!cameraOpen && !photo && (
        <button type="button" disabled={disabled || capturing} onClick={openCamera}>
          📷 Open Camera
        </button>
      )}

      <video
        ref={videoRef}
        autoPlay
        muted
        playsInline
        className="rt-camera-capture__video"
        style={{ display: cameraOpen ? 'block' : 'none' }}
      />

      {cameraOpen && (
        <div className="rt-camera-capture__controls">
          <p className="rt-camera-capture__hint">Keep the printed IMEI / Serial label large, flat and in focus. Tap the box label on your phone screen to focus if your camera allows it.</p>
          {cameraSize && <small>Live video: {cameraSize}</small>}
          {zoom && (
            <label className="rt-camera-capture__zoom">
              Camera zoom
              <input
                type="range"
                min={zoom.min}
                max={zoom.max}
                step={zoom.step}
                value={zoomValue}
                onChange={event => void changeZoom(event.target.value)}
                aria-label="Camera zoom"
              />
              <span>{Number(zoomValue).toFixed(1)}×</span>
            </label>
          )}
          <div className="rt-camera-capture__buttons">
            <button type="button" onClick={capturePhoto} disabled={disabled || capturing}>
              {capturing ? 'Capturing…' : '📸 Capture Label Photo'}
            </button>
            <button type="button" className="rt-camera-capture__secondary" onClick={stopCamera}>Cancel</button>
          </div>
        </div>
      )}

      {photo && previewUrl && (
        <section className="rt-camera-capture__review" aria-label="Review the captured box label">
          <div className="rt-camera-capture__review-header">
            <strong>Review your label photo</strong>
            <small>{photoSize ? `Captured image: ${photoSize}` : 'Photo captured'}</small>
          </div>
          <p className="rt-camera-capture__hint">Drag with your mouse or finger over the small printed label to select just the IMEI, serial and product details. You can scan the full photo instead.</p>
          <div
            className="rt-camera-capture__image-wrap"
            onPointerDown={startCrop}
            onPointerMove={moveCrop}
            onPointerUp={finishCrop}
            onPointerCancel={finishCrop}
          >
            <img ref={previewRef} src={previewUrl} alt="Captured box label. Drag to select the printed text for OCR." draggable={false} />
            {crop && (
              <div
                className="rt-camera-capture__selection"
                style={{
                  left: `${crop.x * 100}%`,
                  top: `${crop.y * 100}%`,
                  width: `${crop.width * 100}%`,
                  height: `${crop.height * 100}%`
                }}
                aria-hidden="true"
              />
            )}
          </div>
          <div className="rt-camera-capture__buttons">
            <button type="button" onClick={() => void scanPhoto(true)} disabled={disabled || submitting || !cropReady}>
              {submitting ? 'Reading…' : '🔎 Scan Selected Label'}
            </button>
            <button type="button" className="rt-camera-capture__secondary" onClick={() => void scanPhoto(false)} disabled={disabled || submitting}>
              Scan Full Photo
            </button>
            <button type="button" className="rt-camera-capture__secondary" onClick={() => void openCamera()} disabled={disabled || submitting}>
              Retake Photo
            </button>
          </div>
          <small>Nothing is saved to inventory until you review the details and press Confirm &amp; Save Product.</small>
        </section>
      )}

      {error && <p className="rt-camera-capture__error" role="alert">{error}</p>}
    </div>
  )
}

async function getImageDimensions(file) {
  if (typeof createImageBitmap === 'function') {
    const bitmap = await createImageBitmap(file)
    try { return { width: bitmap.width, height: bitmap.height } }
    finally { bitmap.close?.() }
  }
  const image = await loadImage(file)
  return { width: image.naturalWidth, height: image.naturalHeight }
}

async function loadImage(file) {
  const url = URL.createObjectURL(file)
  try {
    const image = new Image()
    await new Promise((resolve, reject) => {
      image.onload = resolve
      image.onerror = () => reject(new Error('Photo could not be decoded.'))
      image.src = url
    })
    return image
  } finally {
    // The loaded Image keeps its decoded pixels after the object URL is revoked.
    URL.revokeObjectURL(url)
  }
}

async function croppedPhoto(file, crop) {
  let bitmap = null
  const source = typeof createImageBitmap === 'function'
    ? (bitmap = await createImageBitmap(file))
    : await loadImage(file)
  try {
    const width = source.width || source.naturalWidth
    const height = source.height || source.naturalHeight
    const x = Math.floor(crop.x * width)
    const y = Math.floor(crop.y * height)
    const w = Math.min(width - x, Math.max(1, Math.round(crop.width * width)))
    const h = Math.min(height - y, Math.max(1, Math.round(crop.height * height)))
    if (w < 80 || h < 35) throw new Error('Selected area is too small. Select a larger part of the label.')
    const canvas = document.createElement('canvas')
    canvas.width = w
    canvas.height = h
    const context = canvas.getContext('2d')
    if (!context) throw new Error('Photo cropping is unavailable.')
    context.drawImage(source, x, y, w, h, 0, 0, w, h)
    const blob = await new Promise((resolve, reject) => {
      canvas.toBlob(result => result ? resolve(result) : reject(new Error('Could not crop the label.')), 'image/png')
    })
    return new File([blob], 'device-box-label-cropped.png', { type: 'image/png' })
  } finally {
    bitmap?.close?.()
  }
}
