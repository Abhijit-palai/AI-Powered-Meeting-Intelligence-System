"""Component 2: extract action items (LLM)."""

"""
components/action_extraction.py
Component 2: find action items in one meeting (LLM) and verify them (Python).

For each action item the LLM extracts:
    task, owner name, deadline expression (as spoken), timestamp,
    supporting evidence, assignment status (confirmed / tentative / unassigned)

Python then double-checks the LLM's answer against the transcript:
    - timestamp must exist in the transcript
    - evidence must be a real line from the transcript (otherwise it is replaced
      with the actual line at that timestamp)
    - an item with no owner is always 'unassigned'
    - deadlines / owners that cannot be found in the transcript are flagged for review

Pattern:  ChatPromptTemplate -> model.invoke() -> PydanticOutputParser -> Python checks
"""

import re
import sys
from typing import Dict, List, Optional

from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel, Field

from llm import get_model, invoke_and_parse
from schemas import ActionItemList, AssignmentStatus, ExtractedActionItem


class CheckedActionItem(BaseModel):
    """An extracted action item plus any reasons it needs human review."""
    item: ExtractedActionItem
    review_reasons: List[str] = Field(default_factory=list)


# ---------------------------------------------------------------------
# Parser and prompt
# ---------------------------------------------------------------------

parser = PydanticOutputParser(pydantic_object=ActionItemList)

prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You extract ACTION ITEMS from timestamped meeting transcripts.\n\n"
            "An action item is a specific task that someone has agreed to do, has been asked "
            "or assigned to do, or that the group clearly agrees must be done.\n\n"
            "Do NOT include: ideas, opinions, general suggestions ('we should think about X'), "
            "questions, work that is already finished, or topics that were only discussed.\n\n"
            "For every action item provide:\n"
            "- task: a short, clear description starting with a verb. Do not put the person's "
            "name inside the task.\n"
            "- owner_name: the person's name exactly as written in the transcript. Use null if "
            "no one is responsible. Never guess an owner. If a task is split between people, "
            "create one action item per person.\n"
            "- deadline_expression: the deadline EXACTLY as spoken (for example 'tomorrow EOD' "
            "or 'next Friday'). Do NOT convert it to a date. Use null if no deadline was "
            "mentioned. Never invent a deadline. If the deadline is said in a nearby line about "
            "the same task, include it.\n"
            "- timestamp: the timestamp of the line where the task was assigned or agreed, "
            "copied from the transcript (for example 04:10), without brackets.\n"
            "- evidence: the exact line or lines (maximum 2) copied word for word from the "
            "transcript. Do not paraphrase.\n"
            "- assignment_status:\n"
            "    confirmed  = the owner clearly commits ('I will', 'I'll take it', 'Yes, I can "
            "do that'), or is assigned and agrees.\n"
            "    tentative  = the owner is only asked or assigned without agreeing, or is "
            "unsure or conditional ('maybe I can', 'I can try', 'if X is ready then I will').\n"
            "    unassigned = the task clearly must be done but no one is named as responsible.\n\n"
            "Example (made-up, for format only):\n"
            "[03:20] Dana: I'll rotate the API keys by Monday.\n"
            "-> task: Rotate the API keys | owner_name: Dana | deadline_expression: Monday | "
            "timestamp: 03:20 | status: confirmed\n\n"
            "If there are no action items, return an empty list.",
        ),
        (
            "human",
            "File name: {file_name}\n\n"
            "Transcript:\n{transcript}\n\n"
            "{format_instructions}",
        ),
    ]
)


# ---------------------------------------------------------------------
# Python helpers (deterministic checks)
# ---------------------------------------------------------------------

_TS_RE = re.compile(r"(\d{1,2}:\d{2}(?::\d{2})?)")
_EMPTY_VALUES = {"", "none", "null", "n/a", "na", "unassigned", "unknown", "tbd"}


def _norm(text: Optional[str]) -> str:
    """Lowercase, remove punctuation, collapse spaces (for loose comparisons)."""
    text = re.sub(r"[^a-z0-9\s]", " ", (text or "").lower())
    return " ".join(text.split())


