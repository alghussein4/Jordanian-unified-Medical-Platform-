"""Text embedding using S-PubMedBERT — a biomedical retrieval model.

Model: pritamdeka/S-PubMedBert-MS-MARCO
- 768-dimensional embeddings
- Runs locally on CPU; ~420 MB download cached after first run
- Zero cost, no API key required
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import List

logger = logging.getLogger(__name__)

MODEL_NAME = "pritamdeka/S-PubMedBert-MS-MARCO"
CHUNK_SIZE = 200       # words per chunk
CHUNK_OVERLAP = 40     # word overlap between consecutive chunks


@lru_cache(maxsize=1)
def _get_model():
    """Load the embedding model once and cache it in memory."""
    from sentence_transformers import SentenceTransformer
    logger.info("Loading S-PubMedBERT embedding model…")
    model = SentenceTransformer(MODEL_NAME)
    logger.info("S-PubMedBERT loaded.")
    return model


def embed_text(text: str) -> List[float]:
    """Embed a single string. Returns a list of 768 floats."""
    model = _get_model()
    vector = model.encode(text, normalize_embeddings=True)
    return vector.tolist()


def embed_batch(texts: List[str]) -> List[List[float]]:
    """Embed multiple strings at once (more efficient)."""
    model = _get_model()
    vectors = model.encode(texts, normalize_embeddings=True, batch_size=16)
    return [v.tolist() for v in vectors]


def chunk_text(text: str, chunk_size: int = CHUNK_SIZE, overlap: int = CHUNK_OVERLAP) -> List[str]:
    """Split text into overlapping word-based chunks for embedding."""
    words = text.split()
    if not words:
        return []
    chunks = []
    start = 0
    while start < len(words):
        end = min(start + chunk_size, len(words))
        chunks.append(" ".join(words[start:end]))
        if end == len(words):
            break
        start += chunk_size - overlap
    return chunks
