"""
Memory tool: household rules + decisions the family asks the agent to remember.

get_family_rules()  -> family_rules.md + notes saved in earlier chats
save_memory(note)   -> appends a dated note to memory/notes.jsonl
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = ROOT / "family_finance_data" / "family_rules.md"
NOTES = ROOT / "memory" / "notes.jsonl"


def get_family_rules() -> dict:
    notes = []
    if NOTES.exists():
        notes = [json.loads(l) for l in NOTES.read_text(encoding="utf-8").splitlines() if l.strip()]
    return {"source": "family_rules.md", "rules": RULES.read_text(encoding="utf-8"),
            "saved_notes": notes}


def save_memory(note: str) -> dict:
    NOTES.parent.mkdir(exist_ok=True)
    entry = {"saved_at": datetime.now().isoformat(timespec="seconds"), "note": note.strip()}
    with NOTES.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return {"saved": True, **entry}
