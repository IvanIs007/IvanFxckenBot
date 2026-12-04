"""Local-only Ollama embeddings and hybrid retrieval for indexed documents."""
from __future__ import annotations

import os
import httpx

MODEL = os.getenv("EMBEDDING_MODEL", "qwen3-embedding:0.6b").strip()
DIMENSIONS = 1024
BATCH_SIZE = 8


async def embed_texts(texts: list[str], ollama_url: str, timeout: int = 100) -> list[list[float]]:
    if not texts:
        return []
    payload = {
        "model": MODEL,
        "input": texts,
        "dimensions": DIMENSIONS,
        "truncate": True,
        "keep_alive": "1m",
    }
    async with httpx.AsyncClient(timeout=httpx.Timeout(timeout, connect=10.0)) as client:
        response = await client.post(f"{ollama_url}/api/embed", json=payload)
    if response.status_code == 404:
        raise RuntimeError(f"Модель {MODEL} не установлена. Команда: ollama pull {MODEL}")
    response.raise_for_status()
    vectors = response.json().get("embeddings") or []
    if len(vectors) != len(texts) or any(len(vec) != DIMENSIONS for vec in vectors):
        raise RuntimeError("Ollama вернула некорректные векторы эмбеддингов")
    return vectors


def hybrid_rank(query: str, lexical_rows: list, semantic_rows: list, limit: int = 3):
    """Reciprocal rank fusion; combine exact words with semantic similarity."""
    from document_memory import choose_chunks

    lexical = choose_chunks(query, lexical_rows, limit=12)
    combined = {}
    for ranking, weight in ((lexical, 1.0), (semantic_rows, 1.3)):
        for i, row in enumerate(ranking):
            key = (row["document_id"], row["chunk_no"])
            if key not in combined:
                combined[key] = {"row": row, "value": 0.0}
            combined[key]["value"] += weight / (15 + i)
    ranked = sorted(combined.values(), key=lambda item: -item["value"])
    return [item["row"] for item in ranked[:limit]]
