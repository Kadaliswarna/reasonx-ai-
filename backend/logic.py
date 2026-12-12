"""Rules enforced in code, so the AI cannot present a guess as a fact."""
import re
import time
import uuid

from models import AIAnalysis, AIReply, ContradictionRecord, Item, normalize_project_type

VAGUE = [
    "modern", "simple", "asap", "quickly", "quick", "soon", "nice", "attractive",
    "user-friendly", "user friendly", "professional", "good", "clean", "fast",
    "cheap", "affordable", "scalable", "secure", "easy", "best", "seamless",
    "robust", "flexible", "efficient",
]

# (point, keywords_regex, question, impact, category)
COMMON_CORE = [
    ("Target users", r"\b(users?|customers?|clients?|audience|buyers?|students?|patients?|staff|admins?|teams?)\b",
     "Who are the primary target users or roles?", "scope", "business"),
    ("Authentication & user accounts", r"\b(log ?in|sign ?up|sign ?in|auth|authentication|oauth|sso|accounts?|password)\b",
     "How should users authenticate (email/password, OAuth, SSO, or no login)?", "security", "technical"),
    ("Database & data storage", r"\b(database|postgres|mysql|sqlite|mongo|storage|data|records?)\b",
     "What data needs to be persisted, and are there database preferences?", "scope", "technical"),
    ("Security & privacy requirements", r"\b(security|encrypt|gdpr|hipaa|pci|privacy|ssl|https|compliance|roles?|permissions?)\b",
     "What security, compliance, or data privacy standards must be met?", "security", "non_functional"),
    ("Third-party integrations", r"\b(integrat|webhook|crm|erp|email|sms|whatsapp|maps|analytics|stripe|razorpay|upi|paypal)\b",
     "Which third-party services or APIs must this connect with?", "scope", "technical"),
    ("Deadline", r"deadline|date|\basap\b|week|month|\bdays?\b|quickly|soon|go live|launch|january|february|march|april|may|june|july|august|september|october|november|december",
     "What target launch date or milestone schedule do you have?", "deadline", "constraint"),
    ("Budget", r"budget|price|quote|cost|affordable|₹|\$|\brs\.?\s?\d|\binr\b|\busd\b",
     "What budget range is allocated for this project?", "cost", "constraint"),
    ("Maintenance & support", r"maintain|maintenance|support|sla|post[- ]launch|updates?",
     "Who will handle ongoing maintenance and support after launch?", "cost", "business"),
]

