import Dashboard from './Dashboard'

// Same premium dashboard layout in Demo and Real Business modes.
// App.jsx already supplies only the selected mode's inventory devices.
// The shared finance panel separately requests reports scoped to 'real'.
export default function RealBusinessOverview({
  devices = [],
  loading = false,
  error = '',
  onNavigate,
  onRefresh
}) {
  return (
    <Dashboard
      devices={devices}
      loading={loading}
      error={error}
      onNavigate={onNavigate}
      onRefresh={onRefresh}
      recordType="real"
    />
  )
}
