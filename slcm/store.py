"""ChromaDB VectorStore (ephemeral /tmp for Vercel or persistent for Render/local) with lightweight HashEmbedding."""
from __future__ import annotations

import hashlib
import math
import re
from . import config
from .ingest import Chunk


class HashEmbedding:
    DIM = 384

    def __init__(self):
        pass

    @staticmethod
    def name() -> str:
        return "slcm-hash"

    def get_config(self):
        return {}

    @staticmethod
    def build_from_config(cfg):
        return HashEmbedding()

    @staticmethod
    def _embed_one(text: str) -> list[float]:
        v = [0.0] * 384
        for tok in re.findall(r"[a-z0-9]+", text.lower()):
            h = int(hashlib.md5(tok.encode()).hexdigest(), 16)
            v[h % 384] += 1.0 if (h >> 20) % 2 else -1.0
        n = math.sqrt(sum(x * x for x in v))
        return [x / n for x in v] if n else v

    def __call__(self, input):
        return [self._embed_one(t) for t in input]

    def embed_query(self, input):
        return self(input)

    def embed_documents(self, input):
        return self(input)


def _embedding_fn():
    if config.EMBEDDINGS == "hash":
        return HashEmbedding()
    from chromadb.utils import embedding_functions

    return embedding_functions.DefaultEmbeddingFunction()


class VectorStore:
    def __init__(self, path: str | None = None, collection: str = "slcm", ephemeral: bool = False, client=None):
        import chromadb

        if client is not None:
            self.client = client
        elif ephemeral:
            self.client = chromadb.EphemeralClient()
        else:
            self.client = chromadb.PersistentClient(path=path or str(config.CHROMA_DIR))
        self.name = collection
        self.col = self.client.get_or_create_collection(
            collection, embedding_function=_embedding_fn(), metadata={"hnsw:space": "cosine"}
        )

    def add(self, chunks: list[Chunk]) -> int:
        if not chunks:
            return 0
        ids = [hashlib.md5(f"{c.source}|{c.label}|{c.text}".encode()).hexdigest() for c in chunks]
        self.col.upsert(
            ids=ids,
            documents=[c.text for c in chunks],
            metadatas=[{"source": c.source, "label": c.label, "index": c.index} for c in chunks],
        )
        return len(chunks)

    def delete_source(self, source: str):
        self.col.delete(where={"source": source})

    def reset(self):
        self.client.delete_collection(self.name)
        self.col = self.client.get_or_create_collection(
            self.name, embedding_function=_embedding_fn(), metadata={"hnsw:space": "cosine"}
        )

    def count(self) -> int:
        return self.col.count()

    def sources(self) -> dict[str, dict]:
        if not self.count():
            return {}
        metas = self.col.get(include=["metadatas"])["metadatas"]
        units: dict[str, set[str]] = {}
        chunks: dict[str, int] = {}
        for m in metas:
            src = m["source"]
            chunks[src] = chunks.get(src, 0) + 1
            units.setdefault(src, set()).add(m.get("label", ""))
        return {src: {"chunks": chunks[src], "units": len(units[src])} for src in chunks}

    def all_chunks(self, sources: list[str] | None = None) -> list[dict]:
        if not self.count():
            return []
        res = self.col.get(include=["documents", "metadatas"])
        rows = [{"text": d, **m} for d, m in zip(res["documents"], res["metadatas"])]
        if sources:
            rows = [r for r in rows if r["source"] in sources]
        rows.sort(key=lambda r: (r["source"], r["index"]))
        return rows

    def query(self, q: str, k: int = config.TOP_K, sources: list[str] | None = None) -> list[dict]:
        if not self.count():
            return []
        where = {"source": {"$in": sources}} if sources else None
        res = self.col.query(
            query_texts=[q], n_results=min(k, self.count()), where=where,
            include=["documents", "metadatas", "distances"],
        )
        return [
            {"text": d, "distance": dist, **m}
            for d, m, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])
        ]
