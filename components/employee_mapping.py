"""Component 3: match names to people.json (Python only)."""

"""
components/employee_mapping.py
Component 3: match the owner name from the transcript to people.json.

PYTHON ONLY. No LLM is used here, so emails and roles can never be invented.

Matching rules:
  - No owner given                      -> NO_OWNER   (task is unassigned)
  - Exactly one employee matches        -> MATCHED
  - Two or more employees match         -> AMBIGUOUS  (flag for review)
  - Nobody matches                      -> NOT_FOUND  (flag for review)
"""

import json
import re
from typing import Dict, List, Optional

from schemas import EmployeeInfo, MatchStatus


# ---------------------------------------------------------------------
# Loading people.json
# ---------------------------------------------------------------------

def _normalize_name(name: str) -> str:
    """'  Sophia  Patel. ' -> 'sophia patel' (lowercase, no punctuation, single spaces)."""
    name = re.sub(r"[^\w\s]", "", name.lower())
    return " ".join(name.split())


def _pick(record: dict, keys: List[str]) -> Optional[str]:
    """Return the first non-empty value found under any of the given keys."""
    for key in keys:
        if record.get(key):
            return str(record[key]).strip()
    return None


def parse_people(data) -> List[Dict[str, str]]:
    """
    Convert parsed people.json into a clean list of
    {"full_name": ..., "email": ..., "role": ...}.

    Handles a plain list, or a dict that wraps the list
    (e.g. {"people": [...]} or {"employees": [...]}).
    Handles common key names: name/full_name, email/email_address, role/title/job_title.
    """
    if isinstance(data, dict):
        for key in ("people", "employees", "directory", "staff", "team"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            # maybe {"Sophia Patel": {"email": ..., "role": ...}}
            data = [{"name": k, **v} for k, v in data.items() if isinstance(v, dict)]

    if not isinstance(data, list):
        raise ValueError("people.json must contain a list of employees.")

    people = []
    for record in data:
        if not isinstance(record, dict):
            continue
        full_name = _pick(record, ["name", "full_name", "fullName", "employee_name"])
        if not full_name:
            continue
        people.append(
            {
                "full_name": full_name,
                "email": _pick(record, ["email", "email_address", "mail"]),
                "role": _pick(record, ["role", "title", "job_title", "position"]),
            }
        )
    return people


def load_people(path: str) -> List[Dict[str, str]]:
    """Read people.json from disk and return the cleaned employee list."""
    with open(path, "r", encoding="utf-8") as f:
        return parse_people(json.load(f))


# ---------------------------------------------------------------------
# Building the lookup dictionaries
# ---------------------------------------------------------------------

def build_index(people: List[Dict[str, str]]) -> Dict[str, Dict[str, List[dict]]]:
    """
    Build two dictionaries for fast lookups:
      by_full_name  : 'sophia patel' -> [employee]
      by_first_name : 'sophia'       -> [employee, ...]   (a list, so duplicates are detectable)
    """
    by_full_name: Dict[str, List[dict]] = {}
    by_first_name: Dict[str, List[dict]] = {}

    for person in people:
        full = _normalize_name(person["full_name"])
        if not full:
            continue
        first = full.split()[0]
        by_full_name.setdefault(full, []).append(person)
        by_first_name.setdefault(first, []).append(person)

    return {"by_full_name": by_full_name, "by_first_name": by_first_name}


# ---------------------------------------------------------------------
# Main lookup
# ---------------------------------------------------------------------

def _to_info(person: dict) -> EmployeeInfo:
    return EmployeeInfo(
        match_status=MatchStatus.MATCHED,
        full_name=person["full_name"],
        email=person["email"],
        role=person["role"],
        needs_review=False,
    )


def map_employee(owner_name: Optional[str], index: Dict[str, Dict[str, List[dict]]]) -> EmployeeInfo:
    """Look up one owner name and return an EmployeeInfo."""

    # 1. No owner -> unassigned task
    if not owner_name or not owner_name.strip() or _normalize_name(owner_name) in {
        "unassigned", "none", "tbd", "unknown", "nobody", "na"
    }:
        return EmployeeInfo(
            match_status=MatchStatus.NO_OWNER,
            needs_review=True,
            note="No owner identified for this task.",
        )

    name = _normalize_name(owner_name)

    # 2. Full name match (e.g. transcript says 'Sophia Patel')
    matches = index["by_full_name"].get(name, [])

    # 3. Otherwise first-name match (e.g. transcript says 'Sophia')
    if not matches:
        matches = index["by_first_name"].get(name.split()[0], []) if len(name.split()) == 1 else []

    # 4. Decide
    if len(matches) == 1:
        return _to_info(matches[0])

    if len(matches) > 1:
        names = ", ".join(m["full_name"] for m in matches)
        return EmployeeInfo(
            match_status=MatchStatus.AMBIGUOUS,
            needs_review=True,
            note=f"'{owner_name}' matches multiple employees: {names}. Please review.",
        )

    return EmployeeInfo(
        match_status=MatchStatus.NOT_FOUND,
        needs_review=True,
        note=f"'{owner_name}' was not found in people.json. Please review.",
    )


# ---------------------------------------------------------------------
# Quick self-test:  python components/employee_mapping.py
# (run from the project root as: python -m components.employee_mapping)
# ---------------------------------------------------------------------

if __name__ == "__main__":
    sample = [
        {"name": "Sophia Patel", "email": "sophia.patel@company.com", "role": "Backend Engineer"},
        {"name": "Raj Mehta", "email": "raj.mehta@company.com", "role": "Product Manager"},
        {"name": "Alex Kim", "email": "alex.kim@company.com", "role": "QA Engineer"},
        {"name": "Alex Johnson", "email": "alex.j@company.com", "role": "DevOps Engineer"},
    ]
    idx = build_index(parse_people(sample))

    for test in ["Sophia", "sophia patel", "Raj", "Alex", "Maria", None, "Unassigned"]:
        result = map_employee(test, idx)
        print(f"{str(test):12} -> {result.match_status.value:10} {result.full_name} | {result.email} | {result.role}")
        if result.note:
            print(f"{'':12}    note: {result.note}")

    
