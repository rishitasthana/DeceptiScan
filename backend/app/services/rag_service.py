"""RAG service: clause embedding search using Pinecone/ChromaDB + context retrieval."""

from __future__ import annotations

import asyncio
import os
import threading
from typing import List, Optional

import structlog

from app import pinecone_client
from app.config import get_settings

logger = structlog.get_logger(__name__)

_BASE_MODEL = "nlpaueb/legal-bert-base-uncased"
_embedder = None
_embedder_failed = False
_embedder_lock = threading.Lock()


def _get_embedder():
    """Lazy-load the Legal-BERT tokenizer/model for encoding queries.

    Prefers the locally trained model: it needs no download and is stored as
    safetensors. The published base model only exists in an old pickle format
    that current PyTorch refuses to load.
    """
    global _embedder, _embedder_failed
    with _embedder_lock:
        if _embedder is not None or _embedder_failed:
            return _embedder
        local = get_settings().nlp_model_path
        model_name = local if os.path.exists(local) else _BASE_MODEL
        try:
            from transformers import AutoModel, AutoTokenizer

            tokenizer = AutoTokenizer.from_pretrained(model_name)
            model = AutoModel.from_pretrained(model_name)
            model.eval()
            _embedder = (tokenizer, model)
            logger.info("RAG embedder loaded", model=model_name)
        except Exception as exc:
            _embedder_failed = True
            logger.warning("Could not load embedder; RAG unavailable", error=str(exc))
        return _embedder


def _encode_text(text: str) -> Optional[List[float]]:
    """Encode text to a 768-dim CLS vector using Legal-BERT.

    Args:
        text: Input query or clause.

    Returns:
        List of 768 floats, or None if no embedding model is available.
    """
    pair = _get_embedder()
    if pair is None:
        return None

    import torch

    tokenizer, model = pair
    inputs = tokenizer(text, return_tensors="pt", max_length=512, truncation=True, padding=True)
    with torch.no_grad():
        outputs = model(**inputs)
    cls_vector = outputs.last_hidden_state[:, 0, :].squeeze().tolist()
    return cls_vector


async def index_clauses(texts: List[str], metadata: List[dict] | None = None) -> None:
    """Encode and upsert clauses into the vector store.

    Args:
        texts: List of clause texts to index.
        metadata: Optional list of metadata dicts (e.g. scan_id, domain).
    """
    embeddings = await asyncio.to_thread(lambda: [_encode_text(t) for t in texts])
    if any(e is None for e in embeddings):
        return
    await asyncio.to_thread(pinecone_client.upsert_clauses, embeddings, texts, metadata)
    logger.info("Indexed clauses", count=len(texts))


async def query_similar_clauses(query: str, top_k: int = 5) -> List[dict]:
    """Find clauses semantically similar to the query.

    Args:
        query: Natural-language question or clause snippet.
        top_k: Number of similar clauses to return.

    Returns:
        List of dicts with 'text', 'score', 'metadata'.
    """
    embedding = await asyncio.to_thread(_encode_text, query)
    if embedding is None:
        return []
    results = await asyncio.to_thread(pinecone_client.query_clauses, embedding, top_k)
    logger.info("RAG query executed", results=len(results))
    return results
