"""Intelligent 12-section structured project brief generator."""
import re
from typing import Any


def _item_dict(i: Any) -> dict:
    return i.model_dump() if hasattr(i, "model_dump") else dict(i)


def _format_item(i: dict, include_quote: bool = True) -> str:
    tag = (i.get("status") or "unclear").upper()
    origin = i.get("origin") or "ai"
    src = i.get("source", 0)
    src_label = "Original request" if src == 0 else (f"Client reply #{src}" if src > 0 else "Manual entry")
    line = f"- [{tag}] {i.get('point', '')}"
    if include_quote and i.get("quote"):
        line += f' (Source: {src_label} — "{i["quote"]}")'
    elif origin == "checklist":
        line += " (Checklist suggestion — unconfirmed)"
    if i.get("notes"):
        line += f" [Note: {i['notes']}]"
    return line


def build_structured_brief(
    name: str,
    project_type: str,
    text: str,
    items: list[Any],
    overview: str = "",
    objectives: list[str] | None = None,
    contradictions: list[dict] | None = None,
    pending_conflicts: list[dict] | None = None,
    confidence: float | None = None,
    confidence_explanation: str = "",
) -> dict:
    rows = [_item_dict(i) for i in (items or [])]
    confirmed = [i for i in rows if i.get("status") in ("confirmed", "resolved")]
    unclear = [i for i in rows if i.get("status") == "unclear"]
    missing = [i for i in rows if i.get("status") == "missing"]
    conflicting_items = [i for i in rows if i.get("status") == "conflicting"]

    functional = [i for i in rows if (i.get("category") or "functional") == "functional"]
    non_functional = [i for i in rows if i.get("category") == "non_functional"]
    technical = [i for i in rows if i.get("category") == "technical"]

    budget_deadline = [
        i for i in rows
        if i.get("status") in ("confirmed", "resolved")
        and (
            i.get("category") == "constraint"
            or i.get("impact") in ("cost", "deadline")
            or re.search(r"\b(budget|cost|price|deadline|date|january|february|march|april|may|june|july|august|september|october|november|december|rs\.?|₹|\$)\b", i.get("point", ""), re.I)
        )
    ]

    questions = [
        {
            "id": i.get("id"),
            "question": i["question"],
            "impact": i.get("impact") or "scope",
            "status": i.get("status"),
            "point": i.get("point"),
        }
        for i in rows
        if i.get("status") not in ("confirmed", "resolved") and i.get("question")
    ]

    unresolved_contradictions = []
    for c in (contradictions or []):
        if not c.get("resolved"):
            unresolved_contradictions.append({
                "description": c.get("description", ""),
                "quote_a": c.get("quote_a"),
                "quote_b": c.get("quote_b"),
                "question": c.get("question"),
            })
    for c in (pending_conflicts or []):
        if c.get("resolution", "pending") == "pending":
            before = c.get("before", {})
            after = c.get("after", {})
            unresolved_contradictions.append({
                "description": f'"{before.get("point", "")}" vs "{after.get("point", "")}"',
                "quote_a": before.get("quote"),
                "quote_b": after.get("quote"),
                "question": c.get("reason") or "Which requirement should take precedence?",
            })
    for i in conflicting_items:
        unresolved_contradictions.append({
            "description": i.get("point", ""),
            "quote_a": i.get("quote"),
            "quote_b": None,
            "question": i.get("question") or "Requires client clarification.",
        })

    assumptions = [
        i for i in rows
        if i.get("origin") in ("checklist", "code")
        or (i.get("status") in ("unclear", "missing") and i.get("origin") != "user")
    ]

    safe_objectives = [o for o in (objectives or []) if o and o.strip()]
    if not safe_objectives and confirmed:
        safe_objectives = [f"Deliver confirmed capability: {c['point']}" for c in confirmed[:4]]

    return {
        "title": name or "Untitled Project",
        "project_type": (project_type or "other").replace("_", " ").title(),
        "confidence": confidence,
        "confidence_explanation": confidence_explanation,
        "sections": [
            {
                "number": 1,
                "key": "overview",
                "title": "1. Project Overview",
                "content": overview.strip() or (text.strip()[:280] if text else "No client request analysed yet."),
                "client_sourced": bool(text.strip()),
            },
            {
                "number": 2,
                "key": "objectives",
                "title": "2. Project Objectives",
                "items": safe_objectives,
                "empty_note": "No explicit objectives stated by the client yet.",
            },
            {
                "number": 3,
                "key": "confirmed",
                "title": "3. Confirmed Requirements (Client-Verified)",
                "items": confirmed,
                "empty_note": "No confirmed requirements yet.",
            },
            {
                "number": 4,
                "key": "unclear",
                "title": "4. Unclear Requirements (Needs Clarification)",
                "items": unclear,
                "empty_note": "No unclear requirements.",
            },
            {
                "number": 5,
                "key": "missing",
                "title": "5. Missing Information (Not Provided by Client)",
                "items": missing,
                "empty_note": "No missing information flagged.",
            },
            {
                "number": 6,
                "key": "functional",
                "title": "6. Functional Requirements",
                "items": functional,
                "empty_note": "No functional requirements identified.",
            },
            {
                "number": 7,
                "key": "non_functional",
                "title": "7. Non-Functional Requirements",
                "items": non_functional,
                "empty_note": "No non-functional requirements specified by client.",
            },
            {
                "number": 8,
                "key": "technical",
                "title": "8. Technical Considerations",
                "items": technical,
                "empty_note": "No technical considerations specified yet.",
            },
            {
                "number": 9,
                "key": "budget_deadline",
                "title": "9. Budget & Deadline Information",
                "items": budget_deadline,
                "empty_note": "Not provided by client (never invented).",
            },
            {
                "number": 10,
                "key": "questions",
                "title": "10. Open Clarification Questions",
                "questions": questions,
                "empty_note": "All open questions have been resolved.",
            },
            {
                "number": 11,
                "key": "contradictions",
                "title": "11. Unresolved Contradictions",
                "contradictions": unresolved_contradictions,
                "empty_note": "No unresolved contradictions.",
            },
            {
                "number": 12,
                "key": "assumptions",
                "title": "12. Assumptions & Gaps Requiring Client Approval",
                "items": assumptions,
                "empty_note": "No unapproved assumptions remaining.",
            },
        ],
    }


