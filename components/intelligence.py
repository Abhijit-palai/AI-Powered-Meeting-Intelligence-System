"""Component 6: decisions, risks, dependencies, open questions (LLM)."""

"""
components/intelligence.py
Component 6: extract decisions, risks, dependencies and open questions (LLM),
then verify timestamps and evidence against the transcript (Python).

These four categories are kept separate from action items.

Pattern:  ChatPromptTemplate -> model.invoke() -> PydanticOutputParser -> Python checks
"""

import sys
from typing import List

from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate

from components.action_extraction import _find_timestamp, _index_lines_by_timestamp, _norm
from llm import get_model, invoke_and_parse
from schemas import IntelligenceItem, MeetingIntelligence


# ---------------------------------------------------------------------
# Parser and prompt
# ---------------------------------------------------------------------

parser = PydanticOutputParser(pydantic_object=MeetingIntelligence)

prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You extract four kinds of information from a timestamped meeting transcript. "
            "Keep the four categories separate.\n\n"
            "1. decisions: choices the team actually MADE and agreed on "
            "(for example 'keep the circuit breaker enabled permanently'). "
            "Not ideas, suggestions or things still being debated.\n"
            "2. risks: potential problems that could affect the project, product or customers "
            "(for example 'payment workers have not been load-tested').\n"
            "3. dependencies: work that cannot be finished or started until something else is "
            "done (for example 'frontend changes depend on finalized signup copy'). "
            "Write each as 'X depends on Y'.\n"
            "4. open_questions: questions or issues that are STILL unresolved at the end of the "
            "meeting. If a question was answered later in the meeting, do not include it.\n\n"
            "Rules:\n"
            "- Use ONLY information from the transcript. Do not invent anything.\n"
            "- Do NOT list action items (tasks that someone must do). Those are extracted separately.\n"
            "- Include only items that matter. A category may be an empty list.\n"
            "- description: one short, clear sentence.\n"
            "- timestamp: the timestamp of the line where it came up, copied from the transcript "
            "(for example 07:32), without brackets. Use null if unclear.\n"
            "- evidence: the exact line copied word for word from the transcript. "
            "Do not paraphrase. Use null if unclear.",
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
# Python checks
# ---------------------------------------------------------------------

def _verify_item(item: IntelligenceItem, transcript_norm: str, lines: dict) -> IntelligenceItem:
    """
    Make sure timestamp and evidence are traceable to the real transcript.
      - evidence is a real quote but the timestamp is wrong/missing -> recover the timestamp
      - timestamp is real but the evidence is not a real quote      -> use the actual line
      - nothing can be verified                                      -> drop the unverifiable fields
    """
    timestamp, ts_found = (None, False)
    if item.timestamp:
        timestamp, ts_found = _find_timestamp(item.timestamp, lines)

    evidence = item.evidence
    evidence_norm = _norm(evidence)
    evidence_ok = bool(evidence_norm) and evidence_norm in transcript_norm

    if evidence_ok and not ts_found:
        for ts, line in lines.items():
            if evidence_norm in _norm(line):
                timestamp, ts_found = ts, True
                break

    if ts_found and not evidence_ok:
        evidence, evidence_ok = lines[timestamp], True

    return item.model_copy(
        update={
            "timestamp": timestamp if ts_found else None,
            "evidence": evidence if evidence_ok else None,
        }
    )


def _verify_list(items: List[IntelligenceItem], transcript_norm: str, lines: dict) -> List[IntelligenceItem]:
    verified, seen = [], set()
    for item in items:
        key = _norm(item.description)
        if not key or key in seen:       # skip empty and duplicate descriptions
            continue
        seen.add(key)
        verified.append(_verify_item(item, transcript_norm, lines))
    return verified


# ---------------------------------------------------------------------
# Main function
# ---------------------------------------------------------------------

def extract_intelligence(transcript: str, file_name: str = "meeting.txt", model=None) -> MeetingIntelligence:
    """Extract decisions, risks, dependencies and open questions from one meeting."""
    if not transcript or not transcript.strip():
        raise ValueError(f"Transcript '{file_name}' is empty.")

    model = model or get_model()

    result: MeetingIntelligence = invoke_and_parse(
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

    return MeetingIntelligence(
        decisions=_verify_list(result.decisions, transcript_norm, lines),
        risks=_verify_list(result.risks, transcript_norm, lines),
        dependencies=_verify_list(result.dependencies, transcript_norm, lines),
        open_questions=_verify_list(result.open_questions, transcript_norm, lines),
    )

