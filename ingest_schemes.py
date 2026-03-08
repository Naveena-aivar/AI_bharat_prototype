#!/usr/bin/env python3
"""
Ingest scheme documents from a directory into the FAISS index.
Usage:
  python -m scripts.ingest_schemes [--dir DOCS_DIR] [--save-only-path INDEX_PATH]
  Set FAISS_INDEX_PATH and SCHEMES_META_PATH in .env, or pass --save-only-path for both.
"""

import argparse
import logging
import os
import sys

# Ensure backend root is on path
_backend = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _backend)

from dotenv import load_dotenv
load_dotenv(os.path.join(_backend, ".env"))
load_dotenv(os.path.join(_backend, ".env.local"), override=True)

from config.settings import Config
from schemes.faiss_store import SchemeStore
from schemes.ingest import ingest_directory, DOMAINS

logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Ingest scheme documents into FAISS index")
    parser.add_argument(
        "--dir",
        default=os.path.join(_backend, "data", "scheme_docs"),
        help="Directory containing PDF, DOCX, DOC, TXT files",
    )
    parser.add_argument(
        "--index-path",
        default=None,
        help="Override FAISS index output path (default: FAISS_INDEX_PATH from config)",
    )
    parser.add_argument(
        "--meta-path",
        default=None,
        help="Override metadata JSON output path (default: SCHEMES_META_PATH from config)",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=800,
        help="Max characters per chunk",
    )
    parser.add_argument(
        "--overlap",
        type=int,
        default=100,
        help="Overlap between chunks",
    )
    args = parser.parse_args()

    index_path = args.index_path or Config.FAISS_INDEX_PATH
    meta_path = args.meta_path or Config.SCHEMES_META_PATH
    if not index_path or not meta_path:
        logger.error("Set FAISS_INDEX_PATH and SCHEMES_META_PATH in .env or pass --index-path and --meta-path")
        sys.exit(1)

    store = SchemeStore(
        embedding_model_id=Config.BEDROCK_EMBEDDING_MODEL_ID,
        embedding_region=Config.AWS_REGION,
        index_path=index_path,
        meta_path=meta_path,
        **Config.get_aws_config(),
    )

    if not os.path.isdir(args.dir):
        logger.warning("Directory does not exist: %s. Creating it. Add PDF/DOCX/TXT files and run again.", args.dir)
        os.makedirs(args.dir, exist_ok=True)
        sys.exit(0)

    n, domain_counts = ingest_directory(
        args.dir,
        store,
        use_section_chunking=Config.RAG_USE_SECTION_CHUNKING,
        chunk_size=args.chunk_size,
        overlap=args.overlap,
    )
    if n == 0:
        logger.warning("No chunks ingested. Add PDF, DOCX, or TXT files to %s", args.dir)
        sys.exit(0)

    store.save()
    logger.info("Ingest complete. Total chunks: %d. Index saved to %s", n, index_path)
    # Summary so you can see which domains are in the index
    summary = ", ".join(f"{d}={domain_counts.get(d, 0)}" for d in DOMAINS)
    logger.info("Domains in index: %s", summary)
    missing = [d for d in DOMAINS if domain_counts.get(d, 0) == 0]
    if missing:
        logger.warning(
            "Only %s domain(s) have content. To get all 4 domains, add files whose names contain: %s. Use PDF or DOCX for best compatibility.",
            len(DOMAINS) - len(missing),
            ", ".join(missing),
        )


if __name__ == "__main__":
    main()