def format_brief_text(structured: dict) -> str:
    lines = [
        f"PROJECT BRIEF: {structured['title']}",
        f"Project Type: {structured['project_type']}",
    ]
    if structured.get("confidence") is not None:
        lines.append(f"Analysis Confidence: {int(round(structured['confidence'] * 100))}% — {structured.get('confidence_explanation', '')}")
    lines.append("")

    for sec in structured["sections"]:
        lines.append(sec["title"])
        lines.append("-" * len(sec["title"]))
        if "content" in sec:
            lines.append(sec["content"])
        elif "questions" in sec:
            qs = sec["questions"]
            if qs:
                for idx, q in enumerate(qs, 1):
                    lines.append(f"{idx}. [{q['impact']}] {q['question']} (re: {q['point']})")
            else:
                lines.append(sec["empty_note"])
        elif "contradictions" in sec:
            cs = sec["contradictions"]
            if cs:
                for idx, c in enumerate(cs, 1):
                    detail = c["description"]
                    if c.get("quote_a") or c.get("quote_b"):
                        detail += f' ("{c.get("quote_a") or "?"}" vs "{c.get("quote_b") or "?"}")'
                    lines.append(f"{idx}. {detail} — Question: {c.get('question', '')}")
            else:
                lines.append(sec["empty_note"])
        else:
            items = sec.get("items") or []
            if items:
                for item in items:
                    if isinstance(item, str):
                        lines.append(f"- {item}")
                    else:
                        lines.append(_format_item(item))
            else:
                lines.append(sec["empty_note"])
        lines.append("")

    return "\n".join(lines).strip()
