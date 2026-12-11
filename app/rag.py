"""Hybrid LanceDB + FastEmbed (Nomic v1.5 INT8 + MiniLM Cross-Encoder) RAG engine."""

from __future__ import annotations

import re
import threading
import time
from typing import Any

import lancedb
import pyarrow as pa
import pyarrow.compute as pc

from app.config import CACHE_DIR, EMBED_MODEL, LANCEDB_DIR, LANCE_TABLE_NAME, RERANK_MODEL

_RAG_INSTANCE: HybridRagEngine | None = None
_RAG_LOCK = threading.Lock()

VECTOR_DIM = 768  # nomic-embed-text-v1.5-Q output dimension

SCHEMA = pa.schema(
    [
        pa.field("chunk_id", pa.string()),
        pa.field("doc_id", pa.string()),
        pa.field("filename", pa.string()),
        pa.field("source_type", pa.string()),
        pa.field("breadcrumb", pa.string()),
        pa.field("text", pa.string()),
        pa.field("word_count", pa.int32()),
        pa.field("vector", pa.list_(pa.float32(), VECTOR_DIM)),
    ]
)


class HybridRagEngine:
    """Serverless hybrid vector + Tantivy BM25 + ONNX cross-encoder engine."""

    def __init__(self) -> None:
        self.db = lancedb.connect(str(LANCEDB_DIR))
        self._embedder = None
        self._reranker = None
        self._model_lock = threading.Lock()
        self._fts_ready = False

    def _ensure_models(self) -> None:
        if self._embedder is not None and self._reranker is not None:
            return
        with self._model_lock:
            if self._embedder is None:
                from fastembed import TextEmbedding

                self._embedder = TextEmbedding(
                    model_name=EMBED_MODEL,
                    cache_dir=str(CACHE_DIR / "fastembed"),
                )
            if self._reranker is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder

                self._reranker = TextCrossEncoder(
                    model_name=RERANK_MODEL,
                    cache_dir=str(CACHE_DIR / "fastembed"),
                )

    def table_exists(self) -> bool:
        try:
            if hasattr(self.db, "list_tables"):
                res = self.db.list_tables()
                names = res.tables if hasattr(res, "tables") else list(res)
                return LANCE_TABLE_NAME in names
            return LANCE_TABLE_NAME in self.db.table_names()
        except Exception:
            return False

    def _get_or_create_table(self):
        if self.table_exists():
            return self.db.open_table(LANCE_TABLE_NAME)
        return self.db.create_table(LANCE_TABLE_NAME, schema=SCHEMA, mode="overwrite")

    def count_chunks(self) -> int:
        if not self.table_exists():
            return 0
        try:
            return self.db.open_table(LANCE_TABLE_NAME).count_rows()
        except Exception:
            return 0

    def upsert_document_chunks(self, doc_id: str, chunks: list[dict[str, Any]]) -> None:
        if not chunks:
            return
        self._ensure_models()
        table = self._get_or_create_table()
        safe_doc = doc_id.replace("'", "''")
        try:
            table.delete(f"doc_id = '{safe_doc}'")
        except Exception:
            pass

        texts = [c["text"] for c in chunks]
        # Keep batch_size=4 so Nomic 8K attention buffers stay <80 MB on 12 GB RAM hosts
        vectors = [vec.tolist() for vec in self._embedder.passage_embed(texts, batch_size=4)]
        rows = []
        for c, vec in zip(chunks, vectors):
            rows.append(
                {
                    "chunk_id": c["chunk_id"],
                    "doc_id": c["doc_id"],
                    "filename": c["filename"],
                    "source_type": c["source_type"],
                    "breadcrumb": c["breadcrumb"],
                    "text": c["text"],
                    "word_count": int(c["word_count"]),
                    "vector": [float(x) for x in vec],
                }
            )
        table.add(rows)

    def rebuild_fts_index(self) -> None:
        if not self.table_exists():
            return
        try:
            table = self.db.open_table(LANCE_TABLE_NAME)
            if table.count_rows() > 0:
                table.create_fts_index("text", replace=True)
                self._fts_ready = True
        except Exception:
            self._fts_ready = False

    def get_chunk(self, chunk_id: str) -> dict[str, Any] | None:
        if not self.table_exists():
            return None
        table = self.db.open_table(LANCE_TABLE_NAME)
        arrow_tbl = table.to_arrow()
        filtered = arrow_tbl.filter(pc.equal(arrow_tbl["chunk_id"], chunk_id))
        rows = filtered.to_pylist()
        if not rows:
            return None
        row = rows[0]
        row.pop("vector", None)
        return row

    def list_documents(self) -> list[dict[str, Any]]:
        if not self.table_exists():
            return []
        table = self.db.open_table(LANCE_TABLE_NAME)
        arrow_tbl = table.to_arrow().select(["doc_id", "filename", "source_type", "word_count"])
        summary: dict[str, dict[str, Any]] = {}
        for row in arrow_tbl.to_pylist():
            did = row["doc_id"]
            if did not in summary:
                summary[did] = {
                    "doc_id": did,
                    "filename": row["filename"],
                    "source_type": row["source_type"],
                    "chunks": 0,
                    "words": 0,
                }
            summary[did]["chunks"] += 1
            summary[did]["words"] += int(row["word_count"] or 0)
        return sorted(summary.values(), key=lambda x: x["filename"].lower())

    def search(
        self,
        query: str,
        scope: str = "all",
        top_k: int = 6,
        max_context_words: int = 1750,
    ) -> dict[str, Any]:
        """Run Hybrid (Nomic INT8 + Tantivy BM25) search followed by MiniLM reranking."""
        t0 = time.perf_counter()
        if not self.table_exists() or self.count_chunks() == 0:
            return {"chunks": [], "latency_ms": 0.0, "xml_context": ""}

        self._ensure_models()
        table = self.db.open_table(LANCE_TABLE_NAME)
        q_vec = [float(x) for x in next(iter(self._embedder.query_embed(query)))]

        where_clause = None
        if scope and scope != "all":
            safe_scope = re.sub(r"[^a-zA-Z0-9_]", "", scope)
            where_clause = f"source_type = '{safe_scope}'"

        candidates: list[dict[str, Any]] = []
        try:
            q = (
                table.search(query_type="hybrid", vector_column_name="vector", fts_columns="text")
                .vector(q_vec)
                .text(query)
            )
            if where_clause:
                q = q.where(where_clause)
            candidates = q.limit(12).to_list()
        except Exception:
            # Dense vector fallback if FTS index is unbuilt or query syntax fails
            q = table.search(q_vec, vector_column_name="vector")
            if where_clause:
                q = q.where(where_clause)
            candidates = q.limit(12).to_list()

        if not candidates:
            return {
                "chunks": [],
                "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
                "xml_context": "",
            }

        # Deduplicate preserving order
        seen: set[str] = set()
        unique_candidates: list[dict[str, Any]] = []
        for row in candidates:
            cid = row.get("chunk_id")
            if cid and cid not in seen:
                seen.add(cid)
                row.pop("vector", None)
                unique_candidates.append(row)

        doc_texts = [c["text"] for c in unique_candidates]
        rerank_scores = list(self._reranker.rerank(query, doc_texts))
        for c, sc in zip(unique_candidates, rerank_scores):
            c["rerank_score"] = round(float(sc), 4)

        ranked = sorted(unique_candidates, key=lambda x: x["rerank_score"], reverse=True)

        selected: list[dict[str, Any]] = []
        used_words = 0
        for item in ranked:
            wc = int(item.get("word_count") or len(item["text"].split()))
            if selected and (len(selected) >= top_k or used_words + wc > max_context_words):
                break
            selected.append(item)
            used_words += wc

        xml_blocks = []
        for idx, c in enumerate(selected, start=1):
            ref = f"S{idx}"
            c["ref"] = ref
            xml_blocks.append(
                f'<source ref="{ref}" id="{c["chunk_id"]}" origin="{c["filename"]} | {c["breadcrumb"]}" scope="{c["source_type"]}">\n'
                f'{c["text"]}\n'
                f"</source>"
            )

        return {
            "chunks": selected,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "xml_context": "\n\n".join(xml_blocks),
        }


def get_rag_engine() -> HybridRagEngine:
    global _RAG_INSTANCE
    if _RAG_INSTANCE is None:
        with _RAG_LOCK:
            if _RAG_INSTANCE is None:
                _RAG_INSTANCE = HybridRagEngine()
    return _RAG_INSTANCE
