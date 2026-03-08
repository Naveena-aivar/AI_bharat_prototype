"""
Bedrock Titan Text Embeddings V2 for scheme chunks.
"""

import logging
from typing import List

import boto3
import json

logger = logging.getLogger(__name__)

# Titan embed v2 output dimension (must match FAISS index)
EMBEDDING_DIM = 1024


def get_bedrock_runtime(region: str, **kwargs):
    """Create Bedrock Runtime client with optional credentials."""
    # Avoid duplicate region_name (Config.get_aws_config() includes it)
    kwargs = {k: v for k, v in kwargs.items() if k != "region_name"}
    return boto3.client("bedrock-runtime", region_name=region, **kwargs)


def embed_texts(
    texts: List[str],
    model_id: str,
    region: str,
    dimensions: int = EMBEDDING_DIM,
    normalize: bool = True,
    **client_kwargs,
) -> List[List[float]]:
    """
    Embed a list of texts using Amazon Titan Embed Text V2.
    Returns list of vectors (each of length `dimensions`).
    """
    if not texts:
        return []
    client = get_bedrock_runtime(region, **client_kwargs)
    vectors = []
    for text in texts:
        body = {
            "inputText": text[:50000],  # model limit
            "dimensions": dimensions,
            "normalize": normalize,
        }
        response = client.invoke_model(
            modelId=model_id,
            contentType="application/json",
            accept="application/json",
            body=json.dumps(body),
        )
        result = json.loads(response["body"].read())
        vec = result.get("embedding", [])
        vectors.append(vec)
    return vectors


def embed_text(
    text: str,
    model_id: str,
    region: str,
    dimensions: int = EMBEDDING_DIM,
    normalize: bool = True,
    **client_kwargs,
) -> List[float]:
    """Embed a single text. Returns one vector."""
    vectors = embed_texts(
        [text], model_id=model_id, region=region, dimensions=dimensions, normalize=normalize, **client_kwargs
    )
    return vectors[0] if vectors else []
