/**
 * Client-side 12-section structured brief generator matching backend/brief.py.
 */

export function buildStructuredBrief({
  name = 'Untitled Project',
  projectType = 'other',
  text = '',
  items = [],
  overview = '',
  objectives = [],
  contradictions = [],
  pendingConflicts = [],
  confidence = null,
  confidenceExplanation = '',
}) {
  const rows = Array.isArray(items) ? items : []
  const confirmed = rows.filter(i => i.status === 'confirmed' || i.status === 'resolved')
  const unclear = rows.filter(i => i.status === 'unclear')
  const missing = rows.filter(i => i.status === 'missing')
  const conflictingItems = rows.filter(i => i.status === 'conflicting')

  const functional = rows.filter(i => (i.category || 'functional') === 'functional')
  const nonFunctional = rows.filter(i => i.category === 'non_functional')
  const technical = rows.filter(i => i.category === 'technical')

  const budgetRe = /\b(budget|cost|price|deadline|date|january|february|march|april|may|june|july|august|september|october|november|december|rs\.?|₹|\$)\b/i
  const budgetDeadline = confirmed.filter(
    i => i.category === 'constraint' || i.impact === 'cost' || i.impact === 'deadline' || budgetRe.test(i.point || '')
  )

  const questions = rows
    .filter(i => i.status !== 'confirmed' && i.status !== 'resolved' && i.question)
    .map(i => ({
      id: i.id,
      question: i.question,
      impact: i.impact || 'scope',
      status: i.status,
      point: i.point,
    }))

  const unresolvedContradictions = []
  for (const c of contradictions || []) {
    if (!c.resolved) {
      unresolvedContradictions.push({
        description: c.description || '',
        quote_a: c.quote_a,
        quote_b: c.quote_b,
        question: c.question,
      })
    }
  }
  for (const c of pendingConflicts || []) {
    if ((c.resolution || 'pending') === 'pending') {
      unresolvedContradictions.push({
        description: `"${c.before?.point || ''}" vs "${c.after?.point || ''}"`,
        quote_a: c.before?.quote,
        quote_b: c.after?.quote,
        question: c.reason || 'Which requirement should take precedence?',
      })
    }
  }
  for (const i of conflictingItems) {
    unresolvedContradictions.push({
      description: i.point || '',
      quote_a: i.quote,
      quote_b: null,
      question: i.question || 'Requires client clarification.',
    })
  }

  const assumptions = rows.filter(
    i => i.origin === 'checklist' || i.origin === 'code' || ((i.status === 'unclear' || i.status === 'missing') && i.origin !== 'user')
  )

  const safeObjectives = (objectives || []).filter(o => o && o.trim())
  const finalObjectives = safeObjectives.length
    ? safeObjectives
    : confirmed.slice(0, 4).map(c => `Deliver confirmed capability: ${c.point}`)

  return {
    title: name || 'Untitled Project',
    project_type: (projectType || 'other').replace(/_/g, ' ').replace(/\b\w/g, ch => ch.toUpperCase()),
    confidence,
    confidence_explanation: confidenceExplanation || '',
    sections: [
      {
        number: 1,
        key: 'overview',
        title: '1. Project Overview',
        content: (overview || '').trim() || (text ? text.trim().slice(0, 280) : 'No client request analysed yet.'),
      },
      {
        number: 2,
        key: 'objectives',
        title: '2. Project Objectives',
        items: finalObjectives,
        empty_note: 'No explicit objectives stated by the client yet.',
      },
      {
        number: 3,
        key: 'confirmed',
        title: '3. Confirmed Requirements (Client-Verified)',
        items: confirmed,
        empty_note: 'No confirmed requirements yet.',
      },
      {
        number: 4,
        key: 'unclear',
        title: '4. Unclear Requirements (Needs Clarification)',
        items: unclear,
        empty_note: 'No unclear requirements.',
      },
      {
        number: 5,
        key: 'missing',
        title: '5. Missing Information (Not Provided by Client)',
        items: missing,
        empty_note: 'No missing information flagged.',
      },
      {
        number: 6,
        key: 'functional',
        title: '6. Functional Requirements',
        items: functional,
        empty_note: 'No functional requirements identified.',
      },
      {
        number: 7,
        key: 'non_functional',
        title: '7. Non-Functional Requirements',
        items: nonFunctional,
        empty_note: 'No non-functional requirements specified by client.',
      },
      {
        number: 8,
        key: 'technical',
        title: '8. Technical Considerations',
        items: technical,
        empty_note: 'No technical considerations specified yet.',
      },
      {
        number: 9,
        key: 'budget_deadline',
        title: '9. Budget & Deadline Information',
        items: budgetDeadline,
        empty_note: 'Not provided by client (never invented).',
      },
      {
        number: 10,
        key: 'questions',
        title: '10. Open Clarification Questions',
        questions,
        empty_note: 'All open questions have been resolved.',
      },
      {
        number: 11,
        key: 'contradictions',
        title: '11. Unresolved Contradictions',
        contradictions: unresolvedContradictions,
        empty_note: 'No unresolved contradictions.',
      },
      {
        number: 12,
        key: 'assumptions',
        title: '12. Assumptions & Gaps Requiring Client Approval',
        items: assumptions,
        empty_note: 'No unapproved assumptions remaining.',
      },
    ],
  }
}

function formatItemLine(i) {
  const tag = (i.status || 'unclear').toUpperCase()
  const src = i.source ?? 0
  const srcLabel = src === 0 ? 'Original request' : src > 0 ? `Client reply #${src}` : 'Manual entry'
  let line = `- [${tag}] ${i.point}`
  if (i.quote) line += ` (Source: ${srcLabel} — "${i.quote}")`
  else if (i.origin === 'checklist') line += ' (Checklist suggestion — unconfirmed)'
  if (i.notes) line += ` [Note: ${i.notes}]`
  return line
}

export function formatBriefText(structured) {
  const lines = [
    `PROJECT BRIEF: ${structured.title}`,
    `Project Type: ${structured.project_type}`,
  ]
  if (structured.confidence != null) {
    lines.push(`Analysis Confidence: ${Math.round(structured.confidence * 100)}% — ${structured.confidence_explanation}`)
  }
  lines.push('')

  for (const sec of structured.sections) {
    lines.push(sec.title)
    lines.push('-'.repeat(sec.title.length))
    if ('content' in sec) {
      lines.push(sec.content)
    } else if ('questions' in sec) {
      if (sec.questions.length) {
        sec.questions.forEach((q, idx) => {
          lines.push(`${idx + 1}. [${q.impact}] ${q.question} (re: ${q.point})`)
        })
      } else {
        lines.push(sec.empty_note)
      }
    } else if ('contradictions' in sec) {
      if (sec.contradictions.length) {
        sec.contradictions.forEach((c, idx) => {
          let detail = c.description
          if (c.quote_a || c.quote_b) detail += ` ("${c.quote_a || '?'}" vs "${c.quote_b || '?'}")`
          lines.push(`${idx + 1}. ${detail} — Question: ${c.question || ''}`)
        })
      } else {
        lines.push(sec.empty_note)
      }
    } else {
      const list = sec.items || []
      if (list.length) {
        for (const item of list) {
          lines.push(typeof item === 'string' ? `- ${item}` : formatItemLine(item))
        }
      } else {
        lines.push(sec.empty_note)
      }
    }
    lines.push('')
  }
  return lines.join('\n').trim()
}
