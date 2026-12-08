# AI-Powered-Meeting-Intelligence-System
Turn meeting transcripts into structured action items, decisions and risks with LangChain, LLMs and Streamlit.

Built with **Python, LangChain, Pydantic and Streamlit**.

---
# Demo
---

## The Problem

After every meeting, someone has to read the whole discussion and write down what was decided, who must do what, by when, and what could go wrong. This is slow, and tasks get missed.

This project does that work automatically. You give it meeting transcripts and an employee directory, and it produces a clear, structured report.

## Features

- **Meeting summary:** name, participants, main topics, key points and a short summary.
- **Action items:** task, owner, deadline, timestamp, supporting evidence and status (confirmed, tentative or unassigned).
- **Employee details:** full name, email and role, looked up from `people.json`.
- **Deadline resolution:** "tomorrow", "next Friday" and "end of this week" become real dates.
- **Priority and urgency:** each task is classified, with a short reason.
- **Decisions, risks, dependencies and open questions:** kept separate from action items.
- **Traceability:** every item points back to a timestamp and a line in the transcript.
- **Review flags:** unclear or missing information is flagged, never guessed.
- **Outputs:** consolidated JSON and a human-readable report.

## Workflow

```mermaid
flowchart TD
    A[Upload transcripts + people.json + reference date] --> B[Read transcript]

    subgraph EACH["Repeated for every meeting"]
        B --> C["1. Meeting Analysis<br/>summary, participants, topics"]
        C --> D["2. Action Item Extraction<br/>task, owner, deadline, evidence, status"]
        D --> E["3. Employee Mapping<br/>name to email and role"]
        E --> F["4. Deadline Resolution<br/>text to calendar date"]
        F --> G["5. Priority Classification<br/>priority + urgency"]
        G --> H["6. Meeting Intelligence<br/>decisions, risks, dependencies, questions"]
    end

    H --> I["7. Report Generation"]
    I --> J[Consolidated JSON]
    I --> K[Human-readable report]
    J --> L[Streamlit app: view and download]
    K --> L

    classDef llm fill:#e8f0fe,stroke:#4a6fd1,color:#000;
    classDef py fill:#e6f4ea,stroke:#3b8d4f,color:#000;
    class C,D,G,H llm;
    class B,E,F,I py;
```

**Blue = LLM step, Green = Python step.**

## How It Works: LLM for Thinking, Python for Exact Work

| Component | File | Uses |
|---|---|---|
| 1. Meeting Analysis | `components/meeting_analysis.py` | LLM |
| 2. Action Item Extraction | `components/action_extraction.py` | LLM + Python checks |
| 3. Employee Mapping | `components/employee_mapping.py` | Python only |
| 4. Deadline Resolution | `components/deadline_resolution.py` | Python only |
| 5. Priority Classification | `components/priority.py` | LLM + Python check |
| 6. Meeting Intelligence | `components/intelligence.py` | LLM + Python checks |
| 7. Report Generation | `components/report.py` | Python only |

LLMs are good at understanding conversations, but they can invent emails or get dates wrong. So:

- The **LLM** reads conversations, finds tasks and classifies importance.
- **Python** does file handling, employee lookup and date calculations.
- **Pydantic** validates every LLM answer. If it is invalid, the call is retried once.
- After extraction, Python **checks the LLM's answer against the transcript**. Timestamps must exist, and evidence must be a real line from the transcript.

The components are connected with plain Python functions in `workflow.py`. There is no LangGraph, RAG, vector database or agent.

## Tech Stack

- Python
- LangChain: `init_chat_model`, `ChatPromptTemplate`, `PydanticOutputParser`, `model.invoke()`
- Pydantic for structured output schemas
- Groq or Gemini as the LLM provider
- Streamlit for the interface

## Project Structure

