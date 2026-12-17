"""RAG knowledge base: Azure AI Search when SEARCH_ENDPOINT is set, otherwise a
local BM25 index over data/knowledge_base/*.md. Every passage carries a citation."""
from __future__ import annotations

import math
import re
import time
from collections import Counter
from functools import lru_cache

from common.config import env, repo_root
from common.telemetry import inc, span

_TOKEN = re.compile(r"[a-z0-9]+")
_STOP = {"the", "a", "an", "and", "or", "of", "to", "is", "are", "for", "in", "on", "at", "what", "do", "i", "my",
         "can", "you", "with", "be", "it", "how", "when", "which"}


def _tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in _STOP]


@lru_cache(maxsize=1)
def load_chunks() -> list[dict]:
    """Chunk every knowledge-base document by '## ' section; keep id, title, source."""
    chunks = []
    for path in sorted((repo_root() / "data" / "knowledge_base").glob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta = dict(re.findall(r"^(\w+): (.+)$", text.split("---")[1], re.M))
        for section in re.split(r"^## ", text.split("---", 2)[2], flags=re.M)[1:]:
            heading, _, body = section.partition("\n")
            code = heading.split(" ")[0] if re.match(r"^[A-Z]+-[A-Z]*-?\d+", heading) else None
            chunks.append({"doc_id": meta["id"], "title": meta["title"], "section": heading.strip(),
                           "citation": f"{meta['id']}#{code or heading.strip()}", "source": meta["source"],
                           "text": body.strip()})
    return chunks


def _local_search(query: str, k: int) -> list[dict]:
    chunks = load_chunks()
    docs = [_tokens(c["section"] + " " + c["section"] + " " + c["text"]) for c in chunks]
    avg = sum(map(len, docs)) / max(1, len(docs))
    df = Counter(t for d in docs for t in set(d))
    scored = []
    for chunk, toks in zip(chunks, docs):
        tf = Counter(toks)
        score = 0.0
        for q in set(_tokens(query)):
            if q in tf:
                idf = math.log(1 + (len(docs) - df[q] + 0.5) / (df[q] + 0.5))
                score += idf * tf[q] * 2.2 / (tf[q] + 1.2 * (0.25 + 0.75 * len(toks) / avg))
        if score > 0:
            scored.append((score, chunk))
    return [c | {"score": round(s, 3)} for s, c in sorted(scored, key=lambda x: -x[0])[:k]]


def _azure_search(query: str, k: int) -> list[dict]:  # pragma: no cover - requires Azure
    from azure.identity import DefaultAzureCredential
    from azure.search.documents import SearchClient

    client = SearchClient(env("SEARCH_ENDPOINT"), env("SEARCH_INDEX", "hospital-kb"),
                          DefaultAzureCredential(managed_identity_client_id=env("AZURE_CLIENT_ID")))
    return [{"doc_id": r["doc_id"], "title": r["title"], "section": r["section"], "citation": r["citation"],
             "source": r["source"], "text": r["text"], "score": r["@search.score"]}
            for r in client.search(search_text=query, top=k, query_type="simple")]


def retrieve(query: str, k: int = 3, agent: str = "unknown") -> list[dict]:
    index = env("SEARCH_INDEX", "hospital-kb") if env("SEARCH_ENDPOINT") else "local-bm25"
    started = time.perf_counter()
    with span("rag.retrieve", index=index, k=k, agent=agent) as s:
        hits = _azure_search(query, k) if env("SEARCH_ENDPOINT") else _local_search(query, k)
        s.set_attribute("hits", len(hits))
        s.set_attribute("latency_ms", round((time.perf_counter() - started) * 1000, 1))
    inc("sh.rag.retrievals", index=index, result="hit" if hits else "empty")
    return hits
