import { useCallback, useEffect, useState } from 'react'
import Workspace from './App.jsx'
import { call, clearAuthSession, getStoredUser, getToken, setAuthSession, setUnauthorizedHandler, updateStoredUser } from './api.js'

const count = (p, test) => (p.data?.items || []).filter(test).length
const openCount = p => count(p, i => i.status === 'unclear' || i.status === 'missing' || i.status === 'conflicting')
const clashesCount = p =>
  (p.data?.review?.conflicts?.length || 0) +
  (p.data?.contradictions?.filter(c => !c.resolved).length || 0) +
  count(p, i => i.status === 'conflicting')

function ConfirmModal({ dialog, onClose }) {
  useEffect(() => {
    if (!dialog) return
    const onKey = e => { if (e.key === 'Escape') onClose() }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [dialog, onClose])

  if (!dialog) return null
  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="confirm-title">
      <div className="panel modal-card">
        <h2 id="confirm-title">Confirm Action</h2>
        <p>{dialog.message}</p>
        <div className="inline-actions">
          <button
            type="button"
            className="primary danger-solid"
            onClick={() => {
              const fn = dialog.onConfirm
              onClose()
              fn()
            }}
          >
            Confirm
          </button>
          <button type="button" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </div>
  )
}

function SharedView({ token }) {
  const [data, setData] = useState(null)
  const [err, setErr] = useState('')
  useEffect(() => {
    call(`/api/shared/${token}`).then(setData).catch(e => setErr(e.message))
  }, [token])

  if (err) return <main className="panel auth"><h1>reasonX <span>AI</span></h1><p className="toast-inline error">{err}</p><a href="#/">Go to app</a></main>
  if (!data) return <main className="panel auth"><span className="spin" /> Loading shared brief…</main>

  return (
    <main className="shared-page">
      <div className="panel-head">
        <div>
          <h1>{data.name}</h1>
          <p className="hint">Shared read-only brief • Type: {data.project_type} • Status: {data.status}</p>
        </div>
        <button className="primary" onClick={() => window.print()}>Print / Save PDF</button>
      </div>
      <div className="panel">
        <pre>{data.brief_text}</pre>
      </div>
    </main>
  )
}

