
import { useEffect, useRef, useState } from 'react'

export default function CameraCapture({ onCapture, disabled }) {
  const videoRef = useRef(null)
  const streamRef = useRef(null)

  const [cameraOpen, setCameraOpen] = useState(false)
  const [error, setError] = useState('')

  function stopCamera() {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach(track => track.stop())
      streamRef.current = null
    }

    if (videoRef.current) {
      videoRef.current.srcObject = null
    }

    setCameraOpen(false)
  }

  useEffect(() => {
    return () => {
      streamRef.current?.getTracks().forEach(track => track.stop())
    }
  }, [])

  async function openCamera() {
    setError('')

    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Camera access is not supported here.')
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
      videoRef.current.srcObject = stream

      await videoRef.current.play()
      setCameraOpen(true)

    } catch (err) {
      stopCamera()
      setError(
        `Unable to open camera: ${err.message}`
      )
    }
  }

  function capturePhoto() {
    const video = videoRef.current

    if (!video || !video.videoWidth) {
      setError('Camera is not ready yet.')
      return
    }

    const canvas = document.createElement('canvas')

    canvas.width = video.videoWidth
    canvas.height = video.videoHeight

    const context = canvas.getContext('2d')
    context.drawImage(video, 0, 0)

    canvas.toBlob(blob => {
      if (!blob) {
        setError('Unable to capture the photograph.')
        return
      }

      const file = new File(
        [blob],
        'device-label.jpg',
        { type: 'image/jpeg' }
      )

      stopCamera()
      onCapture(file)

    }, 'image/jpeg', 0.95)
  }

  return (
    <div className="camera-capture">
      <video
        ref={videoRef}
        autoPlay
        muted
        playsInline
        style={{
          display: cameraOpen ? 'block' : 'none',
          width: '100%',
          maxWidth: '550px',
          borderRadius: '12px'
        }}
      />

      {!cameraOpen ? (
        <button
          type="button"
          disabled={disabled}
          onClick={openCamera}
        >
          📷 Open Camera
        </button>
      ) : (
        <div className="camera-controls">
          <button type="button" onClick={capturePhoto}>
            📸 Capture Photo
          </button>

          <button type="button" onClick={stopCamera}>
            Cancel
          </button>
        </div>
      )}

      {error && <p role="alert">{error}</p>}
    </div>
  )
}
