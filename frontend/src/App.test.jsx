import '@testing-library/jest-dom/vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import Shell from './Shell.jsx'
import { buildStructuredBrief, formatBriefText } from './brief.js'

describe('Structured 12-Section Brief Generator', () => {
  it('generates all 12 sections without inventing missing budget or deadlines', () => {
    const structured = buildStructuredBrief({
      name: 'Bakery Shop',
      projectType: 'ecommerce',
      text: 'Build a bakery shop with login',
      items: [
        { id: '1', point: 'User login', status: 'confirmed', category: 'functional', quote: 'login', source: 0, origin: 'ai' },
        { id: '2', point: 'Attractive UI', status: 'unclear', category: 'non_functional', quote: 'attractive', question: 'Share reference sites?', impact: 'scope', source: 0, origin: 'ai' },
        { id: '3', point: 'Payment gateway', status: 'missing', category: 'technical', question: 'Which payment gateway?', impact: 'scope', source: 0, origin: 'checklist' },
      ],
      confidence: 0.6,
      confidenceExplanation: 'Sample explanation',
    })

    expect(structured.sections).toHaveLength(12)
    const text = formatBriefText(structured)
    expect(text).toContain('1. Project Overview')
    expect(text).toContain('9. Budget & Deadline Information')
    expect(text).toContain('Not provided by client (never invented).')
    expect(text).toContain('12. Assumptions & Gaps Requiring Client Approval')
  })
})

