"""
Ingest scheme documents (PDF, DOCX, TXT) into FAISS index: extract text, chunk, embed, save.
Domain indexing (Option A): each chunk gets a "domain" in metadata derived from filename.
"""

import logging
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from schemes.chunking import chunk_document
from schemes.faiss_store import SchemeStore

logger = logging.getLogger(__name__)

# Canonical domain ids used in metadata (must match voice agent / search domain filter)
DOMAINS = ("agriculture", "healthcare", "education", "women_empowerment")


def get_domain_from_filename(filename: str) -> str:
    """
    Derive domain from file path or name for domain indexing.
    Returns one of: agriculture, healthcare, education, women_empowerment.
    Unknown files get "general".
    """
    name = (filename or "").lower()
    if "agriculture" in name or "agri" in name:
        return "agriculture"
    if "health" in name or "medical" in name or "healthcare" in name:
        return "healthcare"
    if "education" in name or "edu" in name:
        return "education"
    if "women" in name or "empowerment" in name:
        return "women_empowerment"
    return "general"


def _extract_docx(path: Path) -> Optional[str]:
    """Extract text from .docx (or .doc that is actually OOXML) via python-docx or zip."""
    try:
        import docx
        doc = docx.Document(path)
        return "\n".join(p.text for p in doc.paragraphs)
    except Exception:
        pass
    # Some .doc files are actually OOXML (docx) with wrong extension
    try:
        import zipfile
        import xml.etree.ElementTree as ET
        with zipfile.ZipFile(path, "r") as z:
            xml_content = z.read("word/document.xml")
        root = ET.fromstring(xml_content)
        paragraphs = []
        for t in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"):
            if t.text:
                paragraphs.append(t.text)
            if t.tail:
                paragraphs.append(t.tail)
        return "\n".join(paragraphs) if paragraphs else None
    except Exception:
        return None


def extract_text_from_file(file_path: str) -> Optional[str]:
    """Extract plain text from PDF, DOCX, DOC, or TXT file."""
    path = Path(file_path)
    if not path.is_file():
        return None
    suf = path.suffix.lower()
    try:
        if suf == ".txt":
            return path.read_text(encoding="utf-8", errors="replace")
        if suf == ".pdf":
            import PyPDF2
            with open(path, "rb") as f:
                reader = PyPDF2.PdfReader(f)
                parts = []
                for page in reader.pages:
                    parts.append(page.extract_text() or "")
                return "\n".join(parts)
        if suf in (".docx", ".doc"):
            return _extract_docx(path)
    except Exception as e:
        logger.warning("Failed to extract text from %s: %s", file_path, e)
        return None
    return None


def ingest_directory(
    directory: str,
    store: SchemeStore,
    use_section_chunking: bool = True,
    chunk_size: int = 800,
    overlap: int = 100,
    extensions: tuple = (".pdf", ".docx", ".doc", ".txt"),
) -> Tuple[int, Dict[str, int]]:
    """
    Scan directory for documents, extract text, chunk, add to store.
    Returns (total_chunks_added, domain_to_chunk_count).
    """
    root = Path(directory)
    domain_counts: Dict[str, int] = {}
    if not root.is_dir():
        logger.error("Not a directory: %s", directory)
        return 0, domain_counts
    total_chunks = 0
    for path in root.rglob("*"):
        if path.suffix.lower() not in extensions:
            continue
        text = extract_text_from_file(str(path))
        if not (text or "").strip():
            continue
        chunks = chunk_document(
            text,
            use_section_chunking=use_section_chunking,
            chunk_size=chunk_size,
            overlap=overlap,
        )
        if not chunks:
            continue
        domain = get_domain_from_filename(path.name)
        metadatas = [{"source": path.name, "domain": domain}] * len(chunks)
        store.add(chunks, metadatas=metadatas)
        total_chunks += len(chunks)
        domain_counts[domain] = domain_counts.get(domain, 0) + len(chunks)
        logger.info("Ingested %s: %d chunks (domain=%s)", path.name, len(chunks), domain)
    return total_chunks, domain_counts
