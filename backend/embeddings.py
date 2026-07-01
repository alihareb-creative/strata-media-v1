"""Optional local embeddings for vector-assisted dashboard analysis."""

EMBED_DIM = 384
MODEL_NAME = "BAAI/bge-small-en-v1.5"

_model = None


def _get_model():
    global _model
    if _model is None:
        from fastembed import TextEmbedding

        _model = TextEmbedding(model_name=MODEL_NAME)
    return _model


def embed_texts(texts):
    values = [str(text or "")[:8000] for text in texts]
    if not values:
        return []
    try:
        return [vector.tolist() for vector in _get_model().embed(values)]
    except Exception as exc:
        print(f"Embedding unavailable: {exc}")
        return []


def embed_one(text):
    vectors = embed_texts([text])
    return vectors[0] if vectors else None


def to_pgvector(vector):
    if not vector:
        return None
    return "[" + ",".join(repr(float(value)) for value in vector) + "]"
