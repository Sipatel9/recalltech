
import { useEffect, useRef, useState } from 'react'
import {
  Html5QrcodeScanner,
  Html5QrcodeScanType,
  Html5QrcodeSupportedFormats
} from 'html5-qrcode'

function isValidIMEI(value) {
  if (!/^\d{15}$/.test(value)) return false

  const digits = value.split('').map(Number)
  let sum = 0

  for (let i = 0; i < digits.length; i++) {
    let digit = digits[i]

    if (i % 2 === 1) {
      digit *= 2
      if (digit > 9) digit -= 9
    }

    sum += digit
  }

  return sum % 10 === 0
}

function DeviceScanner() {
  const [result, setResult] = useState('')
  const [scannerVersion, setScannerVersion] = useState(0)
  const capturedRef = useRef(false)

  useEffect(() => {
    let active = true

    const scanner = new Html5QrcodeScanner(
      'recalltech-reader',
      {
        fps: 10,

        formatsToSupport: [
          Html5QrcodeSupportedFormats.CODE_128,
          Html5QrcodeSupportedFormats.CODE_39,
          Html5QrcodeSupportedFormats.CODE_93,
          Html5QrcodeSupportedFormats.EAN_13,
          Html5QrcodeSupportedFormats.EAN_8,
          Html5QrcodeSupportedFormats.UPC_A,
          Html5QrcodeSupportedFormats.UPC_E,
          Html5QrcodeSupportedFormats.ITF,
          Html5QrcodeSupportedFormats.CODABAR,
          Html5QrcodeSupportedFormats.QR_CODE,
          Html5QrcodeSupportedFormats.DATA_MATRIX,
          Html5QrcodeSupportedFormats.PDF_417,
          Html5QrcodeSupportedFormats.AZTEC
        ],

        supportedScanTypes: [
          Html5QrcodeScanType.SCAN_TYPE_CAMERA,
          Html5QrcodeScanType.SCAN_TYPE_FILE
        ],

        showTorchButtonIfSupported: true,
        showZoomSliderIfSupported: true
      },
      false
    )

    scanner.render(
      (decodedText) => {
        if (!active || capturedRef.current) return

        capturedRef.current = true
        setResult(decodedText)
      },
      () => {
        // Ignore frames where no barcode was found
      }
    )

    return () => {
      active = false
      scanner.clear().catch(() => {})
    }
  }, [scannerVersion])

  function scanAgain() {
    capturedRef.current = false
    setResult('')
    setScannerVersion((value) => value + 1)
  }

  const cleaned = result.replace(/[\s-]/g, '')
  const imeiDetected = isValidIMEI(cleaned)

  return (
    <section className="scanner-panel">
      <h3>📷 Smart Device Scanner</h3>

      <p>
        Scan an IMEI, serial number or barcode
        from a phone, tablet or laptop box.
      </p>

      <div id="recalltech-reader" />

      {result && (
        <div className="scan-result">
          <h4>Barcode detected!</h4>

          <p><strong>Scanned value:</strong></p>
          <code>{result}</code>

          {imeiDetected ? (
            <p>
              ✅ Valid 15-digit IMEI format and checksum.
              Device model lookup is still required.
            </p>
          ) : /^\d{15}$/.test(cleaned) ? (
            <p>
              ⚠️ 15 digits detected, but the IMEI
              checksum is invalid. Verify the label.
            </p>
          ) : result.startsWith('http') ? (
            <p>
              ℹ️ This is a web link, not an IMEI.
              Try the barcode labelled IMEI or S/N.
            </p>
          ) : (
            <p>
              ℹ️ Code captured. It may be a serial,
              product barcode or another identifier.
              Verification is required.
            </p>
          )}

          <button type="button" onClick={scanAgain}>
            Scan Another Barcode
          </button>
        </div>
      )}
    </section>
  )
}

export default DeviceScanner
