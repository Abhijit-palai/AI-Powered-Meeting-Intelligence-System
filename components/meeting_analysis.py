"""Component 1: meeting summary (LLM)."""

"""
components/meeting_analysis.py
Component 1: understand one meeting and generate its summary (uses the LLM).

Output (MeetingSummary): meeting name, participants, main topics,
key discussion points and a short summary.

Pattern:  ChatPromptTemplate -> model.invoke() -> PydanticOutputParser
"""

import sys

from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate

from llm import get_model, invoke_and_parse
from schemas import MeetingSummary


# ---------------------------------------------------------------------
# Parser and prompt (created once, reused for every meeting)
# ---------------------------------------------------------------------

parser = PydanticOutputParser(pydantic_object=MeetingSummary)

prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You are an expert meeting analyst. You read timestamped meeting transcripts "
            "and produce an accurate, neutral summary.\n\n"
            "Rules:\n"
            "- Use ONLY information that is in the transcript. Do not invent facts.\n"
            "- meeting_name: a short descriptive title based on what the meeting is about. "
            "The file name is only a hint.\n"
            "- participants: every person who speaks in the transcript, written exactly as "
            "their name appears (do not add last names, roles or emails). No duplicates.\n"
            "- main_topics: 3 to 6 short topic labels.\n"
            "- key_points: the most important discussion points, one short sentence each.\n"
            "- summary: 3 to 5 simple sentences that let someone understand the meeting "
            "without reading the transcript.\n"
            "- Do NOT list action items here. They are extracted in a separate step.",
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
# Main function
# ---------------------------------------------------------------------

def analyze_meeting(transcript: str, file_name: str = "meeting.txt", model=None) -> MeetingSummary:
    """Analyze one transcript and return a validated MeetingSummary."""
    if not transcript or not transcript.strip():
        raise ValueError(f"Transcript '{file_name}' is empty.")

    model = model or get_model()

    return invoke_and_parse(
        model,
        prompt,
        parser,
        variables={
            "file_name": file_name,
            "transcript": transcript,
            "format_instructions": parser.get_format_instructions(),
        },
    )

