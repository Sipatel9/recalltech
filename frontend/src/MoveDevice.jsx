
import { useEffect, useState } from 'react'

export default function MoveDevice({ device, onMoved, recordType = 'test' }) {
 const [locations, setLocations] = useState([])
  const [storageId, setStorageId] = useState('')
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function loadLocations() {
      setLoading(true)
      setError('')

      try {
        const response = await fetch('/api/storage-locations', {
          signal: controller.signal
        })

        if (!response.ok) {
          throw new Error('Could not load storage locations')
        }

        const data = await response.json()

        if (!controller.signal.aborted) {
          setLocations(data.locations || [])
        }
      } catch (err) {
        if (err.name !== 'AbortError') {
          setError(err.message)
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }

    loadLocations()

    return () => controller.abort()
  }, [])

  async function handleMove(event) {
    event.preventDefault()

    if (!storageId || saving) return

    setSaving(true)
    setError('')

    try {
      const response = await fetch(
        `/api/devices/${device.device_id}/move`,
        {
          method: 'PATCH',
          headers: {
            'Content-Type': 'application/json'
          },
          
         body: JSON.stringify({
         storage_id: Number(storageId),
         record_type: recordType
          })

         }
      )

      const data = await response.json()

      if (!response.ok) {
        throw new Error(
          typeof data.detail === 'string'
            ? data.detail
            : 'Unable to move device'
        )
      }

      onMoved()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  const selectedLocation = locations.find(
    location => String(location.storage_id) === storageId
  )

  const sameLocation = selectedLocation &&
    selectedLocation.storage_name === device.storage_name

  if (device.status !== 'in_stock') {
    return null
  }

  return (
    <section className="move-device">
      <h3>Move Device</h3>

      <p>
        Current location: <strong>
          {device.storage_name || 'Not assigned'}
        </strong>
      </p>

      <form onSubmit={handleMove}>
        <label htmlFor="move-location">
          New storage location
        </label>

        <select
          id="move-location"
          value={storageId}
          onChange={event => setStorageId(event.target.value)}
          disabled={loading || saving}
          required
        >
          <option value="">
            {loading ? 'Loading locations...' : 'Select a location'}
          </option>

          {locations.map(location => (
            <option
              key={location.storage_id}
              value={location.storage_id}
            >
              {location.storage_name}
            </option>
          ))}
        </select>

        <button
          type="submit"
          disabled={
            loading ||
            saving ||
            !storageId ||
            sameLocation
          }
        >
          {saving ? 'Moving...' : 'Move Device'}
        </button>
      </form>

      {sameLocation && (
        <p>This device is already at that location.</p>
      )}

      {error && (
        <p role="alert" className="error">{error}</p>
      )}
    </section>
  )
}
