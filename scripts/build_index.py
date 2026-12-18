"""Parse the PDFs, embed every clause with OpenAI, and (re)build the Chroma index.

    python scripts/build_index.py            # build
    python scripts/build_index.py --dry-run  # just show the chunks (no API calls)
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tools.rag_tool import build_index, load_chunks  # noqa: E402

if __name__ == "__main__":
    if "--dry-run" in sys.argv:
        for c in load_chunks():
            print(f"[{c.citation}] {c.section}\n    {c.text.splitlines()[-1][:110]}")
    else:
        n = build_index()
        print(f"Indexed {n} chunks into chroma_db/")
