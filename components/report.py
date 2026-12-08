"""Component 7: build JSON and human-readable report."""

"""
components/report.py
Component 7: turn the ConsolidatedReport into
  1. structured JSON      (one consolidated file + one file per meeting)
  2. a human-readable Markdown report

PYTHON ONLY. No LLM is used here, so the report only contains what was
already extracted and verified by the earlier components.
"""

import json
from datetime import date
from pathlib import Path
from typing import List, Optional, Tuple

from schemas import (
    ConsolidatedReport,
    DeadlineStatus,
    EmployeeInfo,
    FinalActionItem,
    IntelligenceItem,
    MatchStatus,
    MeetingResult,
    ResolvedDeadline,
)

URGENCY_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
PRIORITY_ORDER = {"High": 0, "Medium": 1, "Low": 2}


# ---------------------------------------------------------------------
# Small formatting helpers
# ---------------------------------------------------------------------

def _clean(text: Optional[str]) -> str:
    """Collapse line breaks and extra spaces."""
    return " ".join((text or "").split())


def _cell(text: Optional[str]) -> str:
    """Make text safe for a Markdown table cell."""
    return _clean(text).replace("|", "\\|")


def _fmt_date(d: Optional[date]) -> str:
    return d.strftime("%d %b %Y (%a)") if d else "-"


def _owner_short(emp: EmployeeInfo) -> str:
    if emp.match_status == MatchStatus.MATCHED:
        return emp.full_name or "-"
    return "Unassigned" if emp.match_status == MatchStatus.NO_OWNER else "Not identified"


def _deadline_short(dl: ResolvedDeadline) -> str:
    if dl.status == DeadlineStatus.RESOLVED:
        eod = " EOD" if dl.is_eod else ""
        return f"{_fmt_date(dl.resolved_date)}{eod}"
    if dl.status == DeadlineStatus.NEEDS_REVIEW:
        return "Needs review"
    return "Not specified"


def _deadline_long(dl: ResolvedDeadline) -> str:
    if dl.status == DeadlineStatus.RESOLVED:
        eod = " (end of day)" if dl.is_eod else ""
        return f"\"{dl.original_expression}\" -> {_fmt_date(dl.resolved_date)}{eod}"
    if dl.status == DeadlineStatus.NEEDS_REVIEW:
        return f"\"{dl.original_expression}\" -> could not be resolved (needs review)"
    return "Not specified"


def _sort_key(item: FinalActionItem):
    return (
        URGENCY_ORDER[item.classification.urgency.value],
        PRIORITY_ORDER[item.classification.priority.value],
        item.deadline.resolved_date or date.max,
    )


def _intel_lines(items: List[IntelligenceItem]) -> List[str]:
    if not items:
        return ["_None identified._", ""]
    lines = []
    for it in items:
        ts = f"**[{it.timestamp}]** " if it.timestamp else ""
        line = f"- {ts}{_clean(it.description)}"
        if it.evidence:
            line += f"  \n  _Evidence: \"{_clean(it.evidence)}\"_"
        elif not it.timestamp:
            line += "  \n  _(no verified transcript reference)_"
        lines.append(line)
    lines.append("")
    return lines


# ---------------------------------------------------------------------
# Markdown report
# ---------------------------------------------------------------------

def _action_item_block(number: int, item: FinalActionItem) -> List[str]:
    emp, cls = item.employee, item.classification
    lines = [f"**{number}. {_clean(item.task)}**", ""]

    if emp.match_status == MatchStatus.MATCHED:
        lines.append(f"- **Owner:** {emp.full_name} - {emp.email or 'no email'} - {emp.role or 'no role'}")
    else:
        said = f" (transcript: \"{item.owner_name_in_transcript}\")" if item.owner_name_in_transcript else ""
        lines.append(f"- **Owner:** {_owner_short(emp)}{said}")

    lines += [
        f"- **Status:** {item.assignment_status.value.capitalize()}",
        f"- **Deadline:** {_deadline_long(item.deadline)}",
        f"- **Priority / Urgency:** {cls.priority.value} / {cls.urgency.value} - {_clean(cls.explanation)}",
        f"- **Evidence [{item.timestamp}]:** \"{_clean(item.evidence)}\"",
    ]
    if item.needs_review:
        lines.append("- **Needs review:**")
        lines += [f"  - {_clean(r)}" for r in item.review_reasons]
    lines.append("")
    return lines