CHECKLIST = {
    "website": [
        ("Pages needed", r"\bpages?\b|home|about|contact|landing|menu|blog",
         "Which pages do you need on the site?", "scope", "functional"),
        ("Content and photos", r"content|photo|image|\btext\b|copy|media",
         "Who will provide the text and photos?", "scope", "business"),
        ("Platform & responsiveness", r"mobile|responsive|desktop|tablet|browser",
         "Should the site be optimized for mobile, desktop, or both?", "quality", "non_functional"),
        ("Domain and hosting", r"domain|hosting|server|vercel|netlify|aws|cloud",
         "Do you already have a domain and hosting?", "cost", "technical"),
        ("Deadline", r"deadline|date|\basap\b|week|month|\bdays?\b|quickly|soon|go live",
         "What date do you need the site live?", "deadline", "constraint"),
        ("Budget", r"budget|price|quote|₹|\brs\.?\s?\d|\$",
         "What budget range do you have in mind?", "cost", "constraint"),
        ("Authentication & user accounts", r"\b(log ?in|sign ?up|account|auth)\b",
         "Do visitors or admins need accounts or login access?", "security", "technical"),
        ("Security & privacy requirements", r"\b(security|privacy|gdpr|https|ssl)\b",
         "Are there privacy, cookie consent, or security requirements?", "security", "non_functional"),
        ("Maintenance & support", r"maintain|maintenance|support",
         "Who will maintain and update the website after launch?", "cost", "business"),
    ],
    "mobile_app": [
        ("Target platforms", r"android|\bios\b|iphone|ipad|platform|cross[- ]platform|react native|flutter",
         "Should the app run on Android, iOS, or both?", "scope", "technical"),
        ("User accounts", r"log ?in|sign ?up|account|auth",
         "Do users need to sign in?", "scope", "functional"),
        ("Backend & database", r"backend|api|database|server|sync|cloud",
         "What backend APIs or database storage does the app require?", "scope", "technical"),
        ("Offline & push notifications", r"offline|push|notification|alert",
         "Does the app need offline support or push notifications?", "scope", "functional"),
        ("App store publishing", r"play store|app store|publish|release|store",
         "Do you have Apple/Google developer accounts for store submission?", "deadline", "business"),
        ("Security & privacy requirements", r"security|privacy|biometric|encrypt|gdpr",
         "What security or data privacy rules apply to user data?", "security", "non_functional"),
        ("Deadline", r"deadline|date|\basap\b|week|month|\bdays?\b|quickly|soon|launch",
         "What date do you need the app ready?", "deadline", "constraint"),
        ("Budget", r"budget|price|quote|₹|\brs\.?\s?\d|\$",
         "What budget range do you have in mind?", "cost", "constraint"),
        ("Maintenance", r"maintain|maintenance|support",
         "Who will maintain the app after launch?", "cost", "business"),
    ],
    "ecommerce": [
        ("Target users", r"customer|buyer|seller|vendor|admin|b2b|b2c",
         "Is this B2C, B2B, or a multi-vendor marketplace?", "scope", "business"),
        ("Product catalog & variants", r"catalog|products?|sku|variants?|categories|inventory|stock",
         "How many products/variants do you have and who manages inventory?", "scope", "functional"),
        ("Payment gateway", r"payment|gateway|stripe|razorpay|upi|paypal|cod|cash on delivery|card",
         "Which payment gateways and methods (UPI, cards, COD, etc.) are required?", "scope", "technical"),
        ("Shipping, delivery & taxes", r"shipping|delivery|tax|gst|vat|courier|tracking",
         "What are your shipping zones, delivery charges, and tax rules?", "scope", "business"),
        ("Authentication & user accounts", r"log ?in|sign ?up|account|guest checkout|auth",
         "Should customers support guest checkout, user accounts, or both?", "scope", "functional"),
        ("Database & hosting", r"database|hosting|cloud|server|shopify|woocommerce|custom",
         "What hosting infrastructure or e-commerce stack is preferred?", "cost", "technical"),
        ("Security & PCI compliance", r"security|pci|ssl|https|fraud|privacy",
         "What payment security and customer data protection standards are required?", "security", "non_functional"),
        ("Deadline", r"deadline|date|\basap\b|week|month|\bdays?\b|quickly|soon|go live|launch",
         "When do you need the store to launch?", "deadline", "constraint"),
        ("Budget", r"budget|price|quote|₹|\brs\.?\s?\d|\$",
         "What is your target budget range?", "cost", "constraint"),
        ("Maintenance & support", r"maintain|maintenance|support",
         "Who will handle ongoing store updates and support?", "cost", "business"),
    ],
    "ai_ml": [
        ("Target users & workflow", r"users?|analyst|operator|customer|workflow|dashboard",
         "Who will use the AI predictions and how do they act on them?", "scope", "business"),
        ("Training & input data", r"dataset|training data|data source|csv|images?|text|corpus|labeled",
         "What input/training data is available, in what format and volume?", "scope", "technical"),
        ("Accuracy & evaluation metrics", r"accuracy|precision|recall|f1|benchmark|evaluation|hallucination",
         "What minimum accuracy or quality metric defines success?", "quality", "non_functional"),
        ("Latency & throughput", r"latency|real[- ]time|batch|throughput|concurrent|fast",
         "Does inference need to be real-time or batch, and at what volume?", "quality", "non_functional"),
        ("Model hosting & API cost", r"openai|gemini|claude|local|gpu|cloud|token|hosting|budget",
         "Should models run via third-party APIs or self-hosted infrastructure, and what is the usage budget?", "cost", "technical"),
        ("Privacy, PII & guardrails", r"privacy|pii|gdpr|hipaa|security|fallback|human",
         "What data privacy rules and fallback behavior when AI is uncertain are required?", "security", "non_functional"),
        ("Deadline", r"deadline|date|\basap\b|week|month|\bdays?\b|quickly|soon|launch",
         "What is the target timeline for MVP and production?", "deadline", "constraint"),
        ("Budget", r"budget|price|quote|₹|\brs\.?\s?\d|\$",
         "What budget covers development and ongoing model/compute costs?", "cost", "constraint"),
    ],
    "saas": [
        ("Target users & roles", r"tenant|organization|team|role|admin|rbac|customer|b2b",
         "Who are the tenant roles and permissions (e.g., owner, admin, member)?", "scope", "business"),
        ("Authentication & SSO", r"log ?in|sign ?up|auth|sso|saml|oauth|mfa",
         "What authentication methods (email/password, OAuth, SSO, MFA) are needed?", "security", "technical"),
        ("Subscription billing & plans", r"billing|subscription|plan|tier|stripe|trial|invoice",
         "What pricing tiers, trials, or billing integration (e.g. Stripe) do you need?", "scope", "business"),
        ("Database & multi-tenancy", r"database|tenant|isolation|postgres|storage|backup",
         "How should tenant data be isolated, backed up, and exported?", "security", "technical"),
        ("Hosting, monitoring & SLA", r"hosting|cloud|aws|uptime|sla|monitoring|logging",
         "What hosting environment, uptime SLA, and monitoring are expected?", "quality", "technical"),
        ("Integrations & API", r"api|webhook|integrat|slack|zapier|crm",
         "Are public APIs, webhooks, or third-party integrations needed?", "scope", "technical"),
        ("Deadline", r"deadline|date|\basap\b|week|month|\bdays?\b|quickly|soon|launch",
         "What is the target launch date for MVP?", "deadline", "constraint"),
        ("Budget", r"budget|price|quote|₹|\brs\.?\s?\d|\$",
         "What budget range is available for development and hosting?", "cost", "constraint"),
        ("Maintenance & support", r"maintain|maintenance|support",
         "What post-launch support and maintenance model is expected?", "cost", "business"),
    ],
    "api": [
        ("Consumers & target users", r"client|consumer|mobile|web|partner|internal|external|developer",
         "Who will consume this API (internal apps, partners, or public developers)?", "scope", "business"),
        ("Endpoints & data schema", r"endpoint|rest|graphql|grpc|payload|schema|json|crud",
         "What core endpoints, operations, and data schemas are required?", "scope", "functional"),
        ("Authentication & authorization", r"api key|oauth|jwt|bearer|auth|scope|permission",
         "How should API consumers authenticate and authorize requests?", "security", "technical"),
        ("Rate limiting & quotas", r"rate limit|throttl|quota|requests per|tps|rps",
         "What rate limits, quotas, or SLA latency targets are required?", "quality", "non_functional"),
        ("Database & caching", r"database|postgres|redis|cache|storage",
         "What persistence layer and caching strategy should be used?", "scope", "technical"),
        ("Hosting, versioning & docs", r"openapi|swagger|version|hosting|docker|cloud|docs",
         "Where will the API be hosted and how should versioning/OpenAPI docs work?", "scope", "technical"),
        ("Deadline", r"deadline|date|\basap\b|week|month|\bdays?\b|quickly|soon",
         "When does the API need to be ready?", "deadline", "constraint"),
        ("Budget", r"budget|price|quote|₹|\brs\.?\s?\d|\$",
         "What budget range is allocated?", "cost", "constraint"),
    ],
}
CHECKLIST["app"] = CHECKLIST["mobile_app"]

