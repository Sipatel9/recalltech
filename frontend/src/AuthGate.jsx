import { useEffect, useState } from 'react'
import './AuthGate.css'

export default function AuthGate({ children }) {
  const [status, setStatus] = useState('checking')
  const [username, setUsername] = useState('owner')
  const [password, setPassword] = useState('')
  const [signedInUser, setSignedInUser] = useState('')
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    async function checkSession() {
      try {
        const response = await fetch('/api/auth/me', {
          credentials: 'include',
          signal: controller.signal,
          cache: 'no-store',
        })
        if (!response.ok) throw new Error('Unable to verify the login session.')
        const data = await response.json()
        if (controller.signal.aborted) return
        setSignedInUser(data.authenticated ? data.username || 'owner' : '')
        setStatus(data.authenticated ? 'signedIn' : 'signedOut')
      } catch (err) {
        if (controller.signal.aborted) return
        setStatus('signedOut')
        setError('Cannot contact RecallTech. Check that the backend is running.')
      }
    }
    checkSession()
    return () => controller.abort()
  }, [])

  async function signIn(event) {
    event.preventDefault()
    if (working) return
    setWorking(true)
    setError('')
    try {
      const response = await fetch('/api/auth/login', {
        method: 'POST',
        credentials: 'include',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.trim(), password }),
      })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) {
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Unable to sign in.')
      }
      setPassword('')
      setSignedInUser(data.username || username.trim())
      setStatus('signedIn')
    } catch (err) {
      setError(err.message || 'Unable to sign in.')
    } finally {
      setWorking(false)
    }
  }

  async function signOut() {
    if (working) return
    setWorking(true)
    setError('')
    try {
      const response = await fetch('/api/auth/logout', {
        method: 'POST',
        credentials: 'include',
      })
      if (!response.ok) throw new Error('Unable to sign out. Please try again.')
      setSignedInUser('')
      setPassword('')
      setStatus('signedOut')
    } catch (err) {
      setError(err.message || 'Unable to sign out.')
    } finally {
      setWorking(false)
    }
  }

  if (status === 'checking') {
    return <div className="rt-login-loading" role="status">Checking your RecallTech session…</div>
  }

  if (status === 'signedIn') {
    return (
      <div className="rt-auth-app">
        <div className="rt-auth-sessionbar">
          <span><span className="rt-auth-online-dot" /> Signed in as <strong>{signedInUser}</strong></span>
          <button type="button" onClick={signOut} disabled={working}>
            {working ? 'Signing out…' : 'Sign out'}
          </button>
        </div>
        {error && <p className="rt-auth-inline-error" role="alert">{error}</p>}
        {children}
      </div>
    )
  }

  return (
    <main className="rt-login-page">
      <div className="rt-login-shell">
        <section className="rt-login-brand" aria-label="RecallTech introduction">
          <div className="rt-login-mark">R</div>
          <div className="rt-login-brand-copy">
            <div className="rt-login-eyebrow">RECALLTECH · SECURE ACCESS</div>
            <h1>Everything in its place.<br /><span>Your business in control.</span></h1>
            <p>Manage your electronics inventory, sales and invoices from one connected workspace.</p>
          </div>
          <div className="rt-login-orbit rt-login-orbit-one" aria-hidden="true" />
          <div className="rt-login-orbit rt-login-orbit-two" aria-hidden="true" />
          <div className="rt-login-brand-footer">A smarter way to manage electronics.</div>
        </section>
        <section className="rt-login-form-panel">
          <div className="rt-login-form-wrap">
            <span className="rt-login-welcome">WELCOME BACK</span>
            <h2>Sign in to RecallTech</h2>
            <p className="rt-login-subtitle">Enter your account details to continue.</p>
            <form onSubmit={signIn} className="rt-login-form">
              <label htmlFor="rt-login-username">Username</label>
              <input
                id="rt-login-username"
                type="text"
                autoComplete="username"
                value={username}
                maxLength={100}
                onChange={event => setUsername(event.target.value)}
                disabled={working}
                required
              />
              <label htmlFor="rt-login-password">Password</label>
              <input
                id="rt-login-password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={event => setPassword(event.target.value)}
                disabled={working}
                required
              />
              {error && <p className="rt-login-error" role="alert">{error}</p>}
              <button className="rt-login-submit" type="submit" disabled={working}>
                {working ? 'Signing in…' : 'Sign in securely'} <span aria-hidden="true">→</span>
              </button>
            </form>
            <p className="rt-login-footnote">Private owner access · Keep your password confidential</p>
          </div>
        </section>
      </div>
    </main>
  )
}
