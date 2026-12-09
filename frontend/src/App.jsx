import DeviceDetails from './DeviceDetails'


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
import DealCheck from './DealCheck'
import Dashboard from './Dashboard'
import MovementHistory from './MovementHistory'

import MoveDevice from './MoveDevice'
import RealBusinessOverview from './RealBusinessOverview'
import './RecallTechMode.css'


function App() {
  const [activePage, setActivePage] = useState('dashboard')
  // Opens in Real Business (the uncle's records); remembers the last mode used on this device.
  const [mode, setMode] = useState(() => {
    try {
      return window.localStorage.getItem('recalltech-mode') === 'test' ? 'test' : 'real'
    } catch {
      return 'real'
    }
  })

  const [devices, setDevices] = useState([])
  const [selectedDevice, setSelectedDevice] = useState(null)
  const [detailsLoading, setDetailsLoading] = useState(false)
  const [detailsError, setDetailsError] = useState('')

  const [refreshKey, setRefreshKey] = useState(0)
  const [historyToken, setHistoryToken] = useState(0)
  const [notice, setNotice] = useState('')
  const [search, setSearch] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const navigation = [
    { id: 'dashboard', label: 'Dashboard', icon: '🏠' },
    { id: 'inventory', label: 'Inventory', icon: '📦' },
    { id: 'add', label: 'Add Product', icon: '📷' },
    { id: 'sales', label: 'Record Sale', icon: '💰' },
    { id: 'voice', label: 'Voice Assistant', icon: '🎙️' },
    { id: 'deal', label: 'Deal Check', icon: '🛡️' }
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
  if (
    mode === 'real' &&
    !['dashboard', 'inventory', 'add', 'sales', 'voice', 'deal'].includes(page)
  ) return

  setActivePage(page)
  setSelectedDevice(null)
  setDetailsError('')
}


  function switchMode(nextMode) {
    if (nextMode === mode) return
    setMode(nextMode)
    try { window.localStorage.setItem('recalltech-mode', nextMode) } catch { /* private browsing */ }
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
        `/api/devices/${deviceId}?record_type=${encodeURIComponent(mode)}`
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
          disabled={
          mode === 'real' &&
           
         !['dashboard', 'inventory', 'add', 'sales', 'voice', 'deal'].includes(item.id)

            }
          title={
          mode === 'real' &&
          !['dashboard', 'inventory', 'add', 'sales', 'voice', 'deal'].includes(item.id)
            ? 'Coming after real business safeguards are implemented'
            : undefined
           }
           >
            <span aria-hidden="true">{item.icon}</span>
            {item.label}
          </button>
        ))}
      </nav>

      <main className="main">
        <div className={`rt-mode-notice ${mode === 'real' ? 'rt-mode-notice--real' : ''}`} role="status">
          <strong>{mode === 'real' ? 'REAL BUSINESS' : 'DEMONSTRATION DATA'}</strong>
          <span>{mode === 'real'
          ? 'Your real stock, sales and invoices.'
          : "These devices and sales are test records, not your uncle's physical stock or earnings."}
           </span>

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
              onRefresh={refreshInventory}
            />
          )
        )}



        {/* INVENTORY PAGE */}
        {activePage === 'inventory' && (
          <>
            {notice && (
              <p className="rt2-ok" role="status" onClick={() => setNotice('')}>{notice}</p>
            )}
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
              <DeviceDetails
                details={selectedDevice}
                onClose={() => setSelectedDevice(null)}
                onMoved={refreshInventory}
                onUpdated={() => {
                  // Reload the list and this device so the new values and history show.
                  const id = selectedDevice.device.device_id
                  setRefreshKey(value => value + 1)
                  setHistoryToken(value => value + 1)
                  viewDevice(id)
                }}
                onDeleted={message => {
                  setNotice(message || 'Device deleted.')
                  refreshInventory()
                }}
                recordType={mode}
                historyToken={historyToken}
              />
            )}
          </>
        )}

        {/* ADD DEVICE PAGE */}

         {activePage === 'add' && (

          <>
            <section className="welcome">
              <h2>Add New Product</h2>
              <p>
                Scan the box label with your camera
                or enter details manually.
              </p>
            </section>

               <AddDevice
                onSaved={refreshInventory}
                 recordType={mode}
                 />
                </>
         )}

        {/* RECORD SALE PAGE */}
        {activePage === 'sales' && (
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
               recordType={mode}
              />
              </>
              )}

        {/* VOICE ASSISTANT - FUTURE FEATURE */}


{activePage === 'voice' && (
  <VoiceAssistant
    devices={devices}
    recordType={mode}
  />
)}



        {/* DEAL CHECK — read-only analysis of the selected business mode */}
        {activePage === 'deal' && (
          <DealCheck key={mode} recordType={mode} />
        )}
      </main>
    </div>
  )
}

export default App