_PLAIN = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"'})  # same length


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def _history_entry(action: str, summary: str, actor: str = "system", before=None, after=None) -> dict:
    return {
        "timestamp": round(time.time(), 3),
        "action": action,
        "actor": actor,
        "summary": summary,
        "before": before,
        "after": after,
    }


def find_quote(text: str, quote: str | None):
    """Return (start, end) in UTF-16 units if the quote really occurs in text."""
    words = (quote or "").translate(_PLAIN).strip(" .,!?;:\"'").split()
    if not words:
        return None
    pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, words)) + r"(?!\w)"
    match = re.search(pattern, text.translate(_PLAIN), re.IGNORECASE)
    if not match:
        return None
    units = lambda i: len(text[:i].encode("utf-16-le")) // 2
    return units(match.start()), units(match.end())


def has_word(text: str, word: str) -> bool:
    return re.search(rf"(?<![\w-]){re.escape(word)}(?![\w-])", text, re.IGNORECASE) is not None


def verify(item: Item, text: str) -> Item:
    if item.status == "missing":
        item.quote = item.start = item.end = None
        if item.confidence is None:
            item.confidence = 0.35
        item.confidence_reason = item.confidence_reason or "Omitted from client request; flagged for confirmation."
        return item

    span = find_quote(text, item.quote)
    if span:
        item.start, item.end = span
        if item.confidence is None:
            item.confidence = 0.9 if item.status == "confirmed" else 0.55
        if not item.confidence_reason:
            item.confidence_reason = (
                "Supported by an exact quote in the client message."
                if item.status == "confirmed"
                else "Quoted from source text, but wording requires clarification."
            )
    else:
        if item.status == "confirmed":
            item.status = "unclear"
        item.note = "No matching quote in the source text, so this is not confirmed."
        item.quote = item.start = item.end = None
        item.question = item.question or f"Can you confirm this: {item.point}?"
        item.impact = item.impact or "scope"
        item.confidence = min(item.confidence or 0.4, 0.4)
        item.confidence_reason = "Demoted because no exact source quote matched the client text."
    return item


