"""Section-wise chunking and embedding search over policies/*.md."""
import math
import os
import re
from functools import lru_cache
from pathlib import Path

POLICY_DIR = Path(__file__).parent / "policies"
HEADING = re.compile(r"^\s*(\d\.\s+[A-Z].*|##\s+.*|Annexure\b.*)$")
MAX_CHARS, OVERLAP, TOP_K = 1500, 200, 6
_broken = False


def chunk_document(name: str, text: str) -> list:
    """One chunk per section; long sections are split with overlap. Each keeps its document title."""
    lines = text.splitlines()
    title = " | ".join(l.strip() for l in lines[:4] if l.strip())[:200]
    sections, current = [], []
    for line in lines:
        if HEADING.match(line) and current:
            sections.append("\n".join(current).strip())
            current = []
        current.append(line)
    sections.append("\n".join(current).strip())
    chunks = []
    for section in filter(None, sections):
        for start in range(0, len(section), MAX_CHARS - OVERLAP):
            chunks.append({"source": name, "text": f"[{name}: {title}]\n{section[start:start + MAX_CHARS]}"})
            if start + MAX_CHARS >= len(section):
                break
    return chunks


def load_chunks() -> list:
    return [c for p in sorted(POLICY_DIR.glob("*.md"))
            for c in chunk_document(p.stem, p.read_text(encoding="utf-8"))]


@lru_cache(maxsize=1)
def _local_model():
    from fastembed import TextEmbedding
    return TextEmbedding("BAAI/bge-small-en-v1.5")


def embed(texts: list) -> list:
    """Use the provided embedding model if EMBED_MODEL is set, otherwise a local open-source one."""
    if os.getenv("EMBED_MODEL"):
        from openai import OpenAI
        client = OpenAI(api_key=os.environ["LLM_API_KEY"], base_url=os.getenv("LLM_BASE_URL") or None,
                        timeout=30, max_retries=3)
        reply = client.embeddings.create(model=os.environ["EMBED_MODEL"], input=texts)
        return [item.embedding for item in reply.data]
    return [vector.tolist() for vector in _local_model().embed(texts)]


@lru_cache(maxsize=1)
def _index():
    chunks = load_chunks()
    return chunks, embed([c["text"] for c in chunks])


def cosine(a, b) -> float:
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else 0.0


def search(query: str, k: int = TOP_K) -> list:
    global _broken
    if _broken:  # do not retry a failed model download on every question
        raise RuntimeError("Embeddings unavailable")
    try:
        chunks, vectors = _index()
    except Exception:
        _broken = True
        raise
    q = embed([query])[0]
    ranked = sorted(zip(chunks, vectors), key=lambda pair: cosine(q, pair[1]), reverse=True)
    return [{**chunk, "score": round(cosine(q, vector), 3)} for chunk, vector in ranked[:k]]
