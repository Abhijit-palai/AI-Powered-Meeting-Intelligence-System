"""Component 5: priority and urgency classification (LLM)."""

"""
components/priority.py
Component 5: classify one action item by priority and urgency (uses the LLM).

  Priority = how IMPORTANT the task is   (High / Medium / Low)
  Urgency  = how SOON it needs attention (Critical / High / Medium / Low)

The LLM decides the classification using the meeting context.
Python does the exact work: it calculates how many days are left until the
resolved deadline and checks the LLM's answer for obvious contradictions.

Pattern:  ChatPromptTemplate -> model.invoke() -> PydanticOutputParser -> Python check
"""

from datetime import date

from langchain_core.output_parsers import PydanticOutputParser
from langchain_core.prompts import ChatPromptTemplate

from llm import get_model, invoke_and_parse
from schemas import (
    Classification,
    DeadlineStatus,
    ExtractedActionItem,
    MeetingSummary,
    ResolvedDeadline,
    Urgency,
)


# ---------------------------------------------------------------------
# Parser and prompt
# ---------------------------------------------------------------------

parser = PydanticOutputParser(pydantic_object=Classification)

prompt = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            "You classify meeting action items by PRIORITY and URGENCY.\n\n"
            "PRIORITY = how important the task is.\n"
            "  High   : affects revenue, customers, security or compliance, or blocks other work.\n"
            "  Medium : useful and meaningful, but the project can continue without it for now.\n"
            "  Low    : minor, nice-to-have or cosmetic.\n\n"
            "URGENCY = how soon the task needs attention.\n"
            "  Critical : an ongoing outage or security problem, or the deadline is today or already passed.\n"
            "  High     : the deadline is within about 2 days, or other work is waiting on it.\n"
            "  Medium   : the deadline is within about a week.\n"
            "  Low      : no near deadline and nothing is waiting on it.\n\n"
            "Priority and urgency are DIFFERENT. A task can be important without being urgent "
            "(for example a security review due next month: High priority, Low urgency), or "
            "urgent without being important.\n\n"
            "Consider: business impact, operational impact, the deadline, security implications, "
            "dependencies, and the context of the meeting discussion.\n\n"
            "Rules:\n"
            "- Use ONLY the information provided. Do not invent facts.\n"
            "- Use the 'Deadline information' exactly as given. Do not recalculate dates.\n"
            "- explanation: 1 or 2 short sentences that name the actual reasons.\n"
            "- If there is not enough information to classify confidently, still give your best "
            "estimate but set needs_review to true and say what is missing.",
        ),
        (
            "human",
            "Meeting: {meeting_name}\n"
            "Meeting summary: {meeting_summary}\n\n"
            "Action item\n"
            "- Task: {task}\n"
            "- Owner: {owner}\n"
            "- Assignment status: {status}\n"
            "- Evidence: {evidence}\n"
            "- Deadline information: {deadline_info}\n\n"
            "Full transcript (for context):\n{transcript}\n\n"
            "{format_instructions}",
        ),
    ]
)


# ---------------------------------------------------------------------
# Python helpers (exact work)
# ---------------------------------------------------------------------

def _days_left(deadline: ResolvedDeadline, reference_date: date):
    if deadline.status == DeadlineStatus.RESOLVED and deadline.resolved_date:
        return (deadline.resolved_date - reference_date).days
    return None


def _describe_deadline(deadline: ResolvedDeadline, reference_date: date) -> str:
    """Turn the ResolvedDeadline into one plain sentence for the prompt."""
    days = _days_left(deadline, reference_date)

    if days is not None:
        if days < 0:
            when = f"{abs(days)} day(s) OVERDUE"
        elif days == 0:
            when = "due TODAY"
        else:
            when = f"{days} day(s) from the reference date"
        return (
            f"Original wording '{deadline.original_expression}' resolved to "
            f"{deadline.resolved_date.isoformat()} ({when}). Reference date is {reference_date.isoformat()}."
        )

    if deadline.status == DeadlineStatus.NEEDS_REVIEW:
        return f"Deadline '{deadline.original_expression}' is vague and could not be converted to a date."

    return "No deadline was mentioned."


# ---------------------------------------------------------------------
# Main function
# ---------------------------------------------------------------------

def classify_action_item(
    item: ExtractedActionItem,
    deadline: ResolvedDeadline,
    reference_date: date,
    meeting_summary: MeetingSummary,
    transcript: str,
    model=None,
) -> Classification:
    """Return a validated Classification (priority, urgency, explanation, needs_review)."""
    model = model or get_model()

    result: Classification = invoke_and_parse(
        model,
        prompt,
        parser,
        variables={
            "meeting_name": meeting_summary.meeting_name,
            "meeting_summary": meeting_summary.summary,
            "task": item.task,
            "owner": item.owner_name or "nobody (unassigned)",
            "status": item.assignment_status.value,
            "evidence": item.evidence,
            "deadline_info": _describe_deadline(deadline, reference_date),
            "transcript": transcript,
            "format_instructions": parser.get_format_instructions(),
        },
    )

    # Python sanity check: a deadline today/tomorrow/overdue should not be Low or Medium urgency.
    days = _days_left(deadline, reference_date)
    if days is not None and days <= 1 and result.urgency in (Urgency.LOW, Urgency.MEDIUM):
        result = result.model_copy(
            update={
                "needs_review": True,
                "explanation": result.explanation
                + f" [Check: the deadline is {days} day(s) away but urgency was set to {result.urgency.value}.]",
            }
        )

    return result

