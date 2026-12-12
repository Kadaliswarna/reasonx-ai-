import { useEffect, useMemo, useState } from 'react'
import { call, download } from './api.js'
import { buildStructuredBrief, formatBriefText } from './brief.js'

const MAX = 4000
const STATUSES = ['confirmed', 'unclear', 'missing', 'resolved', 'conflicting']
const STATUS_LABEL = {
  confirmed: 'Confirmed',
  unclear: 'Unclear',
  missing: 'Missing',
  resolved: 'Resolved',
  conflicting: 'Conflicting',
}
const CATEGORIES = [
  ['functional', 'Functional'],
  ['non_functional', 'Non-Functional'],
  ['technical', 'Technical'],
  ['constraint', 'Constraint'],
  ['business', 'Business'],
]
const IMPACTS = ['scope', 'deadline', 'cost', 'security', 'quality']
const PROJECT_TYPES = [
  ['', 'Auto-detect project type'],
  ['website', 'Website'],
  ['mobile_app', 'Mobile App'],
  ['ecommerce', 'E-Commerce'],
  ['ai_ml', 'AI / ML'],
  ['saas', 'SaaS Platform'],
  ['api', 'API / Backend'],
  ['other', 'Other Software'],
]

function Source({ title, text, item }) {
  const marked = item && item.start != null && item.end != null && item.end <= text.length
  return (
    <div className="source">
      <h3>{title}</h3>
      <p>
        {marked
          ? <>{text.slice(0, item.start)}<mark>{text.slice(item.start, item.end)}</mark>{text.slice(item.end)}</>
          : text}
      </p>
    </div>
  )
}

function nowSec() {
  return Math.round(Date.now() / 10) / 100
}

function formatTime(ts) {
  if (!ts) return ''
  return new Date(ts * 1000).toLocaleString()
}

