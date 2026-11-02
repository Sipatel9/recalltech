
import { useState } from 'react'
import { createWorker } from 'tesseract.js'

function isValidIMEI(value) {
  if (!/^\d{15}$/.test(value)) return false

  let sum = 0

  for (let i = 0; i < value.length; i++) {
    let digit = Number(value[i])

    if (i % 2 === 1) {
      digit *= 2
      if (digit > 9) digit -= 9
    }

    sum += digit
  }

  return sum % 10 === 0
}

function extractIMEI(text) {
  const lines = text.split('\n')

  // Look for an IMEI label followed by digits.
  for (const line of lines) {
    const match = line.match(
      /IMEI\s*[12]?\s*[:#-]?\s*([\d\s-]{15,25})/i
    )

    if (match) {
      const value = match[1].replace(/\D/g, '')

      if (isValidIMEI(value)) return value
    }
  }

  // Fallback: look for a valid 15-digit number.
  const matches = text.match(/\b\d{15}\b/g) || []

  return matches.find(isValidIMEI) || ''
}

function LabelReader() {
  const [loading, setLoading] = useState(false)
  const [progress, setProgress] = useState(0)
  const [result, setResult] = useState('')
  const [imei, setImei] = useState('')
  const [error, setError] = useState('')

  async function handleImage(event) {
    const file = event.target.files?.[0]
    if (!file) return

    if (!file.type.startsWith('image/')) {
      setError('Please select an image file.')
      return
    }

    if (file.size > 10 * 1024 * 1024) {
      setError('Please choose an image smaller than 10 MB.')
      return
    }

    setLoading(true)
    setProgress(0)
    setResult('')
    setImei('')
    setError('')

    let worker

    try {
      worker = await createWorker('eng', 1, {
        logger: (message) => {
          if (message.status === 'recognizing text') {
            setProgress(Math.round(message.progress * 100))
          }
        }
      })

      const response = await worker.recognize(file)
      const extractedText = response.data.text

      setResult(extractedText)
      setImei(extractIMEI(extractedText))
    } catch (err) {
      console.error('OCR error:', err)
      setError('Could not read the label. Try a clearer photo.')
    } finally {
      if (worker) await worker.terminate()
      setLoading(false)
    }
  }

  return (
    <section className="label-reader">
      <h3>🔍 Scan Device Label</h3>

      <p>
        Take a clear photo of the IMEI sticker on
        your phone box, or upload an existing photo.
      </p>

      <input
        type="file"
        accept="image/*"
        capture="environment"
        onChange={handleImage}
        disabled={loading}
      />

      {loading && (
        <div>
          <p>Reading device label...</p>
          <progress value={progress} max="100" />
          <span> {progress}%</span>
        </div>
      )}

      {error && (
        <p role="alert" className="error">{error}</p>
      )}

      {result && (
        <div className="ocr-result">
          <h4>Label Recognition Result</h4>

          {imei ? (
            <>
              <p>✅ Possible IMEI detected:</p>
              <strong>{imei}</strong>
              <p>
                Please confirm it matches the
                number printed on the device box.
              </p>
            </>
          ) : (
            <p>
              No valid IMEI detected automatically.
              Check the recognised text below.
            </p>
          )}

          <details>
            <summary>View recognised label text</summary>
            <pre>{result}</pre>
          </details>
        </div>
      )}
    </section>
  )
}

export default LabelReader