describe('reasonX AI Full Frontend Workflows', () => {
  let savedProjects
  let nextId

  beforeEach(() => {
    sessionStorage.clear()
    localStorage.clear()
    window.location.hash = ''
    nextId = 1
    savedProjects = []

    vi.stubGlobal('fetch', vi.fn(async (url, opts = {}) => {
      const method = opts.method || 'GET'
      const body = opts.body ? JSON.parse(opts.body) : null

      const jsonRes = (data, status = 200) => ({
        ok: status >= 200 && status < 300,
        status,
        json: async () => data,
        blob: async () => new Blob([JSON.stringify(data)]),
      })

      if (url === '/api/health') {
        return jsonRes({
          ok: true,
          database: 'connected',
          demo: false,
          sample_request: 'Sample request text here.',
          sample_reply: 'Sample reply text here.',
        })
      }
      if (url === '/api/register') {
        return jsonRes({ token: 'tok-123', user: { id: 1, email: body.email, name: body.name || '' } })
      }
      if (url === '/api/login') {
        return jsonRes({ token: 'tok-123', user: { id: 1, email: body.email, name: 'Tester' } })
      }
      if (url === '/api/logout') {
        return jsonRes({ ok: true })
      }
      if (url === '/api/auth/me') {
        return jsonRes({ id: 1, email: 'user@test.com', name: 'Tester', session_expires: Date.now() / 1000 + 3600 })
      }
      if (url === '/api/dashboard') {
        const items = savedProjects.flatMap(p => p.data?.items || [])
        return jsonRes({
          total_projects: savedProjects.length,
          analysed_projects: savedProjects.filter(p => p.data?.items).length,
          confirmed_requirements: items.filter(i => i.status === 'confirmed' || i.status === 'resolved').length,
          pending_clarifications: items.filter(i => i.status === 'unclear' || i.status === 'missing').length,
          missing_requirements: items.filter(i => i.status === 'missing').length,
          unresolved_contradictions: 0,
          recent_projects: savedProjects,
        })
      }
      if (url === '/api/projects' && method === 'GET') {
        return jsonRes(savedProjects)
      }
      if (url === '/api/projects' && method === 'POST') {
        const proj = { id: nextId++, name: body.name, status: 'analysed', project_type: body.data.project_type, data: body.data, updated: Date.now() / 1000, versions: [{ id: 1, version_number: 1, summary: 'Initial', brief_text: body.data.brief, created_at: Date.now() / 1000 }] }
        savedProjects.unshift(proj)
        return jsonRes(proj)
      }
      if (url.startsWith('/api/projects/') && method === 'GET') {
        const pid = Number(url.split('/')[3])
        return jsonRes(savedProjects.find(p => p.id === pid) || savedProjects[0])
      }
      if (url.startsWith('/api/projects/') && method === 'PUT') {
        const pid = Number(url.split('/')[3])
        const idx = savedProjects.findIndex(p => p.id === pid)
        const updated = { ...savedProjects[idx], name: body.name, data: body.data, updated: Date.now() / 1000 }
        savedProjects[idx] = updated
        return jsonRes(updated)
      }
      if (url.startsWith('/api/projects/') && method === 'DELETE') {
        const pid = Number(url.split('/')[3])
        savedProjects = savedProjects.filter(p => p.id !== pid)
        return jsonRes({ ok: true })
      }
      if (url === '/api/analyse') {
        return jsonRes({
          project_type: 'ecommerce',
          overview: 'Shopping site with login and delivery.',
          objectives: ['Launch store'],
          overall_confidence: 0.65,
          confidence_explanation: 'Quoted features with vague words.',
          contradictions: [],
          items: [
            { id: 'r1', point: 'User login', status: 'confirmed', category: 'functional', quote: 'login', start: 35, end: 40, source: 0, origin: 'ai', confidence: 0.9, history: [] },
            { id: 'r2', point: 'Free delivery', status: 'confirmed', category: 'business', quote: 'free delivery', start: 45, end: 58, source: 0, origin: 'ai', confidence: 0.9, history: [] },
            { id: 'r3', point: 'Deadline unclear', status: 'unclear', category: 'constraint', quote: 'soon', question: 'What launch date?', impact: 'deadline', source: 0, origin: 'ai', confidence: 0.4, history: [] },
          ],
        })
      }
      if (url === '/api/reply') {
        return jsonRes({
          summary: 'Client clarified deadline and contradicted free delivery.',
          items: body.items,
          proposed_changes: [
            {
              id: 'chg1',
              decision: 'pending',
              question_answered: 'What launch date?',
              before: body.items[2],
              after: { ...body.items[2], point: 'Launch by 1 May', status: 'confirmed', quote: '1 May', source: 1, resolved: true },
            },
          ],
          conflicts: [
            {
              id: 'conf1',
              before: body.items[1],
              after: { ...body.items[1], point: 'Charge Rs 50 delivery', status: 'confirmed', quote: 'Rs 50', source: 1 },
              reason: 'Contradicts free delivery',
            },
          ],
          rejected: [],
          still_unresolved: [],
        })
      }
      return jsonRes({ detail: 'Not found' }, 404)
    }))
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('registers, analyses request, manages requirements, handles reply approval/conflict, saves, searches, and deletes', async () => {
    render(<Shell />)

    // Register flow
    fireEvent.click(screen.getByRole('button', { name: /Register instead/i }))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'alice@example.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'password123' } })
    fireEvent.change(screen.getByLabelText('Confirm password'), { target: { value: 'password123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create account' }))

    await screen.findByRole('heading', { name: 'Dashboard' })

    // Create new project & analyse
    fireEvent.click(screen.getByRole('button', { name: '+ New project' }))
    fireEvent.change(screen.getByLabelText('Project name'), { target: { value: 'Shop Portal' } })
    fireEvent.change(screen.getByLabelText('Client Request'), {
      target: { value: 'Build a shopping website with login and free delivery soon.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Analyse request' }))

    await screen.findByText('Requirements (3)')
    expect(screen.getByDisplayValue('User login')).toBeInTheDocument()

    // Add manual requirement
    fireEvent.click(screen.getByRole('button', { name: '+ Add requirement' }))
    fireEvent.change(screen.getByLabelText('New requirement description'), { target: { value: 'Invoice PDF' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add requirement' }))
    expect(screen.getByDisplayValue('Invoice PDF')).toBeInTheDocument()

    // Submit client reply and test staged Approve + Conflict Keep earlier
    fireEvent.click(screen.getByRole('tab', { name: /Client Conversation/i }))
    fireEvent.change(screen.getByLabelText('Paste Client Reply'), {
      target: { value: 'Launch by 1 May and charge Rs 50 for delivery.' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Analyse client reply' }))

    await screen.findByText(/Review Reply #1 Findings/i)
    fireEvent.click(screen.getByRole('button', { name: 'Approve update' }))
    fireEvent.click(screen.getByRole('button', { name: 'Keep earlier' }))

    // Save project and wait for Saved state (dirty cleared)
    fireEvent.click(screen.getByRole('button', { name: /Save/i }))
    await screen.findByRole('button', { name: 'Saved' })
    expect(savedProjects.length).toBe(1)

    // Navigate to Projects, search, and delete with confirmation modal
    fireEvent.click(screen.getByRole('button', { name: 'Projects' }))
    await screen.findByText('Shop Portal')
    fireEvent.change(screen.getByLabelText('Search projects'), { target: { value: 'Shop' } })
    expect(screen.getByText('Shop Portal')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
    await screen.findByRole('dialog')
    fireEvent.click(screen.getByRole('button', { name: 'Confirm' }))
    await waitFor(() => expect(savedProjects.length).toBe(0))
  }, 15000)

  it('handles Remember Me, browser refresh session restore, password toggle, expired session, forgot/reset, logout, and backend offline', async () => {
    let activeToken = 'tok-remember'
    let sessionValid = true

    vi.stubGlobal('fetch', vi.fn(async (url, opts = {}) => {
      const body = opts.body ? JSON.parse(opts.body) : null
      const authHeader = opts.headers?.Authorization || ''
      const jsonRes = (data, status = 200) => ({
        ok: status >= 200 && status < 300,
        status,
        json: async () => data,
      })

      if (url === '/api/health') return jsonRes({ ok: true, database: 'connected', gemini: { configured: true, model: 'gemini-3.5-flash' } })
      if (url === '/api/login') {
        if (body.password === 'wrongpass1') return jsonRes({ detail: 'Wrong email or password.' }, 401)
        if (body.password === 'newpass123') {
          activeToken = 'tok-new'
          sessionValid = true
          return jsonRes({ token: activeToken, user: { id: 1, email: body.email, name: 'Tester' } })
        }
        return jsonRes({ token: activeToken, user: { id: 1, email: body.email, name: 'Tester' } })
      }
      if (url === '/api/auth/forgot-password') return jsonRes({ ok: true, message: 'Token generated', dev_reset_token: 'reset-tok-1234567890' })
      if (url === '/api/auth/reset-password') return jsonRes({ ok: true, message: 'Password updated.' })
      if (url === '/api/logout') return jsonRes({ ok: true })
      if (url === '/api/auth/me') {
        if (!sessionValid || authHeader !== `Bearer ${activeToken}`) return jsonRes({ detail: 'Session expired.' }, 401)
        return jsonRes({ id: 1, email: 'user@test.com', name: 'Tester', session_expires: Date.now() / 1000 + 3600 })
      }
      if (url === '/api/dashboard') return jsonRes({ total_projects: 0, analysed_projects: 0, confirmed_requirements: 0, pending_clarifications: 0, missing_requirements: 0, unresolved_contradictions: 0, recent_projects: [] })
      if (url === '/api/projects') return jsonRes([])
      return jsonRes({ detail: 'Not found' }, 404)
    }))

    const { unmount } = render(<Shell />)

    // 1. Toggle password visibility
    const pwField = screen.getByLabelText('Password')
    expect(pwField).toHaveAttribute('type', 'password')
    fireEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(pwField).toHaveAttribute('type', 'text')

    // 2. Wrong password shows inline alert with Reset password link
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'user@test.com' } })
    fireEvent.change(pwField, { target: { value: 'wrongpass1' } })
    fireEvent.click(screen.getByRole('button', { name: /Login/i }))
    await screen.findByRole('alert')
    expect(screen.getByRole('alert')).toHaveTextContent('Wrong email or password.')

    // 3. Forgot password -> Reset password -> Login with Remember Me
    fireEvent.click(screen.getByRole('button', { name: 'Reset password' }))
    fireEvent.click(screen.getByRole('button', { name: 'Send reset token' }))
    await screen.findByDisplayValue('reset-tok-1234567890')
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'newpass123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Set new password' }))
    await screen.findByRole('button', { name: /Login/i })

    fireEvent.click(screen.getByLabelText('Remember me'))
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'newpass123' } })
    fireEvent.click(screen.getByRole('button', { name: /Login/i }))
    await screen.findByRole('heading', { name: 'Dashboard' })
    expect(localStorage.getItem('token')).toBe('tok-new')

    // 4. Simulate browser refresh: clear sessionStorage, keep localStorage, remount
    unmount()
    sessionStorage.clear()
    render(<Shell />)
    await screen.findByRole('heading', { name: 'Dashboard' })

    // 5. Logout clears both storages
    fireEvent.click(screen.getByRole('button', { name: 'Log out' }))
    await screen.findByRole('button', { name: /Login/i })
    expect(localStorage.getItem('token')).toBeNull()
    expect(sessionStorage.getItem('token')).toBeNull()

    // 6. Expired session on refresh redirects back to login
    localStorage.setItem('token', 'tok-new')
    sessionValid = false
    cleanup()
    render(<Shell />)
    await screen.findByRole('button', { name: /Login/i })
    expect(localStorage.getItem('token')).toBeNull()

    // 7. Backend offline displays clear error message
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new Error('Network down'))))
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'user@test.com' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'newpass123' } })
    fireEvent.click(screen.getByRole('button', { name: /Login/i }))
    await screen.findByRole('alert')
    expect(screen.getByRole('alert')).toHaveTextContent(/Cannot reach the backend server/i)
  }, 15000)
})
