import { useEffect, useMemo, useState } from 'react'
import DevicePhoto from './DevicePhoto'
import './RecallTechInventory.css'

const STATUS_LABELS = {
  in_stock: 'In stock',
  sold: 'Sold',
  reserved: 'Reserved',
  in_transit: 'In transit'
}

const CATEGORY_LABELS = {
  phone: 'Phones',
  tablet: 'Tablets',
  laptop: 'Laptops'
}

function deviceTitle(device) {
  return [device.brand, device.model].filter(Boolean).join(' ') || `Device #${device.device_id}`
}

function statusLabel(status) {
  return STATUS_LABELS[status] || (status || 'Unknown').replaceAll('_', ' ')
}

export default function Inventory({ devices = [], loading = false, error = '', onSelectDevice }) {
  const [view, setView] = useState('grid')
  const [search, setSearch] = useState('')
  const [category, setCategory] = useState('all')
  const [status, setStatus] = useState('all')
  const [sortBy, setSortBy] = useState('newest')

  const [categories, setCategories] = useState([])
  const [categoryError, setCategoryError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function loadCategories() {
      try {
        const response = await fetch('/api/product-categories', {
          signal: controller.signal
        })
        if (!response.ok) throw new Error('Unable to load product categories')
        const data = await response.json()
        if (!controller.signal.aborted) {
          setCategories(Array.isArray(data.categories) ? data.categories : [])
          setCategoryError('')
        }
      } catch (error) {
        if (error.name !== 'AbortError') {
          setCategoryError('Could not load product categories. Showing basic categories.')
        }
      }
    }

    loadCategories()
    return () => controller.abort()
  }, [])

  
