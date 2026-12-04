"""
setup_project.py
Run once:  python setup_project.py

Creates the Meeting Intelligence project structure in the current folder.
Existing files and folders are never overwritten, so it is safe to run again.
"""

from pathlib import Path

PROJECT_NAME = "project"  # change this if you want a different root folder name

# Folders to create
FOLDERS = [
    "components",
    "outputs",
]

# Files to create -> starter content
FILES = {
    "app.py": '"""Streamlit UI: input, results tabs, downloads."""\n',
    "workflow.py": '"""Runs all components in order for every meeting."""\n',
    "schemas.py": '"""Pydantic models for structured LLM outputs."""\n',
    "components/__init__.py": "",
    "components/meeting_analysis.py": '"""Component 1: meeting summary (LLM)."""\n',
    "components/action_extraction.py": '"""Component 2: extract action items (LLM)."""\n',
    "components/employee_mapping.py": '"""Component 3: match names to people.json (Python only)."""\n',
    "components/deadline_resolution.py": '"""Component 4: resolve relative deadlines (Python only)."""\n',
    "components/priority.py": '"""Component 5: priority and urgency classification (LLM)."""\n',
    "components/intelligence.py": '"""Component 6: decisions, risks, dependencies, open questions (LLM)."""\n',
    "components/report.py": '"""Component 7: build JSON and human-readable report."""\n',
    "outputs/.gitkeep": "",
    "README.md": "# AI-Powered Meeting Intelligence System\n\n"
                 "## Setup\n\nTODO\n\n"
                 "## Workflow Diagram\n\nTODO\n",
}


def main() -> None:
    root = Path(PROJECT_NAME)
    root.mkdir(exist_ok=True)

    for folder in FOLDERS:
        path = root / folder
        if path.exists():
            print(f"[exists]  {path}/")
        else:
            path.mkdir(parents=True)
            print(f"[created] {path}/")

    for file_name, content in FILES.items():
        path = root / file_name
        if path.exists():
            print(f"[exists]  {path}")
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            print(f"[created] {path}")

    print(f"\nDone. Project structure is ready in: {root.resolve()}")


if __name__ == "__main__":
    main()