def _detect_deterministic_contradictions(text: str) -> list[ContradictionRecord]:
    """Deterministic checks for obvious self-contradictions inside a single request."""
    found: list[ContradictionRecord] = []
    pairs = [
        (r"\bfree delivery\b", r"\b(delivery fee|delivery charge|charge(?:s)? for delivery|paid delivery)\b",
         "Free delivery vs paid delivery fee", "Is delivery free or does a delivery fee apply?"),
        (r"\bno login\b|\bwithout login\b|\bno accounts?\b", r"\b(user login|user accounts?|sign ?up|log ?in required)\b",
         "No login vs user login required", "Should users have accounts/login or access without logging in?"),
        (r"\boffline only\b", r"\b(cloud sync|real[- ]time online|web[- ]only)\b",
         "Offline-only vs online/cloud requirement", "Should the app work offline-only or require online cloud connectivity?"),
    ]
    for pat_a, pat_b, desc, question in pairs:
        ma = re.search(pat_a, text, re.IGNORECASE)
        mb = re.search(pat_b, text, re.IGNORECASE)
        if ma and mb:
            found.append(ContradictionRecord(
                id=new_id(),
                description=desc,
                quote_a=ma.group(0),
                quote_b=mb.group(0),
                question=question,
                source=0,
                resolved=False,
            ))
    return found


def _apply_contradictions(ai_contradictions, text: str, items: list[Item]) -> list[ContradictionRecord]:
    records: list[ContradictionRecord] = []
    seen_pairs: set[tuple[str, str]] = set()

    for c in ai_contradictions:
        qa = c.quote_a if find_quote(text, c.quote_a) else None
        qb = c.quote_b if find_quote(text, c.quote_b) else None
        if not (qa or qb):
            continue
        key = ((qa or "").lower(), (qb or "").lower())
        seen_pairs.add(key)
        linked = [
            i.id for i in items
            if i.quote and ((qa and qa.lower() in i.quote.lower()) or (qb and qb.lower() in i.quote.lower()))
        ]
        for item in items:
            if item.id in linked and item.status == "confirmed":
                item.status = "conflicting"
                item.note = f"Potential contradiction: {c.description}"
                item.question = item.question or c.question or "Which of these conflicting statements should apply?"
                item.confidence = min(item.confidence or 0.5, 0.45)
                item.confidence_reason = "Flagged due to conflicting statement in the same request."
        records.append(ContradictionRecord(
            id=new_id(),
            description=c.description,
            quote_a=qa,
            quote_b=qb,
            question=c.question or "Which statement is correct?",
            item_ids=linked,
            source=0,
            resolved=False,
        ))

    for det in _detect_deterministic_contradictions(text):
        key = ((det.quote_a or "").lower(), (det.quote_b or "").lower())
        if key not in seen_pairs:
            records.append(det)
    return records


