"""
FAISS-backed store for scheme document chunks. Persists index and metadata to disk.
"""

import json
import logging
import os
from pathlib import Path
from typing import List, Optional, Tuple, Any

import faiss
import numpy as np

from schemes.embedding import EMBEDDING_DIM, embed_text, embed_texts

logger = logging.getLogger(__name__)


class SchemeStore:
    """
    In-memory FAISS index + id->text metadata. Supports save/load and search.
    Vectors are normalized; use IndexFlatIP (inner product = cosine similarity).
    """

    def __init__(
        self,
        embedding_model_id: str,
        embedding_region: str,
        index_path: Optional[str] = None,
        meta_path: Optional[str] = None,
        **embed_kwargs,
    ):
        self.embedding_model_id = embedding_model_id
        self.embedding_region = embedding_region
        self.embed_kwargs = embed_kwargs
        self.index_path = index_path
        self.meta_path = meta_path
        self._index: Optional[faiss.IndexFlatIP] = None
        self._id_to_text: List[str] = []
        self._id_to_meta: List[dict] = []

    def _ensure_index(self) -> faiss.IndexFlatIP:
        if self._index is None:
            self._index = faiss.IndexFlatIP(EMBEDDING_DIM)
        return self._index

    def add(
        self,
        texts: List[str],
        metadatas: Optional[List[dict]] = None,
    ) -> None:
        """Embed texts and add to the index. Optionally attach metadata per chunk."""
        if not texts:
            return
        vectors = embed_texts(
            texts,
            model_id=self.embedding_model_id,
            region=self.embedding_region,
            normalize=True,
            **self.embed_kwargs,
        )
        arr = np.array(vectors, dtype=np.float32)
        index = self._ensure_index()
        index.add(arr)
        self._id_to_text.extend(texts)
        self._id_to_meta.extend(metadatas or [{}] * len(texts))

    def search(
        self,
        query: str,
        k: int = 5,
        domain: Optional[str] = None,
    ) -> List[Tuple[str, float, dict]]:
        """
        Search by query text. Returns list of (text, score, metadata).
        Score is cosine similarity (higher is better).
        If domain is set, only chunks with metadata["domain"] == domain are returned (filter after search).
        """
        if not self._index or self._index.ntotal == 0:
            return []
        qvec = embed_text(
            query,
            model_id=self.embedding_model_id,
            region=self.embedding_region,
            normalize=True,
            **self.embed_kwargs,
        )
        q = np.array([qvec], dtype=np.float32)
        # When filtering by domain, fetch more candidates then filter
        fetch_k = min(k * 4, self._index.ntotal) if domain else min(k, self._index.ntotal)
        scores, indices = self._index.search(q, fetch_k)
        out = []
        for idx, score in zip(indices[0], scores[0]):
            if idx < 0:
                continue
            text = self._id_to_text[idx] if idx < len(self._id_to_text) else ""
            meta = self._id_to_meta[idx] if idx < len(self._id_to_meta) else {}
            if domain and meta.get("domain") != domain:
                continue
            out.append((text, float(score), meta))
            if len(out) >= k:
                break
        return out

    def search_as_context(
        self,
        query: str,
        k: int = 5,
        max_chars: int = 3000,
        domain: Optional[str] = None,
    ) -> str:
        """Return top-k chunks as a single context string for the LLM. Optionally filter by domain."""
        hits = self.search(query, k=k, domain=domain)
        parts = []
        total = 0
        for text, _score, _meta in hits:
            if total + len(text) > max_chars:
                break
            parts.append(text)
            total += len(text)
        return "\n\n".join(parts) if parts else ""

    def save(self, index_path: Optional[str] = None, meta_path: Optional[str] = None) -> None:
        """Persist FAISS index and id->text (+ metadata) to disk."""
        ip = index_path or self.index_path
        mp = meta_path or self.meta_path
        if not ip or not mp:
            raise ValueError("index_path and meta_path must be set to save")
        if self._index is None or self._index.ntotal == 0:
            logger.warning("Nothing to save: index is empty")
            return
        Path(ip).parent.mkdir(parents=True, exist_ok=True)
        faiss.write_index(self._index, ip)
        meta = {
            "texts": self._id_to_text,
            "metadatas": self._id_to_meta,
            "embedding_model_id": self.embedding_model_id,
            "embedding_dim": EMBEDDING_DIM,
        }
        with open(mp, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=0)
        logger.info("Saved FAISS index to %s (%d vectors)", ip, self._index.ntotal)

    def load(self, index_path: Optional[str] = None, meta_path: Optional[str] = None) -> bool:
        """Load FAISS index and metadata from disk. Returns True if loaded."""
        ip = index_path or self.index_path
        mp = meta_path or self.meta_path
        if not ip or not mp or not os.path.isfile(ip) or not os.path.isfile(mp):
            return False
        self._index = faiss.read_index(ip)
        with open(mp, "r", encoding="utf-8") as f:
            meta = json.load(f)
        self._id_to_text = meta.get("texts", [])
        self._id_to_meta = meta.get("metadatas", [{}] * len(self._id_to_text))
        logger.info("Loaded FAISS index from %s (%d vectors)", ip, self._index.ntotal)
        return True

    @property
    def is_loaded(self) -> bool:
        return self._index is not None and self._index.ntotal > 0
