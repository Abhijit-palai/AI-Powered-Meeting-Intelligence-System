"""Pydantic models for structured LLM outputs."""


"""
schemas.py
Pydantic models for the Meeting Intelligence System.

Three groups of models:
  1. LLM output models     -> what the LLM returns (validated by PydanticOutputParser)
  2. Python-filled models  -> employee info + resolved deadlines (never from the LLM)
  3. Final / report models -> everything combined for JSON output

NOTE: The Field(description=...) text is sent to the LLM inside the parser's
format instructions, so keep the descriptions clear.
"""

from datetime import date
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field, field_validator


# =====================================================================
# ENUMS
# =====================================================================

class AssignmentStatus(str, Enum):
    CONFIRMED = "confirmed"      # owner clearly agreed ("I'll do it")
    TENTATIVE = "tentative"      # owner maybe / "I can try"
    UNASSIGNED = "unassigned"    # task exists but no owner


class Priority(str, Enum):
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class Urgency(str, Enum):
    CRITICAL = "Critical"
    HIGH = "High"
    MEDIUM = "Medium"
    LOW = "Low"


class MatchStatus(str, Enum):
    MATCHED = "matched"          # exactly one employee found
    NOT_FOUND = "not_found"      # no employee found -> review
    AMBIGUOUS = "ambiguous"      # more than one employee found -> review
    NO_OWNER = "no_owner"        # task has no owner


class DeadlineStatus(str, Enum):
    RESOLVED = "resolved"        # converted to a real date
    UNSPECIFIED = "unspecified"  # nobody mentioned a deadline
    NEEDS_REVIEW = "needs_review"  # vague / could not be converted


# =====================================================================
# 1. LLM OUTPUT MODELS
# =====================================================================

# ---- Component 1: Meeting Analysis ----------------------------------

class MeetingSummary(BaseModel):
    meeting_name: str = Field(
        description="Short descriptive name of the meeting, e.g. 'Payment Incident Review'."
    )
    participants: List[str] = Field(
        description="Names of the people who spoke in the meeting, exactly as they appear in the transcript."
    )
    main_topics: List[str] = Field(
        description="3 to 6 main topics discussed in the meeting."
    )
    key_points: List[str] = Field(
        description="Important discussion points, each one a short sentence."
    )
    summary: str = Field(
        description="A simple 3 to 5 sentence summary so a reader understands the meeting without reading the transcript."
    )


# ---- Component 2: Action Item Extraction ----------------------------

class ExtractedActionItem(BaseModel):
    task: str = Field(
        description="Clear description of the task, e.g. 'Update retry and backoff configuration'."
    )
    owner_name: Optional[str] = Field(
        default=None,
        description="Name of the person responsible, exactly as written in the transcript. Use null if nobody is assigned.",
    )
    deadline_expression: Optional[str] = Field(
        default=None,
        description="The deadline EXACTLY as spoken, e.g. 'tomorrow EOD', 'next Friday'. Use null if no deadline was mentioned. Never invent one.",
    )
    timestamp: str = Field(
        description="Timestamp from the transcript where the task was assigned, e.g. '04:10'."
    )
    evidence: str = Field(
        description="The exact line(s) from the transcript that support this action item."
    )
    assignment_status: AssignmentStatus = Field(
        description="'confirmed' if the owner clearly agreed, 'tentative' if unsure or conditional, 'unassigned' if there is no owner."
    )

    @field_validator("assignment_status", mode="before")
    @classmethod
    def _normalize_status(cls, v):
        # LLMs sometimes return 'Confirmed' or ' CONFIRMED '
        return v.strip().lower() if isinstance(v, str) else v


class ActionItemList(BaseModel):
    """Wrapper so the parser can return a list of action items."""
    action_items: List[ExtractedActionItem] = Field(
        description="All real action items in the meeting. Do not include general suggestions or discussion."
    )


# ---- Component 5: Priority Classification ---------------------------

class Classification(BaseModel):
    priority: Priority = Field(
        description="How important the task is (business impact, security, dependencies): High, Medium or Low."
    )
    urgency: Urgency = Field(
        description="How soon it needs attention (deadline, operational impact): Critical, High, Medium or Low."
    )
    explanation: str = Field(
        description="One or two sentences explaining why this priority and urgency were chosen."
    )
    needs_review: bool = Field(
        default=False,
        description="True if there is not enough information to classify confidently.",
    )

    @field_validator("priority", "urgency", mode="before")
    @classmethod
    def _normalize_level(cls, v):
        # 'high' / 'HIGH' -> 'High'
        return v.strip().capitalize() if isinstance(v, str) else v


# ---- Component 6: Meeting Intelligence Extraction -------------------

class IntelligenceItem(BaseModel):
    description: str = Field(description="Short description of the item.")
    timestamp: Optional[str] = Field(
        default=None,
        description="Timestamp in the transcript where this came up, e.g. '07:32'. Null if unclear.",
    )
    evidence: Optional[str] = Field(
        default=None,
        description="Line from the transcript that supports this item.",
    )


class MeetingIntelligence(BaseModel):
    decisions: List[IntelligenceItem] = Field(
        description="Decisions the team actually made. Not suggestions or ideas."
    )
    risks: List[IntelligenceItem] = Field(
        description="Potential problems that could affect the project."
    )
    dependencies: List[IntelligenceItem] = Field(
        description="Tasks that depend on other tasks or things being completed first."
    )
    open_questions: List[IntelligenceItem] = Field(
        description="Questions or issues still unresolved at the end of the meeting."
    )


# =====================================================================
# 2. PYTHON-FILLED MODELS (never produced by the LLM)
# =====================================================================

class EmployeeInfo(BaseModel):
    """Result of the people.json dictionary lookup (Component 3)."""
    match_status: MatchStatus
    full_name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    needs_review: bool = False
    note: Optional[str] = None   # e.g. "Two employees share the first name 'Alex'"


class ResolvedDeadline(BaseModel):
    """Result of deadline resolution (Component 4)."""
    original_expression: Optional[str] = None   # exactly as spoken
    resolved_date: Optional[date] = None        # real calendar date
    status: DeadlineStatus
    is_eod: bool = False                        # True if "EOD" was mentioned
    note: Optional[str] = None


# =====================================================================
# 3. FINAL / REPORT MODELS
# =====================================================================

class FinalActionItem(BaseModel):
    """One fully processed action item: LLM data + Python lookups."""
    meeting_name: str
    task: str
    assignment_status: AssignmentStatus
    owner_name_in_transcript: Optional[str] = None
    employee: EmployeeInfo
    deadline: ResolvedDeadline
    classification: Classification
    timestamp: str
    evidence: str
    needs_review: bool = False          # True if ANY part needs human review
    review_reasons: List[str] = Field(default_factory=list)


class MeetingResult(BaseModel):
    """Everything extracted from one meeting."""
    source_file: str
    summary: MeetingSummary
    action_items: List[FinalActionItem]
    intelligence: MeetingIntelligence


class ConsolidatedReport(BaseModel):
    """Final output covering all meetings."""
    reference_date: date
    generated_at: str
    total_meetings: int
    total_action_items: int
    items_needing_review: int
    meetings: List[MeetingResult]
