"""
RAG tool: search_documents(query) over the policy / loan / school-fee PDFs.

Chunking: one chunk per numbered clause (e.g. "7.1 ..."), prefixed with its
document and section title so it reads well on its own, plus one "schedule"
chunk per document (the key-facts table on page 1). Every chunk carries a
citation such as  home_loan_agreement.pdf §7.1 (p.2).

Embeddings: OpenAI text-embedding-3-small. Store: Chroma (persistent, ./chroma_db).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import chromadb
from dotenv import load_dotenv
from pypdf import PdfReader

from tools.llm_client import embed_model, get_client

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "family_finance_data" / "documents"
DB_DIR = ROOT / "chroma_db"
COLLECTION = "family_documents"
EMBED_MODEL = "text-embedding-3-small"

SECTION_RE = re.compile(r"^Section (\d+) - (.+)$")
CLAUSE_RE = re.compile(r"^(\d+\.\d+) (.*)$")

load_dotenv(ROOT / ".env")


@dataclass
class Chunk:
    id: str
    text: str
    doc: str
    title: str
    section: str
    clause: str
    page: int

    @property
    def citation(self) -> str:
        where = f"§{self.clause}" if self.clause != "schedule" else "Schedule"
        return f"{self.doc} {where} (p.{self.page})"


# --------------------------------------------------------------------------
# Parsing & chunking
# --------------------------------------------------------------------------
def parse_pdf(path: Path) -> list[Chunk]:
    reader = PdfReader(str(path))
    lines: list[tuple[str, int]] = []
    org = None
    for pno, page in enumerate(reader.pages, 1):
        page_lines = [l.strip() for l in (page.extract_text() or "").splitlines() if l.strip()]
        if page_lines:
            org = org or page_lines[0]
            if page_lines[0] == org:          # running header
                page_lines = page_lines[1:]
        lines += [(l, pno) for l in page_lines if not l.startswith("SAMPLE DOCUMENT")]

    title = lines[0][0]
    subtitle = lines[1][0]
    chunks: list[Chunk] = []
    schedule: list[str] = []
    section_no, section_title = None, None
    cur: dict | None = None

    def flush():
        if cur:
            body = " ".join(cur["text"])
            text = (f"{org} - {title}\nSection {section_no}: {section_title}\n"
                    f"{cur['clause']} {body}")
            chunks.append(Chunk(f"{path.stem}::{cur['clause']}", text, path.name, title,
                                f"Section {section_no} - {section_title}", cur["clause"], cur["page"]))

    for line, pno in lines[2:]:
        if m := SECTION_RE.match(line):
            flush(); cur = None
            section_no, section_title = m.group(1), m.group(2)
        elif section_no and (m := CLAUSE_RE.match(line)) and m.group(1).split(".")[0] == section_no:
            flush()
            cur = {"clause": m.group(1), "text": [m.group(2)], "page": pno}
        elif cur:
            cur["text"].append(line)
        elif section_no is None:
            schedule.append(line)
    flush()

    sched_text = f"{org} - {title}\n{subtitle}\nKey facts / schedule:\n" + "\n".join(schedule)
    chunks.insert(0, Chunk(f"{path.stem}::schedule", sched_text, path.name, title,
                           "Schedule / key facts", "schedule", 1))
    return chunks


def load_chunks(doc_dir: Path = DOCS) -> list[Chunk]:
    out: list[Chunk] = []
    for pdf in sorted(doc_dir.glob("*.pdf")):
        out += parse_pdf(pdf)
    return out


# --------------------------------------------------------------------------
# Embeddings + store
# --------------------------------------------------------------------------
def embed(texts: list[str]) -> list[list[float]]:
    # Same model (text-embedding-3-small) on OpenAI or Azure, so the index works with either.
    resp = get_client().embeddings.create(model=embed_model(), input=texts)
    return [d.embedding for d in resp.data]


def _collection():
    client = chromadb.PersistentClient(path=str(DB_DIR))
    return client.get_or_create_collection(COLLECTION, embedding_function=None,
                                           metadata={"hnsw:space": "cosine"})


def build_index(rebuild: bool = True) -> int:
    chunks = load_chunks()
    client = chromadb.PersistentClient(path=str(DB_DIR))
    if rebuild and COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(COLLECTION)
    col = _collection()
    col.add(
        ids=[c.id for c in chunks],
        documents=[c.text for c in chunks],
        embeddings=embed([c.text for c in chunks]),
        metadatas=[dict(doc=c.doc, title=c.title, section=c.section, clause=c.clause,
                        page=c.page, citation=c.citation) for c in chunks],
    )
    return len(chunks)


def search_documents(query: str, k: int = 5, doc: str | None = None) -> list[dict]:
    """Tool entry point: return the top-k clauses with citations.

    doc: optional filename filter, e.g. "health_policy_family_floater.pdf".
    """
    col = _collection()
    if col.count() == 0:
        raise RuntimeError("Document index is empty - run: python scripts/build_index.py")
    res = col.query(query_embeddings=embed([query]), n_results=k,
                    where={"doc": doc} if doc else None)
    hits = []
    for text, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append({"citation": meta["citation"], "section": meta["section"],
                     "score": round(1 - dist, 3), "text": text})
    return hits
