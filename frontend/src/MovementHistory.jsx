
import { useEffect, useState } from 'react'

export default function MovementHistory({ deviceId, recordType = 'test' }) {
  const [movements, setMovements] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function loadMovements() {
      setLoading(true)
      setError('')

      try {
        const response = await fetch(
          `/api/devices/${deviceId}/movements?record_type=${encodeURIComponent(recordType)}`,
          { signal: controller.signal }
        )

        if (!response.ok) {
          throw new Error('Could not load movement history')
        }

        const data = await response.json()

        if (!controller.signal.aborted) {
          setMovements(data.movements || [])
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

    loadMovements()

    return () => controller.abort()
  }, [deviceId, recordType])

  return (
    <section className="movement-history">
      <h3>📍 Movement History</h3>

      {loading && <p>Loading movements...</p>}

      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {!loading && !error && movements.length === 0 && (
        <p>No movements recorded for this device.</p>
      )}

      {!loading && !error && movements.map(move => (
        <div
          key={move.event_id}
          className="sale-history"
        >
          <p>
            <strong>{move.description}</strong>
          </p>

          <p>
            {new Date(move.event_time).toLocaleString(
              'en-GB',
              {
                dateStyle: 'medium',
                timeStyle: 'short',
                timeZone: 'Europe/London'
              }
            )}
          </p>
        </div>
      ))}
    </section>
  )
}