function Auth({ onDone, notify }) {
  const [mode, setMode] = useState('login') // login | register | forgot | reset
  const [busy, setBusy] = useState(false)
  const [email, setEmail] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [remember, setRemember] = useState(false)
  const [resetToken, setResetToken] = useState('')
  const [devResetToken, setDevResetToken] = useState('')
  const [authError, setAuthError] = useState('')
  const [authSuccess, setAuthSuccess] = useState('')

  function switchMode(nextMode) {
    setAuthError('')
    setAuthSuccess('')
    if (nextMode === 'forgot' || nextMode === 'reset') {
      setPassword('')
      setConfirmPassword('')
    }
    setMode(nextMode)
  }

  async function submit(e) {
    e.preventDefault()
    if (busy) return
    setAuthError('')
    setAuthSuccess('')
    const cleanEmail = email.trim()
    if ((mode === 'login' || mode === 'register' || mode === 'forgot') && !/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(cleanEmail)) {
      const msg = 'Please enter a valid email address.'
      setAuthError(msg)
      return
    }
    if (mode === 'login' && !password) {
      setAuthError('Please enter your password.')
      return
    }
    if ((mode === 'register' || mode === 'reset') && password.trim().length < 8) {
      setAuthError('Password must be at least 8 non-space characters.')
      return
    }
    if (mode === 'register' && password !== confirmPassword) {
      const msg = 'Passwords do not match.'
      setAuthError(msg)
      notify(msg, true)
      return
    }
    setBusy(true)
    try {
      if (mode === 'login' || mode === 'register') {
        const body = mode === 'register' ? { email: cleanEmail, password, name: name.trim() } : { email: cleanEmail, password }
        const res = await call(`/api/${mode}`, body)
        setAuthSession(res.token, res.user, remember)
        onDone(res.user)
      } else if (mode === 'forgot') {
        const res = await call('/api/auth/forgot-password', { email: cleanEmail })
        notify(res.message)
        if (res.dev_reset_token) {
          setDevResetToken(res.dev_reset_token)
          setResetToken(res.dev_reset_token)
        } else {
          setDevResetToken('')
        }
        switchMode('reset')
        setAuthSuccess(res.message)
      } else if (mode === 'reset') {
        const res = await call('/api/auth/reset-password', { token: resetToken.trim(), new_password: password })
        notify(res.message)
        setPassword('')
        setResetToken('')
        setDevResetToken('')
        switchMode('login')
        setAuthSuccess(res.message)
      }
    } catch (err) {
      setAuthError(err.message)
      notify(err.message, true)
    } finally {
      setBusy(false)
    }
  }

  const badgeText = mode === 'login'
    ? 'Welcome Back'
    : mode === 'register'
      ? 'Create Account'
      : 'Password Recovery'

  const subtitleText = mode === 'login'
    ? 'Sign in to continue your journey'
    : mode === 'register'
      ? 'Create your account to start clarifying briefs'
      : mode === 'forgot'
        ? 'Enter your email to receive a reset token'
        : 'Enter your token and choose a new password'

  return (
    <div className="auth-stage">
      <div className="auth-card">
        <div className="auth-hero">
          <img className="auth-hero-art" src="/hero-robot.jpg" alt="" aria-hidden="true" />
          <div className="auth-hero-overlay" />
          <div className="auth-hero-content">
            <div className="auth-brand">
              <div className="auth-logo-mark" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8">
                  <path d="M9.5 4.5a3.5 3.5 0 0 0-3.5 3.5c0 .5.1 1 .3 1.4A3 3 0 0 0 4 12.3a3 3 0 0 0 2.1 2.9 3.5 3.5 0 0 0 3.4 4.3h1V4.5h-1Z" />
                  <path d="M14.5 4.5a3.5 3.5 0 0 1 3.5 3.5c0 .5-.1 1-.3 1.4A3 3 0 0 1 20 12.3a3 3 0 0 1-2.1 2.9 3.5 3.5 0 0 1-3.4 4.3h-1V4.5h1Z" />
                  <circle cx="9" cy="10" r="1" fill="currentColor" />
                  <circle cx="15" cy="10" r="1" fill="currentColor" />
                  <circle cx="15" cy="14" r="1" fill="currentColor" />
                </svg>
              </div>
              <div>
                <div className="auth-brand-title">reasonX <span>AI</span></div>
                <div className="auth-brand-sub">AI-Powered Project Requirement Clarification System</div>
              </div>
            </div>

            <div className="auth-hero-copy">
              <h2>
                Think Better.<br />
                <span className="grad-text-light">Learn Smarter.</span><br />
                Grow Faster.
              </h2>
              <p>
                Turn vague project requests into clear, actionable briefs with the power of AI.
              </p>
            </div>

            <div className="auth-features">
              <div className="auth-feat">
                <span className="feat-icon" aria-hidden="true">⚡</span>
                <span>AI-Powered<br />Reasoning</span>
              </div>
              <div className="auth-feat">
                <span className="feat-icon" aria-hidden="true">🚀</span>
                <span>Source-Verified<br />Requirements</span>
              </div>
              <div className="auth-feat">
                <span className="feat-icon" aria-hidden="true">💡</span>
                <span>Intelligent<br />Brief Clarity</span>
              </div>
            </div>

            <div className="auth-tagline">Your Ideas. Our AI.</div>
          </div>
        </div>

        <form className="auth-form-panel" onSubmit={submit}>
          <div className="auth-pill-wrap">
            <span className="auth-welcome-pill">✦ {badgeText}</span>
          </div>

          <div className="auth-heading">
            <h1>Welcome to <span className="grad-text">ReasonX AI</span></h1>
            <p>{subtitleText}</p>
          </div>

          {mode === 'register' && (
            <div className="input-pill">
              <span className="input-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
              </span>
              <input
                aria-label="Full name"
                name="name"
                type="text"
                maxLength={120}
                placeholder="Enter your full name (optional)"
                value={name}
                onChange={e => setName(e.target.value)}
              />
            </div>
          )}

          {(mode === 'login' || mode === 'register' || mode === 'forgot') && (
            <div className="input-pill">
              <span className="input-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-10 6L2 7"/></svg>
              </span>
              <input
                aria-label="Email"
                name="email"
                type="email"
                required
                value={email}
                onChange={e => setEmail(e.target.value)}
                placeholder="Enter your email address"
              />
            </div>
          )}

          {mode === 'reset' && (
            <>
              {devResetToken && (
                <p className="banner">Local dev mode (no SMTP): single-use reset token pre-filled below.</p>
              )}
              <div className="input-pill">
                <span className="input-icon" aria-hidden="true">
                  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>
                </span>
                <input
                  aria-label="Reset token"
                  name="token"
                  type="text"
                  required
                  value={resetToken}
                  onChange={e => setResetToken(e.target.value)}
                  placeholder="Paste single-use reset token"
                />
              </div>
            </>
          )}

          {(mode === 'login' || mode === 'register' || mode === 'reset') && (
            <div className="input-pill">
              <span className="input-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
              </span>
              <input
                aria-label="Password"
                name="password"
                type={showPw ? 'text' : 'password'}
                minLength={mode === 'login' ? 1 : 8}
                maxLength={128}
                required
                value={password}
                onChange={e => setPassword(e.target.value)}
                placeholder={mode === 'reset' ? 'Enter new password (8+ chars)' : 'Enter your password'}
              />
              <button
                type="button"
                className="pw-eye"
                aria-label={showPw ? 'Hide password' : 'Show password'}
                onClick={() => setShowPw(v => !v)}
              >
                {showPw ? '🙈' : '👁'}
              </button>
            </div>
          )}

          {mode === 'register' && (
            <div className="input-pill">
              <span className="input-icon" aria-hidden="true">
                <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><rect x="3" y="11" width="18" height="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>
              </span>
              <input
                aria-label="Confirm password"
                name="confirmPassword"
                type={showPw ? 'text' : 'password'}
                minLength={8}
                maxLength={128}
                required
                value={confirmPassword}
                onChange={e => setConfirmPassword(e.target.value)}
                placeholder="Confirm your password"
              />
            </div>
          )}

          {mode === 'login' && (
            <div className="auth-row-between">
              <label className="remember-check">
                <input
                  type="checkbox"
                  checked={remember}
                  onChange={e => setRemember(e.target.checked)}
                />
                <span>Remember me</span>
              </label>
              <button type="button" className="auth-link" onClick={() => switchMode('forgot')}>
                Forgot password?
              </button>
            </div>
          )}

          {authSuccess && (
            <div className="auth-success-box" role="status">
              <span>{authSuccess}</span>
            </div>
          )}

          {authError && (
            <div className="auth-error-box" role="alert">
              <span>{authError}</span>
              <div className="auth-error-actions">
                {mode === 'login' && (
                  <button type="button" className="auth-link" onClick={() => switchMode('forgot')}>
                    Reset password
                  </button>
                )}
                {mode === 'register' && authError.toLowerCase().includes('already') && (
                  <>
                    <button type="button" className="auth-link" onClick={() => switchMode('login')}>
                      Go to login
                    </button>
                    <button type="button" className="auth-link" onClick={() => switchMode('forgot')}>
                      Reset password
                    </button>
                  </>
                )}
              </div>
            </div>
          )}

          <button className="auth-submit-btn" disabled={busy} type="submit">
            {busy ? 'Please wait…'
              : mode === 'login' ? '→ Login'
                : mode === 'register' ? 'Create account'
                  : mode === 'forgot' ? 'Send reset token'
                    : 'Set new password'}
          </button>

          <div className="auth-divider"><span>or</span></div>

          {mode === 'login' ? (
            <button type="button" className="auth-alt-btn" onClick={() => switchMode('register')}>
              👤 Register instead
            </button>
          ) : (
            <button type="button" className="auth-alt-btn" onClick={() => switchMode('login')}>
              ← Back to Login
            </button>
          )}

          {mode === 'forgot' && (
            <button type="button" className="auth-link center-link" onClick={() => switchMode('reset')}>
              Already have a reset token?
            </button>
          )}

          <p className="auth-footer-note">
            {mode === 'login' ? (
              <>
                New to ReasonX AI?{' '}
                <button type="button" className="auth-link" onClick={() => switchMode('register')}>
                  Create an account ›
                </button>
              </>
            ) : (
              <>
                Already have an account?{' '}
                <button type="button" className="auth-link" onClick={() => switchMode('login')}>
                  Sign in ›
                </button>
              </>
            )}
          </p>
        </form>
      </div>
    </div>
  )
}

