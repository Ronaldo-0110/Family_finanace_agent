"""Package the app for Azure App Service (zip deploy).

    python scripts/make_deploy_zip.py            -> build/family_finance_app.zip

Includes code, generated data, PDFs and the Chroma index (built with text-embedding-3-small,
the same model as the Azure embedding deployment, so it works unchanged). Never includes
.env, the virtualenv, eval results or saved memory notes.
"""
from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "build" / "family_finance_app.zip"

INCLUDE = ["app.py", "requirements.txt", ".streamlit", "agent", "tools", "data_gen",
           "family_finance_data", "chroma_db"]
SKIP_DIRS = {"__pycache__", ".venv", "memory", "results", "build"}
SKIP_FILES = {".env"}


def main():
    missing = [p for p in INCLUDE if not (ROOT / p).exists()]
    if missing:
        raise SystemExit(f"Missing {missing}: run data_gen/generate_data.py and scripts/build_index.py first")
    OUT.parent.mkdir(exist_ok=True)
    n = 0
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for item in INCLUDE:
            p = ROOT / item
            files = [p] if p.is_file() else [f for f in p.rglob("*") if f.is_file()]
            for f in files:
                rel = f.relative_to(ROOT)
                if f.name in SKIP_FILES or SKIP_DIRS & set(rel.parts) or f.suffix == ".pyc":
                    continue
                z.write(f, rel.as_posix())
                n += 1
    print(f"{OUT}  ({n} files, {OUT.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