const categoryOptions = useMemo(() => {
  const availableCategories = categories.length > 0
    ? categories
    : Object.entries(CATEGORY_LABELS).map(
        ([category_key, category_name]) => ({
          category_key,
          category_name
        })
      )

  return availableCategories.filter(
    item => !/bicycl/i.test(
      `${item.category_key} ${item.category_name}`
    )
  )
}, [categories])


  const categoryLabels = useMemo(() => ({
    ...CATEGORY_LABELS,
    ...Object.fromEntries(categories.map(item => [item.category_key, item.category_name]))
  }), [categories])

  const totals = useMemo(() => ({
    all: devices.length,
    in_stock: devices.filter(device => device.status === 'in_stock').length,
    sold: devices.filter(device => device.status === 'sold').length
  }), [devices])

  const filteredDevices = useMemo(() => {
    const query = search.trim().toLocaleLowerCase()

    const found = devices.filter(device => {
      if (category !== 'all' && device.category !== category) return false
      if (status !== 'all' && device.status !== status) return false

      if (!query) return true

      const searchable = [
        device.device_id,
        device.brand,
        device.model,
        device.category,
        device.colour,
        device.storage_capacity,
        device.storage_name,
        statusLabel(device.status)
      ].filter(value => value != null).join(' ').toLocaleLowerCase()

      return searchable.includes(query)
    })

    return found.sort((a, b) => {
      if (sortBy === 'oldest') return a.device_id - b.device_id
      if (sortBy === 'name') return deviceTitle(a).localeCompare(deviceTitle(b))
      return b.device_id - a.device_id
    })
  }, [devices, search, category, status, sortBy])

  const resetFilters = () => {
    setSearch('')
    setCategory('all')
    setStatus('all')
    setSortBy('newest')
  }

  return (
    <section className="rti-inventory" aria-label="Product inventory">
      <div className="rti-heading">
        <div>
          <p className="rti-overline">YOUR PRODUCTS</p>
          <h2>Product inventory<span className="rti-heading-dot">.</span></h2>
          <p>Find, manage and recognise every product at a glance.</p>
        </div>
        <div className="rti-heading-count" aria-label={`${totals.all} registered products`}>
          <span className="rti-heading-count__number">{totals.all}</span>
          <span>registered products</span>
        </div>
      </div>

      <div className="rti-summary" aria-label="Inventory summary">
        <div className="rti-summary-item"><span className="rti-summary-dot rti-summary-dot--blue"/><strong>{totals.all}</strong> Total</div>
        <div className="rti-summary-item"><span className="rti-summary-dot rti-summary-dot--green"/><strong>{totals.in_stock}</strong> Available</div>
        <div className="rti-summary-item"><span className="rti-summary-dot rti-summary-dot--grey"/><strong>{totals.sold}</strong> Sold</div>
      </div>

      <div className="rti-toolbar">
        <div className="rti-search-wrap">
          <span aria-hidden="true" className="rti-search-icon">⌕</span>
          <label className="rti-visually-hidden" htmlFor="rti-search">Search products</label>
          <input
            id="rti-search"
            type="search"
            value={search}
            onChange={event => setSearch(event.target.value)}
            placeholder="Search model, colour, location or device ID…"
          />
        </div>
        <div className="rti-filters">
          <label className="rti-visually-hidden" htmlFor="rti-category">Product category</label>
          <select id="rti-category" value={category} onChange={event => setCategory(event.target.value)}>
            <option value="all">All categories</option>
            {categoryOptions.map(item => (
              <option key={item.category_key} value={item.category_key}>
                {item.category_name}
              </option>
            ))}
          </select>

          <label className="rti-visually-hidden" htmlFor="rti-status">Inventory status</label>
          <select id="rti-status" value={status} onChange={event => setStatus(event.target.value)}>
            <option value="all">All statuses</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>

          <label className="rti-visually-hidden" htmlFor="rti-sort">Sort by</label>
          <select id="rti-sort" value={sortBy} onChange={event => setSortBy(event.target.value)}>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="name">Name A–Z</option>
          </select>
        </div>
      </div>

      {categoryError && <p className="rti-notice rti-notice--error" role="alert">{categoryError}</p>}

      <div className="rti-results-bar">
        <p aria-live="polite">
          <strong>{filteredDevices.length}</strong> {filteredDevices.length === 1 ? 'product' : 'products'} shown
        </p>
        <div className="rti-view-toggle" role="group" aria-label="Inventory view">
          <button
            type="button"
            aria-pressed={view === 'grid'}
            className={view === 'grid' ? 'rti-toggle-active' : ''}
            onClick={() => setView('grid')}
          >▦ <span>Cards</span></button>
          <button
            type="button"
            aria-pressed={view === 'table'}
            className={view === 'table' ? 'rti-toggle-active' : ''}
            onClick={() => setView('table')}
          >☷ <span>Table</span></button>
        </div>
      </div>

      {loading && <p className="rti-notice" role="status">Loading your inventory…</p>}
      {!loading && error && <p className="rti-notice rti-notice--error" role="alert">{error}</p>}

      {!loading && !error && filteredDevices.length === 0 && (
        <div className="rti-empty">
          <span aria-hidden="true">⌕</span>
          <h3>No matching products</h3>
          <p>Try another search or clear the filters.</p>
          <button type="button" onClick={resetFilters}>Clear filters</button>
        </div>
      )}

      {!loading && !error && filteredDevices.length > 0 && view === 'grid' && (
        <div className="rti-grid">
          {filteredDevices.map(device => (
            <article className="rti-product-card" key={device.device_id}>
              <button
                className="rti-card-button"
                type="button"
                onClick={() => onSelectDevice(device.device_id)}
                aria-label={`Open details for ${deviceTitle(device)}`}
              >
                <div className="rti-card-photo">
                  <DevicePhoto deviceId={device.device_id} size="large" />
                  <span className={`rti-badge rti-badge--${device.status || 'unknown'}`}>
                    {statusLabel(device.status)}
                  </span>
                </div>
                <div className="rti-card-content">
                  <span className="rti-card-category">{categoryLabels[device.category] || (device.category || 'Other').replaceAll('_', ' ')} · #{device.device_id}</span>
                  <h3>{deviceTitle(device)}</h3>
                  <p className="rti-card-variant">
                    {[device.storage_capacity, device.colour].filter(Boolean).join(' · ') || 'Details not recorded'}
                  </p>
                  <div className="rti-card-footer">
                    <span className="rti-card-location">⌖ {device.storage_name || 'Location not assigned'}</span>
                    <span className="rti-card-arrow" aria-hidden="true">↗</span>
                  </div>
                </div>
              </button>
            </article>
          ))}
        </div>
      )}

      {!loading && !error && filteredDevices.length > 0 && view === 'table' && (
        <div className="rti-table-shell">
          <div className="rti-table-scroll">
            <table className="rti-table">
              <thead>
                <tr><th scope="col">Device</th><th scope="col">ID</th><th scope="col">Colour</th><th scope="col">Location</th><th scope="col">Status</th><th scope="col">Details</th></tr>
              </thead>
              <tbody>
                {filteredDevices.map(device => (
                  <tr key={device.device_id}>
                    <td>
                      <div className="rti-table-device">
                        <DevicePhoto deviceId={device.device_id} size="small" />
                        <span><strong>{deviceTitle(device)}</strong><small>{device.storage_capacity || 'Storage not recorded'}</small></span>
                      </div>
                    </td>
                    <td>#{device.device_id}</td>
                    <td>{device.colour || 'Not recorded'}</td>
                    <td>{device.storage_name || 'Not assigned'}</td>
                    <td><span className={`rti-badge rti-badge--${device.status || 'unknown'}`}>{statusLabel(device.status)}</span></td>
                    <td><button type="button" className="rti-table-open" onClick={() => onSelectDevice(device.device_id)}>View details ↗</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  )
}
