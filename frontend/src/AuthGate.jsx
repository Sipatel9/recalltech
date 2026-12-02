import { useEffect, useState } from 'react'
import QRCode from 'qrcode'
import './AuthGate.css'
import './AuthGateTwoStep.css'

// Turn any FastAPI error (string or validation list) into one readable line.
function errorText(data, fallback) {
  if (typeof data?.detail === 'string') return data.detail
  if (Array.isArray(data?.detail) && data.detail.length) {
    const first = data.detail[0]
    const field = Array.isArray(first.loc) ? first.loc[first.loc.length - 1] : ''
    if (field === 'password') return 'Password: use at least 10 characters with letters and numbers.'
    if (field === 'username') return 'Username: 3-30 characters, letters, numbers, dot, dash or underscore.'
    if (field === 'full_name') return 'Please enter your full name.'
    if (field === 'code') return 'Enter the 6-digit code from your authenticator app.'
    return first.msg || fallback
  }
  return fallback
}

async function postJson(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body ?? {}),
  })
  const data = await response.json().catch(() => ({}))
  if (response.status === 429) throw new Error('Too many attempts. Please wait a minute and try again.')
  if (!response.ok) throw new Error(errorText(data, 'Something went wrong. Please try again.'))
  return data
}

function groupKey(secret) {
  return (secret || '').replace(/(.{4})/g, '$1 ').trim()
}

