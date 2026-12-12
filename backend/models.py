from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator

MAX_CHARS = 4000

ProjectType = Literal["website", "mobile_app", "ecommerce", "ai_ml", "saas", "api", "other"]
Status = Literal["confirmed", "unclear", "missing", "resolved", "conflicting"]
AIStatus = Literal["confirmed", "unclear", "missing", "conflicting"]
Impact = Literal["scope", "deadline", "cost", "security", "quality"]
Category = Literal["functional", "non_functional", "technical", "constraint", "business"]


def normalize_project_type(value: Optional[str]) -> str:
    if not value:
        return "other"
    v = value.strip().lower()
    if v == "app":
        return "mobile_app"
    allowed = {"website", "mobile_app", "ecommerce", "ai_ml", "saas", "api", "other"}
    return v if v in allowed else "other"


# What Gemini must return
class AIItem(BaseModel):
    point: str = Field(min_length=1, max_length=500)
    status: AIStatus
    category: Category = "functional"
    quote: Optional[str] = None
    question: Optional[str] = None
    impact: Optional[Impact] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    confidence_reason: Optional[str] = None


class AIContradiction(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quote_a: Optional[str] = None
    quote_b: Optional[str] = None
    question: Optional[str] = None


class AIAnalysis(BaseModel):
    project_type: ProjectType = "other"
    suggested_name: str = ""
    overview: str = ""
    objectives: List[str] = Field(default_factory=list)
    overall_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    confidence_explanation: str = ""
    contradictions: List[AIContradiction] = Field(default_factory=list)
    items: List[AIItem] = Field(default_factory=list)

    @field_validator("project_type", mode="before")
    @classmethod
    def _coerce_project_type(cls, v: Any) -> str:
        return normalize_project_type(v)


class AIUpdate(BaseModel):
    item_id: Optional[str] = None
    point: str = Field(min_length=1, max_length=500)
    quote: str = Field(min_length=1, max_length=1000)
    relation: Literal["answers", "conflicts", "new", "restates"]
    category: Category = "functional"
    impact: Optional[Impact] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    confidence_reason: Optional[str] = None


class AIReply(BaseModel):
    updates: List[AIUpdate] = Field(default_factory=list)
    summary: str = ""


# What the API exchanges with the frontend
class Item(BaseModel):
    id: str
    point: str = Field(min_length=1, max_length=500)
    status: Status
    category: Category = "functional"
    quote: Optional[str] = None
    question: Optional[str] = None
    impact: Optional[Impact] = None
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    confidence_reason: Optional[str] = None
    source: int = 0                # 0 = request, 1+ = client replies, -1 = manual
    start: Optional[int] = None    # UTF-16 offsets, ready for JavaScript
    end: Optional[int] = None
    origin: Literal["ai", "checklist", "code", "user"] = "ai"
    note: Optional[str] = None
    notes: Optional[str] = None
    resolved: bool = False
    contradicts_ids: List[str] = Field(default_factory=list)
    history: List[Dict[str, Any]] = Field(default_factory=list)


class ContradictionRecord(BaseModel):
    id: str
    description: str
    quote_a: Optional[str] = None
    quote_b: Optional[str] = None
    question: Optional[str] = None
    item_ids: List[str] = Field(default_factory=list)
    source: int = 0
    resolved: bool = False
    resolution_note: Optional[str] = None


class AnalyseIn(BaseModel):
    text: str = Field(min_length=10, max_length=MAX_CHARS)
    project_type_hint: Optional[ProjectType] = None
    use_demo: bool = False

    @field_validator("project_type_hint", mode="before")
    @classmethod
    def _coerce_hint(cls, v: Any) -> Optional[str]:
        return normalize_project_type(v) if v else None


class ReplyIn(BaseModel):
    reply: str = Field(min_length=2, max_length=MAX_CHARS)
    reply_index: int = Field(ge=1, le=50)
    items: List[Item] = Field(max_length=150)
    auto_apply: bool = True
    use_demo: bool = False