```
.
├── assessment/              # Input files: 3 transcripts + people.json
├── components/              # The 7 workflow components
│   ├── meeting_analysis.py
│   ├── action_extraction.py
│   ├── employee_mapping.py
│   ├── deadline_resolution.py
│   ├── priority.py
│   ├── intelligence.py
│   └── report.py
├── outputs/                 # Generated JSON files and report
├── app.py                   # Streamlit interface
├── workflow.py              # Runs all components in order
├── schemas.py               # Pydantic models
├── llm.py                   # Model setup (init_chat_model)
├── requirements.txt
└── README.md
```

## Setup

**1. Clone the repository**
```bash
git clone <your-repo-url>
cd <your-repo-folder>
```

**2. Create a virtual environment and install packages**
```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# Mac / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

**3. Add your API key**

Create a file named `.env` in the project root:
```
LLM_PROVIDER=groq
GROQ_API_KEY=your_key_here
```
To use Gemini instead:
```
LLM_PROVIDER=gemini
GOOGLE_API_KEY=your_key_here
```
Never commit your `.env` file.

**4. Test the connection**
```bash
python llm.py
```
If the model replies, the setup works.

## Usage

### Option 1: Streamlit app

```bash
streamlit run app.py
```

1. Upload one or more transcript `.txt` files.
2. Upload `people.json`.
3. Select the reference date (today's date).
4. Click **Process Meetings**.
5. Explore the three tabs: **Meeting Summary**, **Action Items**, **Decisions & Risks**.
6. Download the JSON and the report.

### Option 2: Command line

```bash
python workflow.py
python workflow.py --date 2026-12-10
python workflow.py --pause 2     # wait 2 seconds between LLM calls (rate limits)
```

This reads the files in `assessment/` and saves everything in `outputs/`.

## Output

| File | Content |
|---|---|
| `outputs/consolidated_output.json` | All meetings, action items, decisions, risks and more |
| `outputs/meeting_report.md` | Human-readable report |
| `outputs/meetings/*.json` | One JSON file per meeting |

**Example action item** (shortened, example values):
```json
{
  "task": "Update retry and backoff configuration",
  "assignment_status": "confirmed",
  "employee": {
    "match_status": "matched",
    "full_name": "Sophia Patel",
    "email": "sophia.patel@company.com",
    "role": "Backend Engineer"
  },
  "deadline": {
    "original_expression": "tomorrow EOD",
    "resolved_date": "2026-12-11",
    "status": "resolved",
    "is_eod": true
  },
  "classification": {
    "priority": "High",
    "urgency": "Critical",
    "explanation": "Payment failures are ongoing and the fix is due tomorrow."
  },
  "timestamp": "04:10",
  "evidence": "Sophia: I'll update the retry and backoff configuration by tomorrow EOD.",
  "needs_review": false
}
```

## How Unclear Information Is Handled

| Situation | What the system does |
|---|---|
| Owner clearly agrees | Status is **confirmed** |
| Owner is unsure or only asked | Status stays **tentative** |
| Nobody is responsible | Status is **unassigned** and the item is flagged |
| Name not in `people.json` | Flagged for review, not guessed |
| Two employees share a first name | Flagged as **ambiguous**, not guessed |
| No deadline mentioned | Marked **unspecified**, no date invented |
| Vague deadline ("soon", "ASAP") | Marked **needs review** |
| Evidence is not a real transcript line | Replaced with the real line at that timestamp, and flagged |
| Not enough information to classify | Flagged for review |

## Deadline Rules

The reference date is chosen by the user. Rules used:

| Expression | Meaning |
|---|---|
| tomorrow | reference date + 1 day |
| Monday | the next Monday after the reference date |
| this Friday | the next Friday on or after the reference date |
| next Friday | Friday of next work week |
| end of this week | Friday of the current work week |
| EOD | does not change the date, only marks "end of day" |

The work week is Monday to Friday. On a weekend, the "current" work week is the one starting the next Monday.


## Limitations and Future Improvements

- Results depend on the quality of the LLM. Review the items marked "needs review".
- Transcripts should contain timestamps like `04:10` so evidence can be verified.
- Meetings are processed one after another, so large batches can be slow on free API tiers.
- Possible next steps: support more timestamp formats, export to CSV or PDF, send action items to a task tracker.

## License

See the [LICENSE](LICENSE) file.