function UsersPanel({ onClose }) {
  const [users, setUsers] = useState([])
  const [loading, setLoading] = useState(true)
  const [busyId, setBusyId] = useState(null)
  const [error, setError] = useState('')

  async function load() {
    setError('')
    try {
      const response = await fetch('/api/auth/users', { credentials: 'include', cache: 'no-store' })
      const data = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(errorText(data, 'Unable to load accounts.'))
      setUsers(data.users || [])
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  async function act(user, action) {
    const questions = {
      disable: `Disable ${user.full_name || user.username}? They will be signed out straight away.`,
      reset_2fa: `Reset two-step login for ${user.full_name || user.username}? They will set it up again at their next sign-in (use this if they lost their phone).`,
      delete: `Delete the account request from ${user.full_name || user.username}?`,
    }
    if (questions[action] && !window.confirm(questions[action])) return
    setBusyId(user.user_id)
    setError('')
    try {
      await postJson(`/api/auth/users/${user.user_id}/${action}`)
      await load()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusyId(null)
    }
  }

  const label = { pending: 'Waiting for approval', active: 'Active', disabled: 'Disabled' }

  return (
    <div className="rt-users-backdrop" role="dialog" aria-modal="true" aria-label="Manage users">
      <div className="rt-users-panel">
        <div className="rt-users-head">
          <div>
            <span className="rt-login-welcome">OWNER</span>
            <h3>Manage users</h3>
            <p>New sign-ups can't use RecallTech until you approve them. Everyone signs in with a code from their authenticator app.</p>
          </div>
          <button type="button" className="rt-users-close" onClick={onClose} aria-label="Close">×</button>
        </div>
        {error && <p className="rt-login-error" role="alert">{error}</p>}
        {loading ? <p className="rt-users-empty">Loading accounts…</p> : (
          <ul className="rt-users-list">
            {users.map(user => (
              <li key={user.user_id} className={`rt-users-item rt-users-${user.status}`}>
                <div className="rt-users-who">
                  <strong>{user.full_name || user.username}</strong>
                  <span>@{user.username} · {user.role === 'owner' ? 'Owner' : 'Staff'}</span>
                  <span className="rt-users-status">
                    {label[user.status] || user.status}
                    {user.status === 'active' && (user.two_step ? ' · two-step on' : ' · two-step not set up yet')}
                  </span>
                </div>
                {user.role !== 'owner' && (
                  <div className="rt-users-actions">
                    {user.status !== 'active' && (
                      <button type="button" className="rt-users-approve" disabled={busyId === user.user_id} onClick={() => act(user, 'approve')}>
                        {user.status === 'pending' ? 'Approve' : 'Enable'}
                      </button>
                    )}
                    {user.status === 'active' && (
                      <>
                        <button type="button" disabled={busyId === user.user_id} onClick={() => act(user, 'reset_2fa')}>Reset two-step</button>
                        <button type="button" className="rt-users-danger" disabled={busyId === user.user_id} onClick={() => act(user, 'disable')}>Disable</button>
                      </>
                    )}
                    {user.status !== 'active' && (
                      <button type="button" className="rt-users-danger" disabled={busyId === user.user_id} onClick={() => act(user, 'delete')}>Delete</button>
                    )}
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  )
}

export default function AuthGate({ children }) {
  // checking | signedOut | signup | signupDone | twoStep | setupTwoStep | signedIn
  const [status, setStatus] = useState('checking')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [fullName, setFullName] = useState('')
  const [newUsername, setNewUsername] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [code, setCode] = useState('')
  const [challenge, setChallenge] = useState('')
  const [setup, setSetup] = useState(null) // { secret, otpauth_uri }
  const [qrImage, setQrImage] = useState('')
  const [account, setAccount] = useState(null) // { username, full_name, role }
  const [showUsers, setShowUsers] = useState(false)
  const [working, setWorking] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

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
        if (data.authenticated) {
          setAccount(data)
          setStatus('signedIn')
        } else {
          setStatus('signedOut')
        }
      } catch (err) {
        if (controller.signal.aborted) return
        setStatus('signedOut')
        setError('Cannot contact RecallTech. Check that the backend is running.')
      }
    }
    checkSession()
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!setup?.otpauth_uri) { setQrImage(''); return }
    let cancelled = false
    QRCode.toDataURL(setup.otpauth_uri, { width: 220, margin: 1 })
      .then(url => { if (!cancelled) setQrImage(url) })
      .catch(() => { if (!cancelled) setQrImage('') })
    return () => { cancelled = true }
  }, [setup])

  function go(next) {
    setError('')
    setNotice('')
    setCode('')
    setStatus(next)
  }

  async function run(task) {
    if (working) return
    setWorking(true)
    setError('')
    try {
      await task()
    } catch (err) {
      setError(err.message || 'Something went wrong. Please try again.')
    } finally {
      setWorking(false)
    }
  }

  function signIn(event) {
    event.preventDefault()
    run(async () => {
      const data = await postJson('/api/auth/login', { username: username.trim(), password })
      setPassword('')
      setChallenge(data.challenge)
      if (data.step === 'setup_2fa') {
        setSetup({ secret: data.secret, otpauth_uri: data.otpauth_uri })
        go('setupTwoStep')
      } else {
        setSetup(null)
        go('twoStep')
      }
    })
  }

  function verifyCode(event) {
    event.preventDefault()
    run(async () => {
      const data = await postJson('/api/auth/2fa', { challenge, code: code.replace(/\D/g, '') })
      setChallenge('')
      setSetup(null)
      setCode('')
      const me = await fetch('/api/auth/me', { credentials: 'include', cache: 'no-store' })
        .then(r => r.json()).catch(() => null)
      setAccount(me?.authenticated ? me : { username: data.username, role: data.role })
      setStatus('signedIn')
    })
  }

  function signUp(event) {
    event.preventDefault()
    if (newPassword !== confirmPassword) {
      setError('The two passwords do not match.')
      return
    }
    run(async () => {
      const data = await postJson('/api/auth/signup', {
        full_name: fullName.trim(),
        username: newUsername.trim(),
        password: newPassword,
      })
      setNewPassword('')
      setConfirmPassword('')
      setUsername(data.username || newUsername.trim())
      go('signupDone')
    })
  }

  function signOut() {
    run(async () => {
      const response = await fetch('/api/auth/logout', { method: 'POST', credentials: 'include' })
      if (!response.ok) throw new Error('Unable to sign out. Please try again.')
      setAccount(null)
      setShowUsers(false)
      setPassword('')
      go('signedOut')
    })
  }

  if (status === 'checking') {
    return <div className="rt-login-loading" role="status">Checking your RecallTech session…</div>
  }

  if (status === 'signedIn') {
    return (
      <div className="rt-auth-app">
        <div className="rt-auth-sessionbar">
          <span>
            <span className="rt-auth-online-dot" /> Signed in as <strong>{account?.full_name || account?.username}</strong>
            {account?.role === 'owner' ? ' (owner)' : ''}
          </span>
          {account?.role === 'owner' && (
            <button type="button" onClick={() => setShowUsers(true)} disabled={working}>Manage users</button>
          )}
          <button type="button" onClick={signOut} disabled={working}>
            {working ? 'Signing out…' : 'Sign out'}
          </button>
        </div>
        {error && <p className="rt-auth-inline-error" role="alert">{error}</p>}
        {showUsers && <UsersPanel onClose={() => setShowUsers(false)} />}
        {children}
      </div>
    )
  }

  let panel

  if (status === 'signup') {
    panel = (
      <>
        <span className="rt-login-welcome">NEW ACCOUNT</span>
        <h2>Create your account</h2>
        <p className="rt-login-subtitle">The owner will approve your account before you can sign in.</p>
        <form onSubmit={signUp} className="rt-login-form">
          <label htmlFor="rt-signup-name">Full name</label>
          <input id="rt-signup-name" type="text" autoComplete="name" value={fullName} maxLength={100}
            onChange={e => setFullName(e.target.value)} disabled={working} required minLength={2} />
          <label htmlFor="rt-signup-username">Username</label>
          <input id="rt-signup-username" type="text" autoComplete="username" autoCapitalize="none" value={newUsername}
            maxLength={30} onChange={e => setNewUsername(e.target.value)} disabled={working} required minLength={3} />
          <label htmlFor="rt-signup-password">Password</label>
          <input id="rt-signup-password" type="password" autoComplete="new-password" value={newPassword}
            onChange={e => setNewPassword(e.target.value)} disabled={working} required minLength={10} maxLength={128} />
          <p className="rt-login-hint">At least 10 characters, with letters and numbers.</p>
          <label htmlFor="rt-signup-confirm">Confirm password</label>
          <input id="rt-signup-confirm" type="password" autoComplete="new-password" value={confirmPassword}
            onChange={e => setConfirmPassword(e.target.value)} disabled={working} required minLength={10} maxLength={128} />
          {error && <p className="rt-login-error" role="alert">{error}</p>}
          <button className="rt-login-submit" type="submit" disabled={working}>
            {working ? 'Creating account…' : 'Create account'} <span aria-hidden="true">→</span>
          </button>
        </form>
        <p className="rt-login-switch">Already have an account? <button type="button" onClick={() => go('signedOut')}>Sign in</button></p>
      </>
    )
  } else if (status === 'signupDone') {
    panel = (
      <>
        <span className="rt-login-welcome">ALMOST THERE</span>
        <h2>Account created</h2>
        <p className="rt-login-subtitle">
          Your account <strong>@{username}</strong> is waiting for the owner's approval.
          Once approved, sign in and you'll set up two-step login with an authenticator app.
        </p>
        <button className="rt-login-submit" type="button" onClick={() => go('signedOut')}>
          Back to sign in <span aria-hidden="true">→</span>
        </button>
      </>
    )
  } else if (status === 'twoStep') {
    panel = (
      <>
        <span className="rt-login-welcome">TWO-STEP LOGIN</span>
        <h2>Enter your code</h2>
        <p className="rt-login-subtitle">Open your authenticator app and enter the 6-digit code for RecallTech.</p>
        <form onSubmit={verifyCode} className="rt-login-form">
          <label htmlFor="rt-2fa-code">6-digit code</label>
          <input id="rt-2fa-code" className="rt-login-code" type="text" inputMode="numeric" autoComplete="one-time-code"
            pattern="[0-9 ]*" maxLength={7} value={code} onChange={e => setCode(e.target.value)}
            disabled={working} required autoFocus placeholder="123 456" />
          {error && <p className="rt-login-error" role="alert">{error}</p>}
          <button className="rt-login-submit" type="submit" disabled={working}>
            {working ? 'Checking…' : 'Verify and sign in'} <span aria-hidden="true">→</span>
          </button>
        </form>
        <p className="rt-login-switch">Lost your phone? Ask the owner to reset your two-step login. <button type="button" onClick={() => go('signedOut')}>Back</button></p>
      </>
    )
  } else if (status === 'setupTwoStep') {
    panel = (
      <>
        <span className="rt-login-welcome">ONE-TIME SETUP</span>
        <h2>Turn on two-step login</h2>
        <ol className="rt-setup-steps">
          <li>Install <strong>Google Authenticator</strong> or <strong>Microsoft Authenticator</strong> on your phone (free).</li>
          <li>
            Add RecallTech to it:
            <div className="rt-setup-add">
              {qrImage && <img src={qrImage} alt="QR code to add RecallTech to your authenticator app" width="180" height="180" />}
              <div className="rt-setup-key">
                <span>Scan the QR code, or on this phone tap:</span>
                <a className="rt-setup-link" href={setup?.otpauth_uri}>Add to authenticator app</a>
                <span>or type this key:</span>
                <code>{groupKey(setup?.secret)}</code>
              </div>
            </div>
          </li>
          <li>Enter the 6-digit code the app shows:</li>
        </ol>
        <form onSubmit={verifyCode} className="rt-login-form">
          <input id="rt-setup-code" className="rt-login-code" type="text" inputMode="numeric" autoComplete="one-time-code"
            pattern="[0-9 ]*" maxLength={7} value={code} onChange={e => setCode(e.target.value)}
            disabled={working} required placeholder="123 456" aria-label="6-digit code" />
          {error && <p className="rt-login-error" role="alert">{error}</p>}
          <button className="rt-login-submit" type="submit" disabled={working}>
            {working ? 'Checking…' : 'Turn on and sign in'} <span aria-hidden="true">→</span>
          </button>
        </form>
        <p className="rt-login-switch">This page expires after 5 minutes. <button type="button" onClick={() => go('signedOut')}>Start again</button></p>
      </>
    )
  } else {
    panel = (
      <>
        <span className="rt-login-welcome">WELCOME BACK</span>
        <h2>Sign in to RecallTech</h2>
        <p className="rt-login-subtitle">Enter your account details to continue.</p>
        {notice && <p className="rt-login-notice">{notice}</p>}
        <form onSubmit={signIn} className="rt-login-form">
          <label htmlFor="rt-login-username">Username</label>
          <input id="rt-login-username" type="text" autoComplete="username" autoCapitalize="none" value={username}
            maxLength={100} onChange={e => setUsername(e.target.value)} disabled={working} required />
          <label htmlFor="rt-login-password">Password</label>
          <input id="rt-login-password" type="password" autoComplete="current-password" value={password}
            onChange={e => setPassword(e.target.value)} disabled={working} required />
          {error && <p className="rt-login-error" role="alert">{error}</p>}
          <button className="rt-login-submit" type="submit" disabled={working}>
            {working ? 'Signing in…' : 'Sign in securely'} <span aria-hidden="true">→</span>
          </button>
        </form>
        <p className="rt-login-switch">New to RecallTech? <button type="button" onClick={() => go('signup')}>Create an account</button></p>
        <p className="rt-login-footnote">Protected with two-step login · Keep your password confidential</p>
      </>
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
          <div className="rt-login-form-wrap">{panel}</div>
        </section>
      </div>
    </main>
  )
}
