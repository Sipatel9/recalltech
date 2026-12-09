import { useEffect, useState } from 'react'

// Full device history: added, moved, corrected, reserved, sold, cancelled sales.
const ICONS = {
  registered: '＋',
  moved: '⌖',
  corrected: '✎',
  sold: '£',
  returned: '↩',
  reserved: '⏸',
  reservation_cancelled: '▶',
  listed: '•'
}

export default function MovementHistory({ deviceId, recordType = 'test', refreshToken = 0 }) {
  const [events, setEvents] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function loadHistory() {
      setLoading(true)
      setError('')

      try {
        const response = await fetch(
          `/api/devices/${deviceId}/history?record_type=${encodeURIComponent(recordType)}`,
          { signal: controller.signal }
        )

        if (!response.ok) {
          throw new Error('Could not load device history')
        }

        const data = await response.json()

        if (!controller.signal.aborted) {
          setEvents(data.events || [])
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

    loadHistory()

    return () => controller.abort()
  }, [deviceId, recordType, refreshToken])

  return (
    <section className="movement-history">
      <h3>🕘 Device history</h3>

      {loading && <p>Loading history...</p>}

      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}

      {!loading && !error && events.length === 0 && (
        <p>No history recorded for this device yet.</p>
      )}

      {!loading && !error && events.map(event => (
        <div key={event.event_id} className="sale-history rt2-history-row">
          <p>
            <span aria-hidden="true" className="rt2-history-icon">{ICONS[event.event_type] || '•'}</span>{' '}
            <strong>{event.label}</strong>
            {event.sale_id ? <span className="rt2-muted"> · Sale #{event.sale_id}</span> : null}
          </p>
          {event.description && event.description !== event.label && (
            <p className="rt2-muted">{event.description}</p>
          )}
          <p className="rt2-muted">
            {event.event_time
              ? new Date(event.event_time).toLocaleString('en-GB', {
                  dateStyle: 'medium',
                  timeStyle: 'short',
                  timeZone: 'Europe/London'
                })
              : 'Date not recorded'}
          </p>
        </div>
      ))}
    </section>
  )
}