export default function Workspace({ project, user, notify, onSaved, setDirty, askConfirm }) {
  const start = project?.data || {}
  const [id, setId] = useState(project?.id || null)
  const [name, setName] = useState(project?.name || '')
  const [suggestedName, setSuggestedName] = useState(start.suggested_name || '')
  const [projectType, setProjectType] = useState(start.project_type || project?.project_type || '')
  const [overview, setOverview] = useState(start.overview || '')
  const [objectives, setObjectives] = useState(start.objectives || [])
  const [confidence, setConfidence] = useState(start.overall_confidence ?? null)
  const [confidenceExplanation, setConfidenceExplanation] = useState(start.confidence_explanation || '')
  const [contradictions, setContradictions] = useState(start.contradictions || [])
  const [text, setText] = useState(start.text || '')
  const [sources, setSources] = useState(start.sources || [])
  const [items, setItems] = useState(start.items || null)
  const [review, setReview] = useState(start.review || null)
  const [conversationHistory, setConversationHistory] = useState(start.conversation_history || [])
  const [versions, setVersions] = useState(project?.versions || [])
  const [shareToken, setShareToken] = useState(project?.share_token || null)

  const [info, setInfo] = useState(null)
  const [selected, setSelected] = useState(null)
  const [reply, setReply] = useState('')
  const [busy, setBusy] = useState(false)
  const [busyKind, setBusyKind] = useState('') // analyse | reply | save | export | share
  const [busyStage, setBusyStage] = useState(0)
  const [workError, setWorkError] = useState('')
  const [activeTab, setActiveTab] = useState('requirements') // requirements | conversation | traceability | brief
  const [statusFilter, setStatusFilter] = useState('all')
  const [categoryFilter, setCategoryFilter] = useState('all')
  const [reqSearch, setReqSearch] = useState('')
  const [expandedHistory, setExpandedHistory] = useState({})
  const [showAddForm, setShowAddForm] = useState(false)
  const [newReq, setNewReq] = useState({
    point: '', status: 'unclear', category: 'functional', impact: 'scope', question: '', notes: '',
  })
  const [previewVersion, setPreviewVersion] = useState(null)

  const draftKey = `reasonx_draft_${user?.id || 'anon'}_${id || 'new'}`

  useEffect(() => {
    call('/api/health').then(setInfo).catch(e => notify(e.message, true))
  }, [])

  // Load full project details (including brief versions) when opening an existing project
  useEffect(() => {
    if (project?.id && !project.versions) {
      call(`/api/projects/${project.id}`)
        .then(full => {
          setVersions(full.versions || [])
          setShareToken(full.share_token || null)
        })
        .catch(() => {})
    }
  }, [project?.id])

  const structuredBrief = useMemo(() => buildStructuredBrief({
    name: name.trim() || text.trim().slice(0, 60) || 'Untitled project',
    projectType: projectType || 'other',
    text,
    items: items || [],
    overview,
    objectives,
    contradictions,
    pendingConflicts: review?.conflicts || [],
    confidence,
    confidenceExplanation,
  }), [name, projectType, text, items, overview, objectives, contradictions, review, confidence, confidenceExplanation])

  const briefText = useMemo(() => (items ? formatBriefText(structuredBrief) : (start.brief || '')), [items, structuredBrief, start.brief])

  const title = name.trim() || text.trim().slice(0, 60) || 'Untitled project'
  const payloadObj = useMemo(() => ({
    name: title,
    data: {
      text,
      suggested_name: suggestedName,
      project_type: projectType || 'other',
      overview,
      objectives,
      overall_confidence: confidence,
      confidence_explanation: confidenceExplanation,
      contradictions,
      sources,
      items,
      review,
      conversation_history: conversationHistory,
      brief: briefText,
    },
  }), [title, text, projectType, overview, objectives, confidence, confidenceExplanation, contradictions, sources, items, review, conversationHistory, briefText])

  const snapshot = useMemo(() => JSON.stringify(payloadObj), [payloadObj])
  const [savedSnapshot, setSavedSnapshot] = useState(() => (project ? snapshot : null))
  const isDirty = savedSnapshot ? snapshot !== savedSnapshot : !!(text || name || items)

  useEffect(() => {
    setDirty(isDirty)
  }, [isDirty, setDirty])

  // Seamlessly restore unsaved local draft after a browser refresh without showing a sticky banner
  useEffect(() => {
    try {
      const raw = localStorage.getItem(draftKey)
      if (!raw) return
      const parsed = JSON.parse(raw)
      const p = parsed?.payload
      const d = p?.data || {}
      const hasContent = Boolean((d.text || '').trim() || (d.items && d.items.length) || (p?.name && p.name !== 'Untitled project'))
      if (hasContent && parsed?.snapshot && parsed.snapshot !== savedSnapshot) {
        setName(p.name || '')
        setText(d.text || '')
        setProjectType(d.project_type || '')
        setOverview(d.overview || '')
        setObjectives(d.objectives || [])
        setConfidence(d.overall_confidence ?? null)
        setConfidenceExplanation(d.confidence_explanation || '')
        setContradictions(d.contradictions || [])
        setSources(d.sources || [])
        setItems(d.items || null)
        setReview(d.review || null)
        setConversationHistory(d.conversation_history || [])
        notify('Restored unsaved draft from your last session.')
      } else {
        localStorage.removeItem(draftKey)
      }
    } catch {}
  }, [draftKey])

  // Auto-preserve unsaved work safely in localStorage when meaningful changes exist
  useEffect(() => {
    const hasContent = Boolean(text.trim() || name.trim() || (items && items.length))
    if (!isDirty || !hasContent) return
    const timer = setTimeout(() => {
      try {
        localStorage.setItem(draftKey, JSON.stringify({
          updatedAt: Date.now(),
          snapshot,
          payload: payloadObj,
        }))
      } catch {}
    }, 400)
    return () => clearTimeout(timer)
  }, [isDirty, draftKey, snapshot, payloadObj, text, name, items])

  useEffect(() => {
    if (!busy || (busyKind !== 'analyse' && busyKind !== 'reply')) {
      setBusyStage(0)
      return
    }
    setBusyStage(1)
    const t1 = setTimeout(() => setBusyStage(2), 1400)
    const t2 = setTimeout(() => setBusyStage(3), 3200)
    return () => { clearTimeout(t1); clearTimeout(t2) }
  }, [busy, busyKind])

  async function run(task, kind = 'work') {
    setBusy(true)
    setBusyKind(kind)
    setWorkError('')
    try {
      await task()
    } catch (e) {
      setWorkError(e.message)
      notify(e.message, true)
    } finally {
      setBusy(false)
      setBusyKind('')
    }
  }

  const analyse = (useDemo = false) => run(async () => {
    const reqText = useDemo && info?.sample_request ? info.sample_request : text
    if (useDemo && info?.sample_request) setText(info.sample_request)
    const data = await call('/api/analyse', {
      text: reqText,
      project_type_hint: projectType || null,
      use_demo: Boolean(useDemo),
    })
    if (data.suggested_name) {
      setSuggestedName(data.suggested_name)
      if (!name.trim()) setName(data.suggested_name)
    }
    setProjectType(data.project_type || projectType || 'other')
    setOverview(data.overview || '')
    setObjectives(data.objectives || [])
    setConfidence(data.overall_confidence ?? null)
    setConfidenceExplanation(data.confidence_explanation || '')
    setContradictions(data.contradictions || [])
    setSources([reqText])
    setItems(data.items)
    setReview(null)
    setConversationHistory([{
      reply_index: 0,
      timestamp: nowSec(),
      message: reqText,
      summary: useDemo ? 'Optional sample demo analysed.' : 'Initial client request analysed.',
    }])
    setReply('')
    setSelected(null)
    setActiveTab('requirements')
    if (useDemo) notify('Sample demo loaded.')
  }, 'analyse')

  const addReply = (useDemo = false) => run(async () => {
    const replyText = useDemo && info?.sample_reply ? info.sample_reply : reply
    if (useDemo && info?.sample_reply) setReply(info.sample_reply)
    const idx = sources.length || 1
    const data = await call('/api/reply', {
      reply: replyText,
      reply_index: idx,
      items,
      auto_apply: false,
      use_demo: Boolean(useDemo),
    })
    const nextSources = sources.length ? [...sources, replyText] : [text, replyText]
    setSources(nextSources)
    const pendingProposed = (data.proposed_changes || []).map(c => ({ ...c, decision: 'pending' }))
    const pendingConflicts = (data.conflicts || []).map(c => ({ ...c, resolution: 'pending' }))
    const nextReview = {
      reply_index: idx,
      reply_text: replyText,
      summary: data.summary,
      proposed_changes: pendingProposed,
      conflicts: pendingConflicts,
      answered_questions: data.answered_questions || [],
      new_requirements: data.new_requirements || [],
      still_unresolved: data.still_unresolved || [],
      rejected: data.rejected || [],
    }
    setReview(nextReview)
    setConversationHistory(prev => [
      ...prev,
      {
        reply_index: idx,
        timestamp: nowSec(),
        message: replyText,
        summary: data.summary,
        answered_questions: data.answered_questions || [],
        new_count: (data.new_requirements || []).length,
        conflict_count: pendingConflicts.length,
        rejected: data.rejected || [],
        unresolved_count: (data.still_unresolved || []).length,
      },
    ])
    setReply('')
    setActiveTab('conversation')
    notify('Client reply analysed. Review proposed changes below.')
  }, 'reply')

  function approveProposedChange(changeObj, approve) {
    if (approve) {
      const afterItem = {
        ...changeObj.after,
        history: [
          ...(changeObj.after.history || []),
          { timestamp: nowSec(), action: 'approved', actor: 'user', summary: 'Approved client reply update' },
        ],
      }
      if (changeObj.before) {
        setItems(list => list.map(i => (i.id === changeObj.before.id ? afterItem : i)))
      } else {
        setItems(list => [...(list || []), afterItem])
      }
      notify('Requirement update approved and applied to brief.')
    } else {
      notify('Proposed update rejected; brief unchanged.')
    }
    setReview(r => {
      if (!r) return r
      return {
        ...r,
        proposed_changes: (r.proposed_changes || []).map(c =>
          c.id === changeObj.id ? { ...c, decision: approve ? 'approved' : 'rejected' } : c
        ),
      }
    })
  }

  function approveAllSafeUpdates() {
    if (!review?.proposed_changes?.length) return
    const pending = review.proposed_changes.filter(c => c.decision === 'pending')
    if (!pending.length) return
    setItems(list => {
      let next = [...(list || [])]
      for (const ch of pending) {
        const afterItem = {
          ...ch.after,
          history: [
            ...(ch.after.history || []),
            { timestamp: nowSec(), action: 'approved', actor: 'user', summary: 'Batch approved client reply update' },
          ],
        }
        if (ch.before) {
          next = next.map(i => (i.id === ch.before.id ? afterItem : i))
        } else {
          next.push(afterItem)
        }
      }
      return next
    })
    setReview(r => ({
      ...r,
      proposed_changes: (r.proposed_changes || []).map(c =>
        c.decision === 'pending' ? { ...c, decision: 'approved' } : c
      ),
    }))
    notify(`Approved ${pending.length} non-conflicting update(s).`)
  }

  function resolveConflict(conflict, acceptNew) {
    if (acceptNew) {
      setItems(list => list.map(i => {
        if (i.id !== conflict.before.id) return i
        return {
          ...conflict.after,
          note: 'Accepted over earlier confirmed point',
          question: null,
          resolved: true,
          history: [
            ...(i.history || []),
            {
              timestamp: nowSec(),
              action: 'conflict_accepted',
              actor: 'user',
              summary: `Accepted reply change over '${i.point}'`,
            },
          ],
        }
      }))
      notify('Accepted client reply change.')
    } else {
      notify('Kept earlier confirmed requirement.')
    }
    setReview(r => ({
      ...r,
      conflicts: (r.conflicts || []).filter(c => c.id !== conflict.id),
    }))
  }

  function resolveInternalContradiction(cId) {
    setContradictions(list => list.map(c => (c.id === cId ? { ...c, resolved: true } : c)))
    notify('Contradiction marked resolved.')
  }

  function updateItem(itemId, patch, historySummary) {
    setItems(list => (list || []).map(i => {
      if (i.id !== itemId) return i
      const next = { ...i, ...patch }
      if (historySummary) {
        next.history = [
          ...(i.history || []),
          { timestamp: nowSec(), action: 'updated', actor: 'user', summary: historySummary },
        ]
      }
      return next
    }))
  }

  function editPointWording(itemId, newPoint) {
    updateItem(
      itemId,
      {
        point: newPoint,
        note: 'Wording edited by user (original quote preserved)',
      },
      `Edited wording to "${newPoint.slice(0, 60)}"`
    )
  }

  function deleteItem(item) {
    askConfirm(`Delete requirement "${item.point}"?`, () => {
      setItems(list => list.filter(i => i.id !== item.id))
      if (selected === item.id) setSelected(null)
      notify('Requirement removed.')
    })
  }

  function submitAddRequirement(e) {
    e.preventDefault()
    if (!newReq.point.trim()) return
    const item = {
      id: 'user-' + Date.now(),
      point: newReq.point.trim(),
      status: newReq.status,
      category: newReq.category,
      impact: newReq.impact || null,
      question: newReq.question.trim() || null,
      notes: newReq.notes.trim() || null,
      origin: 'user',
      source: -1,
      resolved: newReq.status === 'confirmed' || newReq.status === 'resolved',
      history: [{ timestamp: nowSec(), action: 'created', actor: 'user', summary: 'Added manually' }],
    }
    setItems(list => [...(list || []), item])
    setNewReq({ point: '', status: 'unclear', category: 'functional', impact: 'scope', question: '', notes: '' })
    setShowAddForm(false)
    notify('Manual requirement added.')
  }

  async function persist(versionNote = null) {
    const body = versionNote ? { ...payloadObj, version_note: versionNote } : payloadObj
    const p = await call(id ? `/api/projects/${id}` : '/api/projects', body, id ? 'PUT' : 'POST')
    setId(p.id)
    setSavedSnapshot(snapshot)
    setVersions(p.versions || [])
    setShareToken(p.share_token || null)
    localStorage.removeItem(draftKey)
    localStorage.removeItem(`reasonx_draft_${user?.id || 'anon'}_new`)
    window.location.hash = `#/project/${p.id}`
    onSaved(p)
    return p.id
  }

  const save = () => run(async () => {
    await persist()
    notify('Project saved to database.')
  }, 'save')

  const exportAs = kind => run(async () => {
    const pid = await persist(`Exported ${kind.toUpperCase()}`)
    await download(pid, kind, title)
    notify(`Downloaded ${kind.toUpperCase()} export.`)
  }, 'export')

  async function copyText(value, label = 'Copied to clipboard.') {
    try {
      await navigator.clipboard.writeText(value)
      notify(label)
    } catch {
      notify('Clipboard blocked by browser. Please select and copy manually.', true)
    }
  }

  const createShare = () => run(async () => {
    const pid = await persist('Created share link')
    const res = await call(`/api/projects/${pid}/share`, {})
    setShareToken(res.share_token)
    const shareUrl = `${window.location.origin}/#/shared/${res.share_token}`
    await copyText(shareUrl, 'Share link created and copied to clipboard.')
  })

  const revokeShare = () => askConfirm('Revoke this share link? Anyone with the link will lose access.', () => run(async () => {
    if (!id) return
    await call(`/api/projects/${id}/share`, null, 'DELETE')
    setShareToken(null)
    notify('Share link revoked.')
  }))

  const shareNative = () => {
    if (navigator.share) {
      navigator.share({ title, text: briefText }).catch(() => {})
    } else {
      copyText(`${title}\n\n${briefText}`, 'Project summary copied to clipboard.')
    }
  }

  const currentItem = items?.find(i => i.id === selected) || null
  const openQuestions = (items || []).filter(i => i.status !== 'confirmed' && i.status !== 'resolved' && i.question)
  const pendingProposedCount = (review?.proposed_changes || []).filter(c => c.decision === 'pending').length
  const pendingConflictCount = (review?.conflicts || []).length
  const unresolvedInternalCount = (contradictions || []).filter(c => !c.resolved).length

  const filteredItems = useMemo(() => {
    if (!items) return []
    return items.filter(i => {
      if (statusFilter !== 'all' && i.status !== statusFilter) return false
      if (categoryFilter !== 'all' && (i.category || 'functional') !== categoryFilter) return false
      if (reqSearch.trim()) {
        const q = reqSearch.toLowerCase()
        const hay = `${i.point} ${i.quote || ''} ${i.question || ''} ${i.notes || ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [items, statusFilter, categoryFilter, reqSearch])

  const counts = useMemo(() => {
    const c = { all: 0, confirmed: 0, unclear: 0, missing: 0, resolved: 0, conflicting: 0 }
    for (const i of items || []) {
      c.all += 1
      if (c[i.status] !== undefined) c[i.status] += 1
    }
    return c
  }, [items])

  return (
    <div className="workspace">
      <div className="toolbar no-print">
        <input
          aria-label="Project name"
          placeholder="Project name (e.g. Bakery E-Commerce Portal)"
          maxLength={120}
          value={name}
          onChange={e => setName(e.target.value)}
        />
        <select
          aria-label="Project type"
          value={projectType}
          onChange={e => setProjectType(e.target.value)}
        >
          {PROJECT_TYPES.map(([val, label]) => (
            <option key={val || 'auto'} value={val}>{label}</option>
          ))}
        </select>
        <button className="primary" disabled={busy} onClick={save}>
          {busy && busyKind === 'save' ? <><span className="spin spin-white" /> Saving…</> : id ? (isDirty ? 'Save changes*' : 'Saved') : 'Save project'}
        </button>
        {items && (
          <button type="button" onClick={() => window.print()}>Print report</button>
        )}
      </div>

      {suggestedName && name.trim() !== suggestedName && (
        <div className="suggested-name-bar no-print">
          <span className="hint">Suggested project name: <strong>{suggestedName}</strong></span>
          <button type="button" className="small" onClick={() => setName(suggestedName)}>Use suggested name</button>
        </div>
      )}

      <section className="panel no-print">
        <div className="panel-head">
          <label htmlFor="request">Client Request</label>
          <span className="hint">{text.length}/{MAX} characters</span>
        </div>
        <textarea
          id="request"
          rows="4"
          maxLength={MAX}
          value={text}
          onChange={e => setText(e.target.value)}
          placeholder="Paste any real client message here (e.g. 'I want an attractive shopping website with login, payment and delivery. It should be fast and ready soon.')"
        />
        <div className="panel-actions">
          <button className="primary" disabled={busy || text.trim().length < 10} onClick={() => analyse(false)}>
            {busy && busyKind === 'analyse'
              ? <><span className="spin spin-white" /> Analysing…</>
              : items ? 'Re-analyse request' : 'Analyse request'}
          </button>
          {info?.sample_request && (
            <button type="button" onClick={() => setText(info.sample_request)}>Insert sample text</button>
          )}
          {info?.demo_available && !info?.gemini?.configured && (
            <button type="button" disabled={busy} onClick={() => analyse(true)}>Run optional sample demo</button>
          )}
          <span className="hint">
            {text.trim().length < 10
              ? `Enter at least ${10 - text.trim().length} more character(s) to analyse.`
              : 'Avoid pasting sensitive personal data (passwords, phone numbers).'}
          </span>
        </div>
      </section>

      {workError && (
        <div className="auth-error-box no-print" role="alert">
          <span>{workError}</span>
        </div>
      )}

      {busy && (busyKind === 'analyse' || busyKind === 'reply') && (
        <section className="panel ai-progress-card" role="status" aria-live="polite">
          <div className="ai-progress-head">
            <span className="spin" />
            <strong>{busyKind === 'analyse' ? 'Analysing client requirements…' : 'Comparing reply against brief…'}</strong>
          </div>
          <div className="ai-steps">
            {(busyKind === 'analyse'
              ? ['Reading client request', 'Verifying exact source quotes', 'Detecting vague terms, gaps & contradictions']
              : ['Matching answered questions', 'Verifying reply quotes', 'Checking for contradictions']
            ).map((step, i) => (
              <div key={step} className={`ai-step ${busyStage > i + 1 ? 'done' : busyStage === i + 1 ? 'active' : ''}`}>
                <span className="ai-step-dot">{busyStage > i + 1 ? '✓' : i + 1}</span>
                <span>{step}</span>
              </div>
            ))}
          </div>
          <div className="skeleton-lines">
            <div className="skeleton-line wide" />
            <div className="skeleton-line med" />
          </div>
        </section>
      )}

      {items && (
        <>
          {(confidence != null || unresolvedInternalCount > 0) && (
            <section className="panel confidence-card">
              <div className="confidence-row">
                <div>
                  <strong>AI Confidence Indicator: {confidence != null ? `${Math.round(confidence * 100)}%` : 'N/A'}</strong>
                  <p className="hint">{confidenceExplanation || 'Confidence is based on quote matching and specificity, not proof of correctness.'}</p>
                </div>
                {confidence != null && (
                  <div className="meter" aria-label={`Confidence ${Math.round(confidence * 100)}%`}>
                    <div className="meter-fill" style={{ width: `${Math.round(confidence * 100)}%` }} />
                  </div>
                )}
              </div>
              {contradictions.map(c => !c.resolved && (
                <div key={c.id} className="conflict">
                  <strong>Internal contradiction detected: {c.description}</strong>
                  <p>Statement A: “{c.quote_a || '?'}” vs Statement B: “{c.quote_b || '?'}”</p>
                  {c.question && <p className="hint">Ask client: {c.question}</p>}
                  <button className="small" onClick={() => resolveInternalContradiction(c.id)}>Mark contradiction resolved</button>
                </div>
              ))}
            </section>
          )}

          <div className="tabs no-print" role="tablist">
            <button role="tab" aria-selected={activeTab === 'requirements'} className={activeTab === 'requirements' ? 'active' : ''} onClick={() => setActiveTab('requirements')}>
              Requirements ({items.length})
            </button>
            <button role="tab" aria-selected={activeTab === 'conversation'} className={activeTab === 'conversation' ? 'active' : ''} onClick={() => setActiveTab('conversation')}>
              Client Conversation ({sources.length}){(pendingProposedCount + pendingConflictCount) > 0 ? ` • ${pendingProposedCount + pendingConflictCount} pending` : ''}
            </button>
            <button role="tab" aria-selected={activeTab === 'traceability'} className={activeTab === 'traceability' ? 'active' : ''} onClick={() => setActiveTab('traceability')}>
              Traceability Matrix
            </button>
            <button role="tab" aria-selected={activeTab === 'brief'} className={activeTab === 'brief' ? 'active' : ''} onClick={() => setActiveTab('brief')}>
              Brief & Exports ({versions.length || 1} ver)
            </button>
          </div>

          {activeTab === 'requirements' && (
            <div className="columns">
              <aside className="no-print">
                {sources.map((s, n) => (
                  <Source
                    key={n}
                    text={s}
                    title={n === 0 ? 'Original request' : `Client reply #${n}`}
                    item={currentItem?.source === n ? currentItem : null}
                  />
                ))}
                <p className="hint">Click any requirement or “Trace source” to highlight its exact client quote.</p>
              </aside>

              <section>
                <div className="panel filter-bar no-print">
                  <div className="pills">
                    {['all', ...STATUSES].map(st => (
                      <button
                        key={st}
                        type="button"
                        className={`pill ${statusFilter === st ? 'active' : ''}`}
                        onClick={() => setStatusFilter(st)}
                      >
                        {st === 'all' ? 'All' : STATUS_LABEL[st]} ({counts[st]})
                      </button>
                    ))}
                  </div>
                  <div className="toolbar">
                    <input
                      aria-label="Filter requirements"
                      placeholder="Search requirements, quotes, notes…"
                      value={reqSearch}
                      onChange={e => setReqSearch(e.target.value)}
                    />
                    <select aria-label="Filter by category" value={categoryFilter} onChange={e => setCategoryFilter(e.target.value)}>
                      <option value="all">All categories</option>
                      {CATEGORIES.map(([val, lbl]) => <option key={val} value={val}>{lbl}</option>)}
                    </select>
                    <button type="button" className="primary" onClick={() => setShowAddForm(v => !v)}>
                      {showAddForm ? 'Close' : '+ Add requirement'}
                    </button>
                  </div>
                </div>

                {showAddForm && (
                  <form className="panel add-form" onSubmit={submitAddRequirement}>
                    <h3>Add Manual Requirement</h3>
                    <input
                      aria-label="New requirement description"
                      placeholder="Requirement description"
                      required
                      value={newReq.point}
                      onChange={e => setNewReq({ ...newReq, point: e.target.value })}
                    />
                    <div className="row">
                      <select aria-label="New requirement status" value={newReq.status} onChange={e => setNewReq({ ...newReq, status: e.target.value })}>
                        {STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                      </select>
                      <select aria-label="New requirement category" value={newReq.category} onChange={e => setNewReq({ ...newReq, category: e.target.value })}>
                        {CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                      </select>
                      <select aria-label="New requirement impact" value={newReq.impact} onChange={e => setNewReq({ ...newReq, impact: e.target.value })}>
                        {IMPACTS.map(im => <option key={im} value={im}>Affects {im}</option>)}
                      </select>
                    </div>
                    <input
                      aria-label="Clarification question"
                      placeholder="Optional clarification question"
                      value={newReq.question}
                      onChange={e => setNewReq({ ...newReq, question: e.target.value })}
                    />
                    <input
                      aria-label="Requirement notes"
                      placeholder="Optional notes"
                      value={newReq.notes}
                      onChange={e => setNewReq({ ...newReq, notes: e.target.value })}
                    />
                    <button className="primary" type="submit">Add requirement</button>
                  </form>
                )}

                {!filteredItems.length && (
                  <div className="panel"><p className="hint">No requirements match your current filter.</p></div>
                )}

                {filteredItems.map(item => (
                  <article
                    key={item.id}
                    className={`req-card status-${item.status} ${item.id === selected ? 'selected' : ''}`}
                    onClick={() => setSelected(item.id)}
                  >
                    <div className="row">
                      <span className={`badge badge-${item.status}`}>{STATUS_LABEL[item.status]}</span>
                      <input
                        aria-label="Requirement wording"
                        value={item.point}
                        onChange={e => editPointWording(item.id, e.target.value)}
                      />
                      <select
                        aria-label="Status"
                        value={item.status}
                        onChange={e => updateItem(
                          item.id,
                          { status: e.target.value, resolved: e.target.value === 'confirmed' || e.target.value === 'resolved' },
                          `Status changed to ${e.target.value}`
                        )}
                      >
                        {STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                      </select>
                      <button
                        type="button"
                        aria-label="Delete requirement"
                        className="danger-btn"
                        onClick={e => { e.stopPropagation(); deleteItem(item) }}
                      >
                        ✕
                      </button>
                    </div>

                    <div className="meta-row">
                      <select
                        aria-label="Category"
                        value={item.category || 'functional'}
                        onChange={e => updateItem(item.id, { category: e.target.value }, `Category set to ${e.target.value}`)}
                      >
                        {CATEGORIES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
                      </select>
                      <select
                        aria-label="Impact"
                        value={item.impact || 'scope'}
                        onChange={e => updateItem(item.id, { impact: e.target.value }, `Impact set to ${e.target.value}`)}
                      >
                        {IMPACTS.map(im => <option key={im} value={im}>Affects {im}</option>)}
                      </select>
                      <span className="chip">{item.origin}</span>
                      {item.confidence != null && (
                        <span className="chip" title={item.confidence_reason || ''}>
                          Confidence {Math.round(item.confidence * 100)}%
                        </span>
                      )}
                      {item.status !== 'resolved' && item.status !== 'confirmed' && (
                        <button
                          type="button"
                          className="small"
                          onClick={e => {
                            e.stopPropagation()
                            updateItem(item.id, { status: 'resolved', resolved: true }, 'Marked resolved by user')
                          }}
                        >
                          Mark resolved
                        </button>
                      )}
                    </div>

                    {item.quote && (
                      <button
                        type="button"
                        className="quote"
                        onClick={e => { e.stopPropagation(); setSelected(item.id) }}
                      >
                        Source ({item.source === 0 ? 'Original request' : `Reply #${item.source}`}): “{item.quote}”
                      </button>
                    )}

                    <div className="edit-fields">
                      <input
                        aria-label="Clarification question"
                        placeholder="Clarification question (if unclear/missing)…"
                        value={item.question || ''}
                        onChange={e => updateItem(item.id, { question: e.target.value || null })}
                      />
                      <input
                        aria-label="Notes"
                        placeholder="Add internal engineering note…"
                        value={item.notes || ''}
                        onChange={e => updateItem(item.id, { notes: e.target.value })}
                      />
                    </div>

                    {item.note && <p className="hint">{item.note}</p>}
                    {item.confidence_reason && <p className="hint">{item.confidence_reason}</p>}

                    {(item.history?.length > 0) && (
                      <div className="history-wrap">
                        <button
                          type="button"
                          className="link-btn"
                          onClick={e => {
                            e.stopPropagation()
                            setExpandedHistory(h => ({ ...h, [item.id]: !h[item.id] }))
                          }}
                        >
                          {expandedHistory[item.id] ? 'Hide history' : `Modification history (${item.history.length})`}
                        </button>
                        {expandedHistory[item.id] && (
                          <ul className="history-list">
                            {item.history.map((h, idx) => (
                              <li key={idx}>
                                <span>{formatTime(h.timestamp)}</span> — <strong>{h.actor}</strong>: {h.summary}
                              </li>
                            ))}
                          </ul>
                        )}
                      </div>
                    )}
                  </article>
                ))}
              </section>
            </div>
          )}

          {activeTab === 'conversation' && (
            <div className="conversation-view">
              <section className="panel">
                <label htmlFor="reply">Paste Client Reply</label>
                <textarea
                  id="reply"
                  rows="3"
                  maxLength={MAX}
                  value={reply}
                  onChange={e => setReply(e.target.value)}
                  placeholder="Paste the client's email or chat reply here to match against open questions and detect contradictions"
                />
                <div className="panel-actions">
                  <button className="primary" disabled={busy || reply.trim().length < 2} onClick={() => addReply(false)}>
                    {busy ? 'Analysing reply…' : 'Analyse client reply'}
                  </button>
                  {info?.sample_reply && (
                    <button type="button" onClick={() => setReply(info.sample_reply)}>Insert sample reply</button>
                  )}
                  {info?.demo_available && !info?.gemini?.configured && (
                    <button type="button" disabled={busy} onClick={() => addReply(true)}>Run sample reply demo</button>
                  )}
                </div>
              </section>

              {review && (
                <section className="panel">
                  <div className="panel-head">
                    <h2>Review Reply #{review.reply_index} Findings</h2>
                    {pendingProposedCount > 0 && (
                      <button className="primary small" onClick={approveAllSafeUpdates}>
                        Approve all safe updates ({pendingProposedCount})
                      </button>
                    )}
                  </div>
                  <p>{review.summary}</p>

                  {review.conflicts?.length > 0 && (
                    <div className="review-section">
                      <h3>Contradictions Detected (Manual Decision Required)</h3>
                      {review.conflicts.map(c => (
                        <div className="conflict" key={c.id}>
                          <strong>Conflicting change to confirmed requirement</strong>
                          <p><b>Before:</b> {c.before.point} {c.before.quote ? `(“${c.before.quote}”)` : ''}</p>
                          <p><b>Reply proposes:</b> {c.after.point} (“{c.after.quote}”)</p>
                          <p className="hint">{c.reason}</p>
                          <button className="primary" onClick={() => resolveConflict(c, true)}>Accept change</button>
                          <button onClick={() => resolveConflict(c, false)}>Keep earlier</button>
                        </div>
                      ))}
                    </div>
                  )}

                  {review.proposed_changes?.length > 0 && (
                    <div className="review-section">
                      <h3>Proposed Updates & New Requirements (Before / After)</h3>
                      {review.proposed_changes.map(ch => (
                        <div key={ch.id} className={`diff-card decision-${ch.decision}`}>
                          {ch.question_answered && <p className="hint">Answers open question: “{ch.question_answered}”</p>}
                          <p><b>Before:</b> {ch.before ? `${ch.before.point} [${ch.before.status}]` : 'New requirement (not previously in brief)'}</p>
                          <p><b>After:</b> {ch.after.point} <span className="badge badge-confirmed">confirmed</span></p>
                          <p className="hint">Quote: “{ch.after.quote}”</p>
                          {ch.decision === 'pending' ? (
                            <div className="inline-actions">
                              <button className="primary small" onClick={() => approveProposedChange(ch, true)}>Approve update</button>
                              <button className="small" onClick={() => approveProposedChange(ch, false)}>Reject</button>
                            </div>
                          ) : (
                            <span className="badge">{ch.decision.toUpperCase()}</span>
                          )}
                        </div>
                      ))}
                    </div>
                  )}

                  {review.rejected?.length > 0 && (
                    <p className="hint">Unverified claims rejected (no verbatim quote found): {review.rejected.join('; ')}</p>
                  )}
                  <p className="hint">Remaining unresolved items: {review.still_unresolved?.length ?? openQuestions.length}</p>
                </section>
              )}

              <section className="panel">
                <h2>Complete Client Conversation History</h2>
                {sources.map((msg, idx) => {
                  const log = conversationHistory.find(h => h.reply_index === idx)
                  return (
                    <div key={idx} className="timeline-entry">
                      <div className="panel-head">
                        <strong>{idx === 0 ? 'Original Client Request' : `Client Reply #${idx}`}</strong>
                        {log?.timestamp && <span className="hint">{formatTime(log.timestamp)}</span>}
                      </div>
                      <p className="msg-body">{msg}</p>
                      {log?.summary && <p className="hint">{log.summary}</p>}
                    </div>
                  )
                })}
              </section>
            </div>
          )}

          {activeTab === 'traceability' && (
            <section className="panel">
              <h2>Requirement Traceability Matrix</h2>
              <p className="hint">Every requirement mapped to its supporting client statement, origin, and resolution status.</p>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Requirement</th>
                      <th>Status</th>
                      <th>Category</th>
                      <th>Origin</th>
                      <th>Source Message</th>
                      <th>Verbatim Quote</th>
                      <th>Confidence</th>
                    </tr>
                  </thead>
                  <tbody>
                    {items.map(i => (
                      <tr key={i.id} onClick={() => { setSelected(i.id); setActiveTab('requirements') }}>
                        <td>{i.point}</td>
                        <td><span className={`badge badge-${i.status}`}>{STATUS_LABEL[i.status]}</span></td>
                        <td>{i.category || 'functional'}</td>
                        <td>{i.origin}</td>
                        <td>{i.source === 0 ? 'Original request' : i.source > 0 ? `Reply #${i.source}` : 'Manual'}</td>
                        <td>{i.quote ? `“${i.quote}”` : '—'}</td>
                        <td>{i.confidence != null ? `${Math.round(i.confidence * 100)}%` : '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          )}

          {activeTab === 'brief' && (
            <div className="brief-view">
              <section className="panel no-print">
                <div className="panel-head">
                  <h2>Export & Share Project Brief</h2>
                  {shareToken && <span className="badge badge-confirmed">Share link active</span>}
                </div>
                <div className="export-actions">
                  <button className="primary" onClick={() => copyText(briefText, 'Project brief copied.')}>Copy brief</button>
                  <button
                    disabled={!openQuestions.length}
                    onClick={() => copyText(openQuestions.map((q, n) => `${n + 1}. ${q.question}`).join('\n'), 'Clarification questions copied.')}
                  >
                    Copy questions ({openQuestions.length})
                  </button>
                  <button disabled={busy} onClick={() => exportAs('pdf')}>Download PDF</button>
                  <button disabled={busy} onClick={() => exportAs('docx')}>Download DOCX</button>
                  <button disabled={busy} onClick={() => exportAs('csv')}>Export Requirements (CSV)</button>
                  <button disabled={busy} onClick={() => exportAs('json')}>Export JSON</button>
                  <button disabled={busy} onClick={() => exportAs('md')}>Export Markdown</button>
                  <button disabled={busy} onClick={createShare}>{shareToken ? 'Copy share link' : 'Share summary link'}</button>
                  {shareToken && <button className="danger-btn" disabled={busy} onClick={revokeShare}>Revoke share link</button>}
                  <button onClick={shareNative}>Native share</button>
                  <button onClick={() => window.print()}>Printable report</button>
                </div>
                {shareToken && (
                  <p className="hint">Public read-only summary URL: <code>{`${window.location.origin}/#/shared/${shareToken}`}</code></p>
                )}
              </section>

              <section className="panel structured-brief">
                <h1>{structuredBrief.title}</h1>
                <p className="hint">
                  Type: {structuredBrief.project_type}
                  {structuredBrief.confidence != null ? ` • Confidence: ${Math.round(structuredBrief.confidence * 100)}%` : ''}
                </p>
                {structuredBrief.sections.map(sec => (
                  <div key={sec.key} className="brief-section">
                    <h3>{sec.title}</h3>
                    {'content' in sec ? (
                      <p>{sec.content}</p>
                    ) : 'questions' in sec ? (
                      sec.questions.length ? (
                        <ol>{sec.questions.map((q, i) => <li key={i}><b>[{q.impact}]</b> {q.question} <span className="hint">(re: {q.point})</span></li>)}</ol>
                      ) : <p className="hint">{sec.empty_note}</p>
                    ) : 'contradictions' in sec ? (
                      sec.contradictions.length ? (
                        <ol>{sec.contradictions.map((c, i) => <li key={i}>{c.description} — {c.question}</li>)}</ol>
                      ) : <p className="hint">{sec.empty_note}</p>
                    ) : (
                      sec.items.length ? (
                        <ul>
                          {sec.items.map((it, i) => (
                            <li key={i}>
                              {typeof it === 'string' ? it : (
                                <>
                                  <span className={`badge badge-${it.status}`}>{STATUS_LABEL[it.status] || it.status}</span>{' '}
                                  {it.point}
                                  {it.quote ? <span className="hint"> — “{it.quote}”</span> : null}
                                  {it.origin === 'checklist' ? <span className="hint"> (Checklist gap)</span> : null}
                                </>
                              )}
                            </li>
                          ))}
                        </ul>
                      ) : <p className="hint">{sec.empty_note}</p>
                    )}
                  </div>
                ))}
              </section>

              {versions.length > 0 && (
                <section className="panel no-print">
                  <h2>Brief Version History</h2>
                  {versions.map(v => (
                    <div key={v.id} className="version-row">
                      <div>
                        <strong>v{v.version_number}</strong> — {v.summary}
                        <span className="hint"> ({formatTime(v.created_at)})</span>
                      </div>
                      <button type="button" className="small" onClick={() => setPreviewVersion(previewVersion?.id === v.id ? null : v)}>
                        {previewVersion?.id === v.id ? 'Hide snapshot' : 'View snapshot'}
                      </button>
                    </div>
                  ))}
                  {previewVersion && (
                    <pre className="snapshot-pre">{previewVersion.brief_text}</pre>
                  )}
                </section>
              )}
            </div>
          )}
        </>
      )}
    </div>
  )
}
