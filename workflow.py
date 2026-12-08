"""
workflow.py
Runs the full pipeline for every meeting, using plain Python functions
(no LangGraph, no agents, no LCEL).

For each meeting:

    read transcript
      -> 1. analyze_meeting          (LLM)     summary, participants, topics
      -> 2. extract_action_items     (LLM)     tasks, owners, deadlines, evidence + Python checks
      -> 3. map_employee             (Python)  name -> full name, email, role
      -> 4. resolve                  (Python)  deadline text -> calendar date
      -> 5. classify_action_item     (LLM)     priority + urgency
      -> 6. extract_intelligence     (LLM)     decisions, risks, dependencies, open questions
      -> MeetingResult

All MeetingResults are combined into one ConsolidatedReport.

Run from the repo root (saves outputs/consolidated_output.json and outputs/meeting_report.md):
    python workflow.py
    python workflow.py --date 2026-12-10 --data-dir assessment
"""

import argparse
import time
from datetime import date, datetime
from pathlib import Path
from typing import Callable, Dict, List, Optional

from components.action_extraction import CheckedActionItem, extract_action_items
from components.deadline_resolution import resolve
from components.employee_mapping import build_index, load_people, map_employee, parse_people
from components.intelligence import extract_intelligence
from components.meeting_analysis import analyze_meeting
from components.priority import classify_action_item
from components.report import save_outputs
from llm import get_model
from schemas import (
    Classification,
    ConsolidatedReport,
    DeadlineStatus,
    FinalActionItem,
    MeetingResult,
    Priority,
    Urgency,
)


# ---------------------------------------------------------------------
# Step helpers
# ---------------------------------------------------------------------

def read_transcript(path: str) -> str:
    """Read one transcript file from disk."""
    return Path(path).read_text(encoding="utf-8")


def _build_final_item(
    meeting_name: str,
    checked: CheckedActionItem,
    employee_index: dict,
    reference_date: date,
    summary,
    transcript: str,
    model,
    pause_seconds: float,
) -> FinalActionItem:
    """Steps 3, 4 and 5 for ONE action item."""
    item = checked.item
    reasons: List[str] = list(checked.review_reasons)

    # Step 3: employee lookup (Python)
    employee = map_employee(item.owner_name, employee_index)
    if employee.needs_review and employee.note:
        reasons.append(employee.note)

    # Step 4: deadline resolution (Python)
    deadline = resolve(item.deadline_expression, reference_date)
    if deadline.status == DeadlineStatus.NEEDS_REVIEW and deadline.note:
        reasons.append(f"Deadline: {deadline.note}")

    # Step 5: priority classification (LLM)
    try:
        classification = classify_action_item(item, deadline, reference_date, summary, transcript, model)
        if pause_seconds:
            time.sleep(pause_seconds)
    except Exception as error:  # keep the run alive; clearly mark the placeholder
        classification = Classification(
            priority=Priority.MEDIUM,
            urgency=Urgency.MEDIUM,
            explanation=f"Automatic classification failed ({error}). These are placeholder values.",
            needs_review=True,
        )
    if classification.needs_review:
        reasons.append(f"Classification needs review: {classification.explanation}")

    return FinalActionItem(
        meeting_name=meeting_name,
        task=item.task,
        assignment_status=item.assignment_status,
        owner_name_in_transcript=item.owner_name,
        employee=employee,
        deadline=deadline,
        classification=classification,
        timestamp=item.timestamp,
        evidence=item.evidence,
        needs_review=bool(reasons),
        review_reasons=reasons,
    )


# ---------------------------------------------------------------------
# One meeting
# ---------------------------------------------------------------------

