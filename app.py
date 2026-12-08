"""Streamlit UI: input, results tabs, downloads."""

"""
app.py
Simple Streamlit interface for the AI-Powered Meeting Intelligence System.

Three sections:
  1. Input     - upload transcripts + people.json, pick the reference date, click Process Meetings
  2. Results   - three tabs: Meeting Summary | Action Items | Decisions & Risks
  3. Download  - consolidated JSON and the human-readable report

Run from the repo root:
    streamlit run app.py
"""

import json
from datetime import date

import pandas as pd
import streamlit as st

from components.employee_mapping import parse_people
from components.report import build_json, build_markdown_report, save_outputs
from schemas import ConsolidatedReport, DeadlineStatus, MatchStatus
from workflow import process_meetings

st.set_page_config(page_title="Meeting Intelligence", page_icon="📝", layout="wide")
st.title("📝 AI-Powered Meeting Intelligence System")
st.caption("Convert meeting transcripts into summaries, action items, decisions and risks.")


# =====================================================================
# Helpers
# =====================================================================

def _clean(text) -> str:
    return " ".join((text or "").split())


def _resolved_text(deadline) -> str:
    if deadline.status == DeadlineStatus.RESOLVED and deadline.resolved_date:
        eod = " (EOD)" if deadline.is_eod else ""
        return deadline.resolved_date.strftime("%d %b %Y (%a)") + eod
    if deadline.status == DeadlineStatus.NEEDS_REVIEW:
        return "Needs review"
    return "Unspecified"


def _action_items_table(report: ConsolidatedReport) -> pd.DataFrame:
    rows = []
    for meeting in report.meetings:
        for item in meeting.action_items:
            emp = item.employee
            rows.append(
                {
                    "Meeting": item.meeting_name,
                    "Task": item.task,
                    "Responsible": emp.full_name
                    or ("Unassigned" if emp.match_status == MatchStatus.NO_OWNER else "Not identified"),
                    "Email": emp.email or "-",
                    "Role": emp.role or "-",
                    "Original deadline": item.deadline.original_expression or "-",
                    "Resolved deadline": _resolved_text(item.deadline),
                    "Priority": item.classification.priority.value,
                    "Urgency": item.classification.urgency.value,
                    "Status": item.assignment_status.value.capitalize(),
                    "Timestamp": item.timestamp,
                    "Evidence": _clean(item.evidence),
                    "Needs review": "Yes" if item.needs_review else "",
                }
            )
    return pd.DataFrame(rows)


def _show_intelligence(title: str, entries) -> None:
    """entries: list of (meeting_name, IntelligenceItem)"""
    st.subheader(title)
    if not entries:
        st.write("None identified.")
        return
    lines = []
    for meeting_name, it in entries:
        ts = f"**[{it.timestamp}]** " if it.timestamp else ""
        line = f"- {ts}{_clean(it.description)} - *{meeting_name}*"
        if it.evidence:
            line += f"  \n  Evidence: \"{_clean(it.evidence)}\""
        else:
            line += "  \n  (no verified transcript reference)"
        lines.append(line)
    st.markdown("\n".join(lines))


# =====================================================================
# Section 1: Input
# =====================================================================

st.header("1. Input")

transcript_files = st.file_uploader(
    "Meeting transcripts (.txt) - you can select several", type=["txt"], accept_multiple_files=True
)
people_file = st.file_uploader("Employee directory (people.json)", type=["json"])
reference_date = st.date_input("Reference date (today's date)", value=date.today())

if st.button("Process Meetings", type="primary"):
    if not transcript_files:
        st.error("Please upload at least one meeting transcript.")
    elif people_file is None:
        st.error("Please upload people.json.")
    else:
        try:
            transcripts = {f.name: f.getvalue().decode("utf-8-sig") for f in transcript_files}
            people = parse_people(json.loads(people_file.getvalue().decode("utf-8-sig")))

            with st.status("Processing meetings...", expanded=True) as status:
                report = process_meetings(
                    transcripts, people, reference_date, progress=lambda message: st.write(message)
                )
                save_outputs(report, "outputs")
                status.update(label="Processing complete", state="complete")

            st.session_state["report"] = report
        except json.JSONDecodeError:
            st.error("people.json is not valid JSON.")
        except Exception as error:
            st.error(f"Something went wrong: {error}")


# =====================================================================
# Section 2: Results
# =====================================================================

report = st.session_state.get("report")

if report is not None:
    st.header("2. Results")

    c1, c2, c3 = st.columns(3)
    c1.metric("Meetings", report.total_meetings)
    c2.metric("Action items", report.total_action_items)
    c3.metric("Need review", report.items_needing_review)

    tab_summary, tab_actions, tab_intel = st.tabs(["Meeting Summary", "Action Items", "Decisions & Risks"])

    # ---- Tab 1: Meeting Summary ----
    with tab_summary:
        for meeting in report.meetings:
            s = meeting.summary
            with st.expander(f"{s.meeting_name}  ({meeting.source_file})", expanded=True):
                st.markdown(f"**Participants:** {', '.join(s.participants) or '-'}")
                st.markdown(f"**Main topics:** {'; '.join(s.main_topics) or '-'}")
                st.markdown("**Summary**")
                st.write(s.summary)
                st.markdown("**Key discussion points**")
                st.markdown("\n".join(f"- {_clean(p)}" for p in s.key_points) or "-")

    # ---- Tab 2: Action Items ----
    with tab_actions:
        table = _action_items_table(report)
        if table.empty:
            st.info("No action items were identified.")
        else:
            st.dataframe(table, hide_index=True)

            st.subheader("Classification reasons and review notes")
            for meeting in report.meetings:
                for item in meeting.action_items:
                    flag = "  (needs review)" if item.needs_review else ""
                    with st.expander(f"{item.task} - {meeting.summary.meeting_name} [{item.timestamp}]{flag}"):
                        st.markdown(
                            f"**Priority / Urgency:** {item.classification.priority.value} / "
                            f"{item.classification.urgency.value}"
                        )
                        st.write(item.classification.explanation)
                        st.markdown(f"**Evidence [{item.timestamp}]:** \"{_clean(item.evidence)}\"")
                        if item.review_reasons:
                            st.warning("\n".join(f"- {_clean(r)}" for r in item.review_reasons))

    # ---- Tab 3: Decisions & Risks ----
    with tab_intel:
        def collect(attribute):
            return [
                (m.summary.meeting_name, it)
                for m in report.meetings
                for it in getattr(m.intelligence, attribute)
            ]

        _show_intelligence("Important decisions", collect("decisions"))
        _show_intelligence("Identified risks", collect("risks"))
        _show_intelligence("Dependencies", collect("dependencies"))
        _show_intelligence("Open questions", collect("open_questions"))

    # =================================================================
    # Section 3: Download results
    # =================================================================

    st.header("3. Download Results")
    d1, d2 = st.columns(2)
    d1.download_button(
        "Download consolidated JSON",
        data=build_json(report),
        file_name="consolidated_output.json",
        mime="application/json",
    )
    d2.download_button(
        "Download meeting report",
        data=build_markdown_report(report),
        file_name="meeting_report.md",
        mime="text/markdown",
    )
    st.caption("A copy of both files is also saved in the outputs/ folder.")
    
    
    