def _meeting_section(number: int, meeting: MeetingResult) -> List[str]:
    s, intel = meeting.summary, meeting.intelligence
    lines = [
        f"## Meeting {number}: {_clean(s.meeting_name)}",
        f"_Source file: `{meeting.source_file}`_",
        "",
        f"**Participants:** {', '.join(s.participants) or '-'}",
        "",
        f"**Main topics:** {'; '.join(s.main_topics) or '-'}",
        "",
        "### Summary",
        _clean(s.summary),
        "",
        "**Key discussion points**",
    ]
    lines += [f"- {_clean(p)}" for p in s.key_points] or ["- -"]
    lines += ["", "### Decisions", ""] + _intel_lines(intel.decisions)

    lines += ["### Action items", ""]
    if meeting.action_items:
        for i, item in enumerate(meeting.action_items, 1):
            lines += _action_item_block(i, item)
    else:
        lines += ["_No action items identified._", ""]

    lines += ["### Risks", ""] + _intel_lines(intel.risks)
    lines += ["### Dependencies", ""] + _intel_lines(intel.dependencies)
    lines += ["### Open questions", ""] + _intel_lines(intel.open_questions)
    return lines


def build_markdown_report(report: ConsolidatedReport) -> str:
    """Build the full human-readable report as Markdown text."""
    all_items = [i for m in report.meetings for i in m.action_items]
    status_counts = {s: sum(1 for i in all_items if i.assignment_status.value == s)
                     for s in ("confirmed", "tentative", "unassigned")}
    totals = {
        "decisions": sum(len(m.intelligence.decisions) for m in report.meetings),
        "risks": sum(len(m.intelligence.risks) for m in report.meetings),
        "dependencies": sum(len(m.intelligence.dependencies) for m in report.meetings),
        "open": sum(len(m.intelligence.open_questions) for m in report.meetings),
    }

    lines = [
        "# Meeting Intelligence Report",
        "",
        f"- **Reference date:** {_fmt_date(report.reference_date)}",
        f"- **Generated at:** {report.generated_at}",
        f"- **Meetings processed:** {report.total_meetings}",
        f"- **Action items:** {report.total_action_items} "
        f"({status_counts['confirmed']} confirmed, {status_counts['tentative']} tentative, "
        f"{status_counts['unassigned']} unassigned)",
        f"- **Items needing review:** {report.items_needing_review}",
        f"- **Decisions / Risks / Dependencies / Open questions:** "
        f"{totals['decisions']} / {totals['risks']} / {totals['dependencies']} / {totals['open']}",
        "",
        "## What needs to be done next",
        "",
        "All action items across all meetings, most urgent first.",
        "",
    ]

    if all_items:
        lines += [
            "| # | Task | Owner | Deadline | Priority | Urgency | Status | Meeting |",
            "|---|------|-------|----------|----------|---------|--------|---------|",
        ]
        for n, item in enumerate(sorted(all_items, key=_sort_key), 1):
            flag = " (review)" if item.needs_review else ""
            lines.append(
                f"| {n} | {_cell(item.task)}{flag} | {_cell(_owner_short(item.employee))} | "
                f"{_cell(_deadline_short(item.deadline))} | {item.classification.priority.value} | "
                f"{item.classification.urgency.value} | {item.assignment_status.value.capitalize()} | "
                f"{_cell(item.meeting_name)} |"
            )
        lines.append("")
    else:
        lines += ["_No action items were identified._", ""]

    for number, meeting in enumerate(report.meetings, 1):
        lines += ["---", ""] + _meeting_section(number, meeting)

    # Consolidated review list
    flagged = [i for i in all_items if i.needs_review]
    lines += ["---", "", "## Items needing human review", ""]
    if flagged:
        for item in flagged:
            lines.append(f"- **{_clean(item.task)}** ({_clean(item.meeting_name)}, [{item.timestamp}])")
            lines += [f"  - {_clean(r)}" for r in item.review_reasons]
        lines.append("")
    else:
        lines += ["_Nothing needs review._", ""]

    return "\n".join(lines)


# ---------------------------------------------------------------------
# JSON + saving
# ---------------------------------------------------------------------

def build_json(report: ConsolidatedReport) -> str:
    """Consolidated JSON as text (dates and enums are converted automatically)."""
    return json.dumps(report.model_dump(mode="json"), indent=2, ensure_ascii=False)


def save_outputs(report: ConsolidatedReport, out_dir: str = "outputs") -> Tuple[Path, Path]:
    """
    Save everything into out_dir:
        consolidated_output.json      all meetings together
        meeting_report.md             the human-readable report
        meetings/<name>.json          one JSON file per meeting
    Returns (json_path, report_path).
    """
    out = Path(out_dir)
    (out / "meetings").mkdir(parents=True, exist_ok=True)

    json_path = out / "consolidated_output.json"
    report_path = out / "meeting_report.md"
    json_path.write_text(build_json(report), encoding="utf-8")
    report_path.write_text(build_markdown_report(report), encoding="utf-8")

    for meeting in report.meetings:
        per_meeting = out / "meetings" / f"{Path(meeting.source_file).stem}.json"
        per_meeting.write_text(
            json.dumps(meeting.model_dump(mode="json"), indent=2, ensure_ascii=False), encoding="utf-8"
        )

    return json_path, report_path