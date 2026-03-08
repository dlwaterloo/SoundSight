"""ChromaDB: store and retrieve recent narration/context for temporal coherence."""
import os
import time
from typing import Optional

from config import config

try:
    import chromadb
    from chromadb.config import Settings as ChromaSettings
    CHROMA_AVAILABLE = True
except ImportError:
    CHROMA_AVAILABLE = False

# Use a simple embedding: we don't require sentence-transformers for minimal setup;
# we can use a tiny embedding model or just store text and return last N.
# ChromaDB can use its default embedding if we don't pass one.
_embedding_fn = None


def _get_embedding_fn():
    global _embedding_fn
    if _embedding_fn is not None:
        return _embedding_fn
    try:
        from sentence_transformers import SentenceTransformer
        _embedding_fn = SentenceTransformer("all-MiniLM-L6-v2")
        return _embedding_fn
    except ImportError:
        return None


def _embed(text: str) -> list[float]:
    fn = _get_embedding_fn()
    if fn is not None:
        return fn.encode(text, convert_to_numpy=True).tolist()
    # Fallback: ChromaDB default (all-MiniLM-L6-v2 via API) or dummy
    return [0.0] * 384  # MiniLM dimension


class ChromaContextService:
    """Store analysis results and retrieve recent context by session."""

    def __init__(self, persist_directory: Optional[str] = None):
        self.persist_directory = str(persist_directory or config.CHROMA_PERSIST_DIR)
        self._client = None
        self._collections: dict[str, any] = {}

    def _ensure_client(self):
        if not CHROMA_AVAILABLE:
            raise RuntimeError("chromadb is not installed")
        if self._client is None:
            config.CHROMA_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
            # Hide API keys from ChromaDB's pydantic-settings during client creation
            saved = {}
            for k in list(os.environ):
                if k.startswith(("GEMINI_", "NANO_", "REPLICATE_")):
                    saved[k] = os.environ.pop(k)
            try:
                self._client = chromadb.PersistentClient(
                    path=self.persist_directory,
                    settings=ChromaSettings(anonymized_telemetry=False),
                )
            finally:
                os.environ.update(saved)

    def _collection(self, session_id: str):
        self._ensure_client()
        if session_id not in self._collections:
            self._collections[session_id] = self._client.get_or_create_collection(
                name=f"soundsight_{session_id}",
                metadata={"description": "SoundSight session context"},
            )
        return self._collections[session_id]

    def add(
        self,
        session_id: str,
        narration: str,
        soundscape: list[str],
        context_cards: list[str],
    ):
        """Store one analysis result."""
        try:
            text = f"Narration: {narration}. Soundscape: {', '.join(soundscape)}. Cards: {', '.join(context_cards)}"
            emb = _embed(text)
            coll = self._collection(session_id)
            ts = time.time()
            coll.add(
                ids=[f"{session_id}_{ts}"],
                embeddings=[emb],
                documents=[text],
                metadatas=[{"timestamp": ts, "narration": narration}],
            )
        except Exception:
            pass

    def get_recent_context(self, session_id: str, last_n_seconds: float = 30.0) -> str:
        """Return recent narrations as a string for the Gemini prompt."""
        try:
            coll = self._collection(session_id)
            results = coll.get(include=["documents", "metadatas"], limit=20)
            if not results or not results["metadatas"]:
                return ""
            cut = time.time() - last_n_seconds
            # Sort by timestamp descending (most recent first)
            items = list(zip(results["metadatas"], results["documents"]))
            items.sort(key=lambda x: x[0].get("timestamp", 0), reverse=True)
            parts = [
                m["narration"]
                for m, _ in items
                if m.get("timestamp", 0) >= cut and m.get("narration")
            ]
            return " | ".join(parts[:5])
        except Exception:
            return ""