def build_brief(ai: AIAnalysis, text: str) -> list[Item]:
    items = [verify(Item(id=new_id(), **i.model_dump()), text) for i in ai.items]

    # A vague word cannot be a confirmed requirement
    for word in VAGUE:
        if not has_word(text, word):
            continue
        covering = [i for i in items if i.quote and has_word(i.quote, word)]
        for item in covering:
            if item.status == "confirmed" and has_word(item.point, word):
                item.status = "unclear"
                item.note = f'"{word}" is open to interpretation.'
                item.question = item.question or f'What does "{word}" mean to you?'
                item.impact = item.impact or "scope"
                item.confidence = min(item.confidence or 0.5, 0.5)
                item.confidence_reason = f'Contains subjective term "{word}" without measurable acceptance criteria.'
        if not covering:
            span = find_quote(text, word)
            if span:
                start, end = span
                items.append(Item(
                    id=new_id(),
                    point=f'"{word}" is not defined',
                    status="unclear",
                    category="non_functional",
                    quote=word,
                    start=start,
                    end=end,
                    origin="code",
                    impact="scope",
                    confidence=0.4,
                    confidence_reason=f'Subjective term "{word}" flagged automatically by rule engine.',
                    question=f'What does "{word}" mean to you? An example or measurable target would help.',
                ))

    covered = " ".join(f"{i.point} {i.question or ''} {i.quote or ''}" for i in items)
    ptype = normalize_project_type(ai.project_type)
    checklist_rows = CHECKLIST.get(ptype, [])
    for row in checklist_rows:
        point, keywords, question, impact = row[:4]
        category = row[4] if len(row) > 4 else "technical"
        if not re.search(keywords, covered, re.IGNORECASE) and not re.search(keywords, text, re.IGNORECASE):
            items.append(Item(
                id=new_id(),
                point=point,
                status="missing",
                category=category,
                question=question,
                impact=impact,
                origin="checklist",
                confidence=0.3,
                confidence_reason=f"Standard {ptype.replace('_', ' ')} checklist item not mentioned in request.",
            ))

    for item in items:
        if not item.history:
            item.history = [_history_entry("created", f"Initial analysis ({item.origin})", "ai" if item.origin == "ai" else "system")]
    return items


def _fallback_project_name(text: str, ptype: str) -> str:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    words = [w.strip(".,!?;:\"'") for w in clean.split() if w.strip(".,!?;:\"'")]
    snippet = " ".join(words[:6])
    if len(snippet) > 48:
        snippet = snippet[:48].rsplit(" ", 1)[0]
    label = ptype.replace("_", " ").title()
    return f"{snippet} ({label})" if snippet else f"New {label} Project"


def build_analysis_bundle(ai: AIAnalysis, text: str) -> dict:
    items = build_brief(ai, text)
    ptype = normalize_project_type(ai.project_type)
    if ptype == "other":
        covered = " ".join(f"{i.point} {i.question or ''} {i.quote or ''}" for i in items)
        for point, keywords, question, impact, category in COMMON_CORE:
            if not re.search(keywords, covered, re.IGNORECASE) and not re.search(keywords, text, re.IGNORECASE):
                items.append(Item(
                    id=new_id(),
                    point=point,
                    status="missing",
                    category=category,
                    question=question,
                    impact=impact,
                    origin="checklist",
                    confidence=0.3,
                    confidence_reason="Standard software project checklist item not mentioned in request.",
                    history=[_history_entry("created", "Initial analysis (checklist)", "system")],
                ))
    contradictions = _apply_contradictions(ai.contradictions, text, items)

    confirmed = sum(1 for i in items if i.status == "confirmed")
    total = max(1, len(items))
    ratio = confirmed / total
    calibrated = round(min(ai.overall_confidence or 0.7, 0.35 + ratio * 0.55), 2)
    if contradictions:
        calibrated = min(calibrated, 0.5)

    explanation = ai.confidence_explanation.strip() if ai.confidence_explanation else ""
    uncertainty_note = (
        f"Score ({int(calibrated * 100)}%) reflects quote verification and clarity ({confirmed}/{len(items)} confirmed); "
        "it is not proof of completeness and requires human review."
    )
    full_explanation = f"{explanation} {uncertainty_note}".strip()

    suggested_name = (getattr(ai, "suggested_name", "") or "").strip()[:120] or _fallback_project_name(text, ptype)

    return {
        "project_type": ptype,
        "suggested_name": suggested_name,
        "overview": ai.overview.strip() or text.strip()[:180],
        "objectives": [o for o in ai.objectives if o.strip()],
        "overall_confidence": calibrated,
        "confidence_explanation": full_explanation,
        "contradictions": [c.model_dump() for c in contradictions],
        "items": items,
    }


