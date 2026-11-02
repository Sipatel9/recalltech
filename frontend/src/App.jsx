

import { useEffect, useState } from 'react'
import './App.css'
import Inventory from './Inventory'
import './RecallTechPolish.css'
import './RecallTechAddDevice.css'

import './RecallTechDeviceDetailsPremium.css'

import DevicePhoto from './DevicePhoto'
import AddDevice from './AddDevice'
import RecordSale from './RecordSale'
import VoiceAssistant from './VoiceAssistant'
import Dashboard from './Dashboard'
import MovementHistory from './MovementHistory'

import MoveDevice from './MoveDevice'
import RealBusinessOverview from './RealBusinessOverview'
import './RecallTechMode.css'


function App() {
  const [activePage, setActivePage] = useState('dashboard')
  // Development starts in Demo mode. Real mode is read-only until write APIs are protected.
  const [mode, setMode] = useState('test')

  const [devices, setDevices] = useState([])
  const [selectedDevice, setSelectedDevice] = useState(null)
  const [detailsLoading, setDetailsLoading] = useState(false)
  const [detailsError, setDetailsError] = useState('')

  const [refreshKey, setRefreshKey] = useState(0)
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const navigation = [
    { id: 'dashboard', label: 'Dashboard', icon: '🏠' },
    { id: 'inventory', label: 'Inventory', icon: '📦' },
    { id: 'add', label: 'Add Product', icon: '📷' },
    { id: 'sales', label: 'Record Sale', icon: '💰' },
    { id: 'voice', label: 'Voice Assistant', icon: '🎙️' }
  ]

  useEffect(() => {
    const controller = new AbortController()

    async function loadInventory() {
      setLoading(true)
      setError('')
      setDevices([])

      try {
        const response = await fetch(`/api/devices?record_type=${mode}`, {
          signal: controller.signal
        })

        if (!response.ok) {
          throw new Error('Unable to load inventory')
        }

        const data = await response.json()
        setDevices(data.devices || [])

      } catch (err) {
        if (err.name !== 'AbortError') {
          setError(
            'Could not connect to the inventory database.'
          )
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }

    loadInventory()

    return () => controller.abort()
  }, [refreshKey, mode])

  function refreshInventory() {
    setRefreshKey(value => value + 1)
    setSelectedDevice(null)
  }

  function changePage(page) {
    if (mode === 'real' && !['dashboard', 'inventory'].includes(page)) return
    setActivePage(page)
    setSelectedDevice(null)
    setDetailsError('')
  }

  function switchMode(nextMode) {
    if (nextMode === mode) return
    setMode(nextMode)
    setActivePage('dashboard')
    setDevices([])
    setSelectedDevice(null)
    setDetailsError('')
    setSearch('')
  }

  async function viewDevice(deviceId) {
    setDetailsLoading(true)
    setDetailsError('')
    setSelectedDevice(null)

    try {
      const response = await fetch(
        `/api/devices/${deviceId}`
      )

      if (!response.ok) {
        throw new Error('Unable to load device details')
      }

      const data = await response.json()
      setSelectedDevice(data)

    } catch (err) {
      setDetailsError(err.message)
    } finally {
      setDetailsLoading(false)
    }
  }

  const inStock = devices.filter(
    device => device.status === 'in_stock'
  ).length

  const sold = devices.filter(
    device => device.status === 'sold'
  ).length

  const filteredDevices = devices.filter(device => {
    const text = [
      device.device_id,
      device.brand,
      device.model,
      device.colour,
      device.storage_capacity,
      device.storage_name,
      device.status
    ]
      .filter(value => value != null)
      .join(' ')
      .toLowerCase()

    return text.includes(search.toLowerCase().trim())
  })

  return (
    <div className={`app rt-mode--${mode}`}>

      {/* HEADER */}
      <header className="header">
        <div className="logo">R</div>

        <div>
          <h1>RecallTech</h1>
          <p>Smart Electronics Inventory</p>
        </div>
        <div className="rt-mode-switch" role="group" aria-label="Inventory mode">
          <button type="button" className={mode === 'real' ? 'is-selected' : ''}
            aria-pressed={mode === 'real'} onClick={() => switchMode('real')}>
            Real Business
          </button>
          <button type="button" className={mode === 'test' ? 'is-selected' : ''}
            aria-pressed={mode === 'test'} onClick={() => switchMode('test')}>
            Demo Mode
          </button>
        </div>
      </header>

      {/* NAVIGATION */}
      <nav className="rt-navigation" aria-label="Main navigation">
        {navigation.map(item => (
          <button
            type="button"
            key={item.id}
            className={
              activePage === item.id
                ? 'rt-nav-button active'
                : 'rt-nav-button'
            }
            aria-current={
              activePage === item.id ? 'page' : undefined
            }
            onClick={() => changePage(item.id)}
            disabled={mode === 'real' && !['dashboard', 'inventory'].includes(item.id)}
            title={mode === 'real' && !['dashboard', 'inventory'].includes(item.id)
              ? 'Coming after real business safeguards are implemented'
              : undefined}
          >
            <span aria-hidden="true">{item.icon}</span>
            {item.label}
          </button>
        ))}
      </nav>

      <main className="main">
        <div className={`rt-mode-notice ${mode === 'real' ? 'rt-mode-notice--real' : ''}`} role="status">
          <strong>{mode === 'real' ? 'REAL BUSINESS · PREVIEW' : 'DEMONSTRATION DATA'}</strong>
          <span>{mode === 'real'
            ? 'Real inventory is view-only for now. Adding devices, sales and AI actions will be enabled after backend safeguards are complete.'
            : "These devices and sales are test records, not your uncle's physical stock or earnings."}</span>
        </div>

        {/* DASHBOARD PAGE */}
        {activePage === 'dashboard' && (
          mode === 'test' ? (
            <Dashboard
              devices={devices}
              loading={loading}
              error={error}
              onNavigate={changePage}
            />
          ) : (
            <RealBusinessOverview
              devices={devices}
              loading={loading}
              error={error}
              onNavigate={changePage}
            />
          )
        )}



        {/* INVENTORY PAGE */}
        {activePage === 'inventory' && (
          <>
            <Inventory
              devices={devices}
              loading={loading}
              error={error}
              onSelectDevice={viewDevice}
            />

            {/* DEVICE DETAILS */}
            {detailsLoading && (
              <section className="details-panel">
                <p>Loading device details...</p>
              </section>
            )}

            {detailsError && (
              <p role="alert" className="error">
                {detailsError}
              </p>
            )}

            {selectedDevice && (
              <section className="details-panel">
                <div className="details-heading">
                  <h2>Device Details</h2>

                  <button
                    type="button"
                    onClick={() => setSelectedDevice(null)}
                    className="close-button"
                  >
                    Close
                  </button>
                </div>

              <DevicePhoto
               key={selectedDevice.device.device_id}
               deviceId={selectedDevice.device.device_id}
               />

                <h3>
                  {selectedDevice.device.brand}{' '}
                  {selectedDevice.device.model}
                </h3>

                <p>
                  Device ID: #{selectedDevice.device.device_id}
                </p>

                <div className="details-grid">
                  <p>
                    <strong>Category:</strong>{' '}
                    {selectedDevice.device.category}
                  </p>

                  <p>
                    <strong>Colour:</strong>{' '}
                    {selectedDevice.device.colour ||
                      'Not recorded'}
                  </p>

                  <p>
                    <strong>Storage:</strong>{' '}
                    {selectedDevice.device.storage_capacity ||
                      'Not recorded'}
                  </p>

                  <p>
                    <strong>Condition:</strong>{' '}
                    {selectedDevice.device.device_condition}
                  </p>

                  <p>
                    <strong>Status:</strong>{' '}
                    {selectedDevice.device.status}
                  </p>

                  <p>
                    <strong>Last recorded location:</strong>{' '}
                    {selectedDevice.device.storage_name ||
                      'Unknown'}
                  </p>
                </div>

              {mode === 'test' && (
                <MoveDevice
                  device={selectedDevice.device}
                  onMoved={refreshInventory}
                />
              )}

              <MovementHistory
               deviceId={selectedDevice.device.device_id}
              />


                <h3>Sales History</h3>

                {(
                  selectedDevice.sales_history || []
                ).length === 0 ? (
                  <p>No sales recorded for this device.</p>
                ) : (
                  selectedDevice.sales_history.map(
                    (sale, index) => (
                      <div
                        className="sale-history"
                        key={sale.sale_id ?? index}
                      >
                        <p>
                          <strong>Buyer:</strong>{' '}
                          {sale.shop_name ||
                            sale.customer_name ||
                            'Not recorded'}
                        </p>

                        <p>
                          <strong>Sold for:</strong>{' '}
                          £{sale.sale_price}
                        </p>

                        <p>
                          <strong>Channel:</strong>{' '}
                          {sale.sale_channel}
                        </p>

                        <p>
                          <strong>Status:</strong>{' '}
                          {sale.sale_status}
                        </p>

                        <p>
                          <strong>Date:</strong>{' '}
                          {sale.sold_at
                            ? new Date(
                                sale.sold_at
                              ).toLocaleString('en-GB')
                            : 'Not recorded'}
                        </p>
                      </div>
                    )
                  )
                )}
              </section>
            )}
          </>
        )}

        {/* ADD DEVICE PAGE */}
        {mode === 'test' && activePage === 'add' && (
          <>
            <section className="welcome">
              <h2>Add New Product</h2>
              <p>
                Scan the box label with your camera
                or enter details manually.
              </p>
            </section>

            <AddDevice onSaved={refreshInventory} />
          </>
        )}

        {/* RECORD SALE PAGE */}
        {mode === 'test' && activePage === 'sales' && (
          <>
            <section className="welcome">
              <h2>Sales Management</h2>
              <p>
                Select available devices and record
                customer purchases.
              </p>
            </section>

            <RecordSale
              devices={devices}
              onSaved={refreshInventory}
            />
          </>
        )}

        {/* VOICE ASSISTANT - FUTURE FEATURE */}

{mode === 'test' && activePage === 'voice' && (
  <VoiceAssistant devices={devices} />
)}


      </main>
    </div>
  )
}

export default App