def _index_lines_by_timestamp(transcript: str) -> Dict[str, str]:
    """Map each timestamp in the transcript to its line(s) of text."""
    index: Dict[str, List[str]] = {}
    for line in transcript.splitlines():
        match = _TS_RE.search(line)
        if match:
            index.setdefault(match.group(1), []).append(line.strip())
    return {ts: " ".join(lines) for ts, lines in index.items()}


def _find_timestamp(raw: str, lines: Dict[str, str]):
    """Clean '[04:10]' / '4:10' / '04:10:00' and check it exists. Returns (timestamp, found)."""
    match = _TS_RE.search(raw or "")
    ts = match.group(1) if match else (raw or "").strip()
    candidates = [ts, ts.zfill(5), ts[:5] if len(ts) > 5 else ts]
    for candidate in candidates:
        if candidate in lines:
            return candidate, True
    return ts, False


def _clean_optional(value: Optional[str]) -> Optional[str]:
    """Turn '', 'None', 'null', 'N/A' into a real None."""
    if value is None or _norm(value) in _EMPTY_VALUES:
        return None
    return value.strip()


def _check_item(item: ExtractedActionItem, transcript_norm: str, lines: Dict[str, str]) -> CheckedActionItem:
    reasons: List[str] = []

    owner = _clean_optional(item.owner_name)
    deadline = _clean_optional(item.deadline_expression)
    status = item.assignment_status
    evidence = item.evidence

    # Timestamp must exist in the transcript
    timestamp, ts_found = _find_timestamp(item.timestamp, lines)
    if not ts_found:
        reasons.append(f"Timestamp '{timestamp}' was not found in the transcript.")

    # Evidence must be a real quote from the transcript
    evidence_norm = _norm(evidence)
    if not evidence_norm or evidence_norm not in transcript_norm:
        if ts_found:
            evidence = lines[timestamp]
            reasons.append("Evidence did not match the transcript word for word; "
                           "replaced with the actual transcript line at this timestamp.")
        else:
            reasons.append("Evidence could not be verified against the transcript.")

    # Owner / status must agree
    if owner is None and status != AssignmentStatus.UNASSIGNED:
        status = AssignmentStatus.UNASSIGNED
        reasons.append("No owner was given, so the status was set to 'unassigned'.")
    elif owner is not None and status == AssignmentStatus.UNASSIGNED:
        status = AssignmentStatus.TENTATIVE
        reasons.append("An owner was given but the status was 'unassigned'; set to 'tentative'.")

    # Owner and deadline should actually appear in the transcript
    if owner and _norm(owner) not in transcript_norm:
        reasons.append(f"Owner '{owner}' does not appear in the transcript.")
    if deadline and _norm(deadline) not in transcript_norm:
        reasons.append(f"Deadline '{deadline}' does not appear word for word in the transcript.")

    checked = item.model_copy(
        update={
            "owner_name": owner,
            "deadline_expression": deadline,
            "timestamp": timestamp,
            "evidence": evidence,
            "assignment_status": status,
        }
    )
    return CheckedActionItem(item=checked, review_reasons=reasons)


# ---------------------------------------------------------------------
# Main function
# ---------------------------------------------------------------------

def extract_action_items(transcript: str, file_name: str = "meeting.txt", model=None) -> List[CheckedActionItem]:
    """Extract and verify the action items of one meeting."""
    if not transcript or not transcript.strip():
        raise ValueError(f"Transcript '{file_name}' is empty.")

    model = model or get_model()

    result: ActionItemList = invoke_and_parse(
        model,
        prompt,
        parser,
        variables={
            "file_name": file_name,
            "transcript": transcript,
            "format_instructions": parser.get_format_instructions(),
        },
    )

    transcript_norm = _norm(transcript)
    lines = _index_lines_by_timestamp(transcript)

    checked_items: List[CheckedActionItem] = []
    seen = set()
    for item in result.action_items:
        checked = _check_item(item, transcript_norm, lines)

        # remove exact duplicates (same task, owner and timestamp)
        key = (_norm(checked.item.task), _norm(checked.item.owner_name), checked.item.timestamp)
        if key in seen:
            continue
        seen.add(key)
        checked_items.append(checked)

    return checked_items