def apply_reply(ai: AIReply, items: list[Item], reply: str, index: int, auto_apply: bool = True):
    """Merge or stage a client reply. Never silently replaces a confirmed point."""
    items_copy = [i.model_copy(deep=True) for i in items]
    by_id = {i.id: i for i in items_copy}

    changes, proposed_changes, conflicts, rejected = [], [], [], []
    answered_questions, new_requirements = [], []

    for update in ai.updates:
        if update.relation == "restates":
            continue
        span = find_quote(reply, update.quote)
        if not span:
            rejected.append(update.point)
            continue

        proposed = Item(
            id=new_id(),
            point=update.point,
            status="confirmed",
            category=update.category,
            quote=update.quote,
            impact=update.impact,
            confidence=update.confidence if update.confidence is not None else 0.88,
            confidence_reason=update.confidence_reason or f"Quoted directly from client reply #{index}.",
            source=index,
            start=span[0],
            end=span[1],
            origin="ai",
            resolved=True,
        )

        old = by_id.get(update.item_id or "")
        if old and (old.status in ("confirmed", "resolved") or update.relation == "conflicts"):
            proposed.id = old.id
            proposed.history = list(old.history) + [
                _history_entry("conflict_detected", f"Reply #{index} proposed conflicting change", "client_reply", old.point, proposed.point)
            ]
            conflicts.append({
                "id": new_id(),
                "before": old.model_dump(),
                "after": proposed.model_dump(),
                "reason": update.confidence_reason or "Contradicts an earlier confirmed requirement.",
                "resolution": "pending",
            })
        elif old:
            proposed.id = old.id
            proposed.notes = old.notes
            proposed.history = list(old.history) + [
                _history_entry("reply_answered", f"Answered via client reply #{index}", "client_reply", old.point, proposed.point)
            ]
            diff = {
                "id": new_id(),
                "before": old.model_dump(),
                "after": proposed.model_dump(),
                "relation": update.relation,
                "question_answered": old.question,
                "decision": "approved" if auto_apply else "pending",
            }
            changes.append({"before": old.model_dump(), "after": proposed.model_dump()})
            proposed_changes.append(diff)
            if old.question:
                answered_questions.append({
                    "item_id": old.id,
                    "question": old.question,
                    "previous_point": old.point,
                    "answer_quote": update.quote,
                    "proposed_point": update.point,
                })
            if auto_apply:
                idx = items_copy.index(old)
                items_copy[idx] = proposed
                by_id[old.id] = proposed
        else:
            proposed.history = [_history_entry("reply_new", f"Introduced in client reply #{index}", "client_reply", None, proposed.point)]
            diff = {
                "id": new_id(),
                "before": None,
                "after": proposed.model_dump(),
                "relation": "new",
                "question_answered": None,
                "decision": "approved" if auto_apply else "pending",
            }
            changes.append({"before": None, "after": proposed.model_dump()})
            proposed_changes.append(diff)
            new_requirements.append(proposed.model_dump())
            if auto_apply:
                items_copy.append(proposed)
                by_id[proposed.id] = proposed

    still_unresolved = [
        {"id": i.id, "point": i.point, "status": i.status, "question": i.question}
        for i in items_copy
        if i.status in ("unclear", "missing", "conflicting")
    ]

    return {
        "items": items_copy if auto_apply else items,
        "changes": changes,
        "proposed_changes": proposed_changes,
        "conflicts": conflicts,
        "answered_questions": answered_questions,
        "new_requirements": new_requirements,
        "still_unresolved": still_unresolved,
        "rejected": rejected,
        "summary": ai.summary or f"Processed reply #{index}.",
    }
