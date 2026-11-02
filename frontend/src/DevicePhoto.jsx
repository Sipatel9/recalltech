
import { useState } from 'react'

export default function DevicePhoto({
  deviceId,
  size = 'large'
}) {
  const [imageFailed, setImageFailed] = useState(false)

  return (
    <div className={`rt-device-photo ${size}`}>
      {!imageFailed ? (
        <img
          src={`/api/devices/${deviceId}/image`}
          alt={`Device ${deviceId}`}
          loading="lazy"
          onError={() => setImageFailed(true)}
        />
      ) : (
        <div className="rt-photo-placeholder">
          <span aria-hidden="true">📱</span>
          <small>No photo</small>
        </div>
      )}
    </div>
  )
}
