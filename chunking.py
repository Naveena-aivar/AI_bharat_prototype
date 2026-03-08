"""
Chunk scheme documents for embedding. Section-aware when RAG_USE_SECTION_CHUNKING is true.
"""

import re
from typing import List

# Max chars per chunk (Titan accepts ~8k tokens; ~4 chars/token → ~32k; use smaller for better retrieval)
DEFAULT_CHUNK_SIZE = 800
DEFAULT_OVERLAP = 100


def _split_by_sections(text: str) -> List[str]:
    """Split text by common section headers (lines that look like titles)."""
    # Match lines that are all caps, or end with colon, or are short and look like headers
    section_pattern = re.compile(
        r"\n\s*(?:\d+[\.\)]\s*)?(?:[A-Z][A-Z0-9\s]+:?|[^\n]{1,80}:)\s*\n",
        re.MULTILINE,
    )
    parts = section_pattern.split(text)
    return [p.strip() for p in parts if p.strip()]


def _chunk_fixed(text: str, chunk_size: int, overlap: int) -> List[str]:
    """Split text into fixed-size chunks with overlap."""
    chunks = []
    start = 0
    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(chunk.strip())
        start = end - overlap
    return chunks


def chunk_document(
    text: str,
    use_section_chunking: bool = True,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    overlap: int = DEFAULT_OVERLAP,
) -> List[str]:
    """
    Chunk a document for embedding.
    If use_section_chunking is True, first split by sections, then by size within large sections.
    """
    if not (text or "").strip():
        return []
    text = text.strip()

    if use_section_chunking:
        sections = _split_by_sections(text)
        if len(sections) <= 1 and not sections:
            sections = [text]
        chunks = []
        for sec in sections:
            if len(sec) <= chunk_size:
                if sec.strip():
                    chunks.append(sec.strip())
            else:
                chunks.extend(_chunk_fixed(sec, chunk_size, overlap))
        return [c for c in chunks if c]
    return _chunk_fixed(text, chunk_size, overlap)
