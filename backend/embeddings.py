"""Embeddings via fastembed (ONNX, 384-dim) — no torch/CUDA.

BAAI/bge-small-en-v1.5 is 384-dim, matching the existing vector(384) columns
and match_corpus RPC, so the schema is unchanged. Lightweight (onnxruntime),
which keeps the backend / HF Spaces footprint small.

One place that turns text into vectors, used by the save path (embed on write),
the backfill script, and chat retrieval.
"""

EMBED_DIM = 384
MODEL_NAME = "BAAI/bge-small-en-v1.5"
QUERY_INSTRUCTION = "Represent this sentence for searching relevant passages: "

_model = None


def _get_model():
    """Lazily load the model once (first call downloads ~130MB ONNX, then cached)."""
    global _model
    if _model is None:
        from fastembed import TextEmbedding
        _model = TextEmbedding(model_name=MODEL_NAME)
    return _model


def embed_texts(texts):
    """Return a list of float vectors for the given list of strings.

    Best-effort: returns [] on any failure so callers degrade gracefully.
    """
    texts = [str(t or "")[:8000] for t in texts]
    if not texts:
        return []
    try:
        model = _get_model()
        return [vec.tolist() for vec in model.embed(texts)]
    except Exception as e:
        print(f"  embed error: {e}")
        return []


def embed_one(text):
    vecs = embed_texts([text])
    return vecs[0] if vecs else None


def embed_query(text):
    """Embed a short retrieval query using BGE's recommended instruction."""
    return embed_one(f"{QUERY_INSTRUCTION}{str(text or '').strip()}")


def to_pgvector(vec):
    """Format a python list as the pgvector text literal: '[1,2,3]'."""
    if vec is None or len(vec) == 0:
        return None
    return "[" + ",".join(repr(float(x)) for x in vec) + "]"


def build_doc_text(row):
    """The text we embed for a crawl/article row: title + body."""
    title = (row.get("title") or "").strip()
    body = (row.get("english_text") or row.get("text") or "").strip()
    return (f"{title}\n\n{body}" if title else body)[:8000]
