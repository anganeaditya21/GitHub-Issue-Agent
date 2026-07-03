"""RAG (Retrieval-Augmented Generation) tools for code retrieval.

Instead of asking an LLM to guess relevant files by name, we retrieve code by
*meaning*: split files into chunks, turn each into a vector (embedding), and
return the chunks whose vectors are closest to the issue's vector.

The vector store here is a plain in-memory list searched with cosine similarity
so the mechanics are visible. A production system would persist vectors in a
real store (Chroma, FAISS, pgvector) and update them incrementally.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from fastembed import TextEmbedding

from src.tools.filesystem import list_source_files, read_file

# Small, fast, free, local embedding model (fastembed's default family).
MODEL_NAME = "BAAI/bge-small-en-v1.5"

# How many lines per chunk, and how many chunks to return for an issue.
CHUNK_LINES = 40
TOP_K = 5

# The model is expensive to construct, so build it once and reuse it.
_model: TextEmbedding | None = None


def _get_model() -> TextEmbedding:
    """Return the embedding model, loading it once on first use."""
    global _model
    if _model is None:
        _model = TextEmbedding(model_name=MODEL_NAME)
    return _model


def chunk_files(repo_path: Path) -> list[tuple[str, str]]:
    """Split each repo file into ~CHUNK_LINES-line pieces: (file_path, text)."""
    chunks: list[tuple[str, str]] = []
    for rel_path in list_source_files(repo_path):
        content = read_file(repo_path, rel_path)
        if not content:
            continue
        lines = content.splitlines()
        for start in range(0, len(lines), CHUNK_LINES):
            block = "\n".join(lines[start : start + CHUNK_LINES])
            if block.strip():
                chunks.append((rel_path, block))
    return chunks


def embed_texts(texts: list[str]) -> np.ndarray:
    """Embed texts into a matrix of L2-normalized vectors (one row per text).

    Normalizing means cosine similarity is just a dot product later.
    """
    vectors = np.array(list(_get_model().embed(texts)), dtype=np.float32)
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    return vectors / np.clip(norms, 1e-12, None)


def retrieve(issue: str, repo_path: Path, top_k: int = TOP_K) -> str:
    """Return the code chunks most semantically relevant to the issue."""
    chunks = chunk_files(repo_path)
    if not chunks:
        return "No source files found in the repository."

    chunk_vectors = embed_texts([text for _, text in chunks])  # (n, d)
    query_vector = embed_texts([issue])[0]                     # (d,)

    # Cosine similarity (vectors are normalized) -> highest scores are closest.
    scores = chunk_vectors @ query_vector
    top_indices = scores.argsort()[::-1][:top_k]

    sections = [f"### {chunks[i][0]}\n{chunks[i][1]}" for i in top_indices]
    return "\n\n".join(sections)