export default function Shell() {
  const [hash, setHash] = useState(() => window.location.hash || '')
  useEffect(() => {
    const onHash = () => setHash(window.location.hash || '')
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const [authed, setAuthed] = useState(!!getToken())
  const [user, setUser] = useState(() => getStoredUser())
  const [view, setView] = useState({ page: 'dashboard', key: Date.now() })
  const [dash, setDash] = useState(null)
  const [list, setList] = useState(null)
  const [query, setQuery] = useState('')
  const [filter, setFilter] = useState('all')
  const [typeFilter, setTypeFilter] = useState('all')
  const [toast, setToast] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [info, setInfo] = useState(null)
  const [confirmDialog, setConfirmDialog] = useState(null)

  const notify = useCallback((text, error = false) => setToast({ text, error }), [])
  const askConfirm = useCallback((message, onConfirm) => setConfirmDialog({ message, onConfirm }), [])

  useEffect(() => {
    setUnauthorizedHandler(msg => {
      setAuthed(false)
      setUser(null)
      notify(msg, true)
    })
  }, [notify])

  const loadAll = useCallback(() => {
    call('/api/dashboard').then(setDash).catch(() => {})
    call('/api/projects').then(setList).catch(e => notify(e.message, true))
  }, [notify])

  useEffect(() => {
    call('/api/health').then(setInfo).catch(e => notify(e.message, true))
  }, [notify])

  useEffect(() => {
    if (!authed) return
    let cancelled = false
    call('/api/auth/me')
      .then(u => {
        if (cancelled) return
        setUser(u)
        updateStoredUser(u)
      })
      .catch(e => {
        if (!cancelled && e.message) notify(e.message, true)
      })
    loadAll()

    // Restore project on browser refresh if hash is #/project/<id>
    const m = window.location.hash.match(/^#\/project\/(\d+)$/)
    if (m) {
      call(`/api/projects/${m[1]}`)
        .then(p => { if (!cancelled) setView({ page: 'work', project: p, key: Date.now() }) })
        .catch(() => { if (!cancelled) window.location.hash = '#/dashboard' })
    }
    return () => { cancelled = true }
  }, [authed, loadAll, notify])

  useEffect(() => {
    if (!toast) return
    const t = setTimeout(() => setToast(null), 4500)
    return () => clearTimeout(t)
  }, [toast])

  // Check shared route first
  const shareMatch = hash.match(/^#\/shared\/([^/]+)$/)
  if (shareMatch) {
    return <SharedView token={shareMatch[1]} />
  }

  const toastEl = toast && (
    <div className={`toast ${toast.error ? 'error' : ''}`} role="status">
      <span>{toast.text}</span>
      <button type="button" className="toast-close" aria-label="Dismiss notification" onClick={() => setToast(null)}>×</button>
    </div>
  )

  if (!authed) {
    return (
      <>
        {toastEl}
        <Auth
          notify={notify}
          onDone={u => {
            setUser(u || null)
            setAuthed(true)
            setView({ page: 'dashboard', key: Date.now() })
          }}
        />
      </>
    )
  }

  const navigate = (page, project = null) => {
    const doMove = () => {
      setDirty(false)
      if (page === 'work' && !project?.id) {
        localStorage.removeItem(`reasonx_draft_${user?.id || 'anon'}_new`)
      }
      if (page === 'work' && project?.id) {
        window.location.hash = `#/project/${project.id}`
        call(`/api/projects/${project.id}`)
          .then(full => setView({ page: 'work', project: full, key: Date.now() }))
          .catch(() => setView({ page: 'work', project, key: Date.now() }))
      } else {
        window.location.hash = `#/${page}`
        setView({ page, project, key: Date.now() })
      }
    }
    if (dirty) {
      askConfirm('You have unsaved changes (automatically backed up as a local draft). Leave this screen?', doMove)
      return
    }
    doMove()
  }

  async function logout() {
    const doLogout = async () => {
      await call('/api/logout', {}).catch(() => {})
      clearAuthSession()
      setAuthed(false)
      setUser(null)
      setList(null)
      setDash(null)
      window.location.hash = ''
    }
    if (dirty) {
      askConfirm('You have unsaved work. Log out anyway?', doLogout)
      return
    }
    await doLogout()
  }

  function removeProject(p) {
    askConfirm(`Delete project "${p.name}" permanently? This cannot be undone.`, async () => {
      try {
        await call(`/api/projects/${p.id}`, null, 'DELETE')
        notify('Project deleted.')
        loadAll()
      } catch (e) {
        notify(e.message, true)
      }
    })
  }

  const allProjects = list || []
  const filteredProjects = allProjects.filter(p => {
    const q = query.trim().toLowerCase()
    const matchesQuery = !q || `${p.name} ${p.data?.text || ''}`.toLowerCase().includes(q)
    if (!matchesQuery) return false
    if (typeFilter !== 'all' && (p.data?.project_type || p.project_type || 'other') !== typeFilter) return false
    if (filter === 'all') return true
    if (filter === 'pending') return openCount(p) > 0
    if (filter === 'clash') return clashesCount(p) > 0
    return (p.status || 'draft') === filter
  })

  const shownProjects = view.page === 'dashboard' ? (dash?.recent_projects || allProjects.slice(0, 6)) : filteredProjects

  return (
    <div className="shell">
      <ConfirmModal dialog={confirmDialog} onClose={() => setConfirmDialog(null)} />
      <nav className="no-print">
        <div className="brand">
          <strong>reasonX <span>AI</span></strong>
          {user?.email && <small>{user.email}</small>}
        </div>
        {[
          ['dashboard', 'Dashboard'],
          ['projects', 'Projects'],
          ['work', 'New project'],
        ].map(([page, label]) => (
          <button
            key={page}
            className={view.page === page && (page !== 'work' || !view.project) ? 'active' : ''}
            onClick={() => navigate(page)}
          >
            {label}
          </button>
        ))}
        <button className="nav-logout" onClick={logout}>Log out</button>
      </nav>

      <main>
        {toastEl}
        {info && !info.gemini?.configured && (
          <p className="banner warn-banner no-print">
            <span>Gemini API is not configured ({info.gemini?.status || 'unconfigured'}). Add GEMINI_API_KEY in backend/.env for real AI analysis.</span>
          </p>
        )}
        {info && info.database === 'unavailable' && (
          <p className="banner warn-banner no-print">
            Database connection warning: {info.database}. Check backend DATABASE_URL.
          </p>
        )}

        {view.page === 'work' ? (
          <Workspace
            key={view.key}
            project={view.project}
            user={user}
            notify={notify}
            onSaved={loadAll}
            setDirty={setDirty}
            askConfirm={askConfirm}
          />
        ) : (
          <>
            <div className="panel-head">
              <h1>{view.page === 'dashboard' ? 'Dashboard' : 'Projects'}</h1>
              <button className="primary" onClick={() => navigate('work')}>+ New project</button>
            </div>

            {view.page === 'dashboard' ? (
              <>
                <div className="stats">
                  {[
                    ['Total projects', dash?.total_projects ?? allProjects.length],
                    ['Analysed projects', dash?.analysed_projects ?? allProjects.filter(p => p.data?.items).length],
                    ['Confirmed requirements', dash?.confirmed_requirements ?? 0],
                    ['Pending clarifications', dash?.pending_clarifications ?? allProjects.reduce((n, p) => n + openCount(p), 0)],
                    ['Missing requirements', dash?.missing_requirements ?? 0],
                    ['Unresolved contradictions', dash?.unresolved_contradictions ?? allProjects.reduce((n, p) => n + clashesCount(p), 0)],
                  ].map(([label, n]) => (
                    <div className="panel stat-card" key={label}>
                      <b>{n}</b>
                      <span>{label}</span>
                    </div>
                  ))}
                </div>
                <div className="panel-head">
                  <h2>Recent projects</h2>
                  <button onClick={() => navigate('projects')}>View & search all projects</button>
                </div>
              </>
            ) : (
              <div className="toolbar">
                <input
                  aria-label="Search projects"
                  placeholder="Search by project name or client request…"
                  value={query}
                  onChange={e => setQuery(e.target.value)}
                />
                <select aria-label="Filter by status" value={filter} onChange={e => setFilter(e.target.value)}>
                  <option value="all">All statuses</option>
                  <option value="pending">Needs clarification</option>
                  <option value="clash">Has contradictions</option>
                  <option value="draft">Draft</option>
                  <option value="analysed">Analysed</option>
                  <option value="in_review">In Review</option>
                  <option value="finalized">Finalized</option>
                </select>
                <select aria-label="Filter by type" value={typeFilter} onChange={e => setTypeFilter(e.target.value)}>
                  <option value="all">All project types</option>
                  <option value="website">Website</option>
                  <option value="mobile_app">Mobile App</option>
                  <option value="ecommerce">E-Commerce</option>
                  <option value="ai_ml">AI / ML</option>
                  <option value="saas">SaaS</option>
                  <option value="api">API</option>
                  <option value="other">Other</option>
                </select>
              </div>
            )}

            {!list && <p><span className="spin" /> Loading projects…</p>}
            {list && !shownProjects.length && (
              <div className="panel">
                <p>{allProjects.length ? 'No projects match your filters.' : 'No projects saved yet. Create a new project to analyse a client request.'}</p>
              </div>
            )}
            {shownProjects.map(p => (
              <div className="panel project" key={p.id}>
                <div className="project-info">
                  <div className="project-title-row">
                    <b>{p.name}</b>
                    <span className={`badge status-pill-${p.status || 'draft'}`}>{p.status || 'draft'}</span>
                    <span className="chip">{(p.data?.project_type || p.project_type || 'other').replace('_', ' ')}</span>
                  </div>
                  <p className="hint">
                    Updated {new Date(p.updated * 1000).toLocaleString()} • {count(p, i => i.status === 'confirmed' || i.status === 'resolved')} confirmed • {openCount(p)} open • {clashesCount(p)} contradictions
                  </p>
                </div>
                <div className="inline-actions">
                  <button className="primary" onClick={() => navigate('work', p)}>Open</button>
                  <button className="danger-btn" onClick={() => removeProject(p)}>Delete</button>
                </div>
              </div>
            ))}
          </>
        )}
      </main>
    </div>
  )
}