def process_meeting(
    transcript: str,
    file_name: str,
    employee_index: dict,
    reference_date: date,
    model=None,
    pause_seconds: float = 0.0,
    progress: Optional[Callable[[str], None]] = None,
) -> MeetingResult:
    """Run the complete workflow on one transcript."""
    log = progress or (lambda message: None)
    model = model or get_model()

    log(f"[{file_name}] 1/4 Analyzing meeting...")
    summary = analyze_meeting(transcript, file_name, model)
    time.sleep(pause_seconds)

    log(f"[{file_name}] 2/4 Extracting action items...")
    checked_items = extract_action_items(transcript, file_name, model)
    time.sleep(pause_seconds)

    log(f"[{file_name}] 3/4 Mapping employees, resolving deadlines, classifying "
        f"{len(checked_items)} action item(s)...")
    action_items = [
        _build_final_item(
            summary.meeting_name, checked, employee_index, reference_date,
            summary, transcript, model, pause_seconds,
        )
        for checked in checked_items
    ]

    log(f"[{file_name}] 4/4 Extracting decisions, risks, dependencies, open questions...")
    intelligence = extract_intelligence(transcript, file_name, model)

    return MeetingResult(
        source_file=file_name,
        summary=summary,
        action_items=action_items,
        intelligence=intelligence,
    )


# ---------------------------------------------------------------------
# All meetings
# ---------------------------------------------------------------------

def process_meetings(
    transcripts: Dict[str, str],
    people: List[dict],
    reference_date: date,
    model=None,
    pause_seconds: float = 0.0,
    progress: Optional[Callable[[str], None]] = None,
) -> ConsolidatedReport:
    """
    transcripts : {file_name: transcript_text}   (works with Streamlit uploads too)
    people      : cleaned employee list from parse_people() / load_people()
    """
    if not transcripts:
        raise ValueError("No transcripts were provided.")

    model = model or get_model()
    employee_index = build_index(people)  # build the dictionaries once

    meetings: List[MeetingResult] = []
    for file_name, text in transcripts.items():
        try:
            meetings.append(
                process_meeting(text, file_name, employee_index, reference_date, model, pause_seconds, progress)
            )
        except Exception as error:
            raise RuntimeError(f"Processing '{file_name}' failed: {error}") from error

    all_items = [item for meeting in meetings for item in meeting.action_items]
    return ConsolidatedReport(
        reference_date=reference_date,
        generated_at=datetime.now().isoformat(timespec="seconds"),
        total_meetings=len(meetings),
        total_action_items=len(all_items),
        items_needing_review=sum(1 for item in all_items if item.needs_review),
        meetings=meetings,
    )


def process_files(
    transcript_paths: List[str],
    people_path: str,
    reference_date: date,
    model=None,
    pause_seconds: float = 0.0,
    progress: Optional[Callable[[str], None]] = None,
) -> ConsolidatedReport:
    """Convenience wrapper for command-line use: reads the files, then runs the workflow."""
    transcripts = {Path(p).name: read_transcript(p) for p in transcript_paths}
    people = load_people(people_path)
    return process_meetings(transcripts, people, reference_date, model, pause_seconds, progress)


# ---------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------

if __name__ == "__main__":
    cli = argparse.ArgumentParser(description="Run the meeting intelligence workflow.")
    cli.add_argument("--data-dir", default="assessment", help="folder with the .txt transcripts and people.json")
    cli.add_argument("--date", default=None, help="reference date YYYY-MM-DD (default: today)")
    cli.add_argument("--out-dir", default="outputs", help="folder for the JSON files and the report")
    cli.add_argument("--pause", type=float, default=0.0, help="seconds to wait between LLM calls (rate limits)")
    args = cli.parse_args()

    ref = date.fromisoformat(args.date) if args.date else date.today()
    data_dir = Path(args.data_dir)
    files = sorted(str(p) for p in data_dir.glob("*.txt"))
    if not files:
        raise SystemExit(f"No .txt transcripts found in '{data_dir}'.")

    print(f"Reference date: {ref}")
    report = process_files(files, str(data_dir / "people.json"), ref, pause_seconds=args.pause, progress=print)

    json_path, report_path = save_outputs(report, args.out_dir)

    print(f"\nDone: {report.total_meetings} meetings, {report.total_action_items} action items, "
          f"{report.items_needing_review} need review.")
    print(f"Saved JSON   : {json_path}")
    print(f"Saved report : {report_path}")