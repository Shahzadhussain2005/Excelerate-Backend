"""Qdrant collection of leaf-part vectors. BM25 stays in memory."""
from __future__ import annotations
import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance, FieldCondition, Filter, MatchAny, PayloadSchemaType,
    PointStruct, Range, VectorParams,
)

import config

_INDEXES = {
    "year": PayloadSchemaType.INTEGER,
    "paper": PayloadSchemaType.INTEGER,
    "variant": PayloadSchemaType.INTEGER,
    "marks": PayloadSchemaType.INTEGER,
    "session": PayloadSchemaType.KEYWORD,
    "paper_key": PayloadSchemaType.KEYWORD,
    "topics": PayloadSchemaType.KEYWORD,
}

_PAYLOAD_KEYS = (
    "id", "paper_key", "question_no", "qid", "label", "year", "session",
    "paper", "variant", "marks", "topics", "text", "ms_text",
    "images", "stem_images", "ms_images",
)


def client() -> QdrantClient:
    return QdrantClient(url=config.QDRANT_URL, api_key=config.QDRANT_API_KEY, timeout=60)


def point_id(record_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, record_id))


def ensure_collection(c: QdrantClient, size: int) -> None:
    name = config.QDRANT_COLLECTION
    if not c.collection_exists(name):
        c.create_collection(
            collection_name=name,
            vectors_config=VectorParams(size=size, distance=Distance.COSINE),
        )
    info = c.get_collection(name)
    vectors = info.config.params.vectors
    existing = vectors.size if hasattr(vectors, "size") else next(iter(vectors.values())).size
    if existing != size:
        raise RuntimeError(f"collection {name} has size {existing}, model produced {size}")
    for field, schema in _INDEXES.items():
        try:
            c.create_payload_index(name, field_name=field, field_schema=schema)
        except Exception as e:
            if "already exists" not in str(e).lower():
                raise


def payload_of(record: dict) -> dict:
    payload = {k: record.get(k) for k in _PAYLOAD_KEYS}
    payload["marks"] = record.get("marks") or 0
    payload["topics"] = list(record.get("topics") or [])
    return payload


def upsert_records(c: QdrantClient, records: list[dict], vectors) -> None:
    name = config.QDRANT_COLLECTION
    batch = 128
    points = [
        PointStruct(id=point_id(r["id"]), vector=v.tolist(), payload=payload_of(r))
        for r, v in zip(records, vectors)
    ]
    for i in range(0, len(points), batch):
        c.upsert(collection_name=name, points=points[i:i + batch], wait=True)


def collection_count(c: QdrantClient) -> int:
    if not c.collection_exists(config.QDRANT_COLLECTION):
        return 0
    return c.count(config.QDRANT_COLLECTION, exact=True).count


def query_filter(filters) -> Filter | None:
    """Year, paper, session, variant, and marks. Topic text stays a Python substring check."""
    must = []
    if filters.years:
        must.append(FieldCondition(key="year", match=MatchAny(any=list(filters.years))))
    if filters.sessions:
        must.append(FieldCondition(key="session", match=MatchAny(any=list(filters.sessions))))
    if filters.papers:
        must.append(FieldCondition(key="paper", match=MatchAny(any=list(filters.papers))))
    if filters.variants:
        must.append(FieldCondition(key="variant", match=MatchAny(any=list(filters.variants))))
    if filters.min_marks is not None or filters.max_marks is not None:
        must.append(FieldCondition(key="marks", range=Range(gte=filters.min_marks, lte=filters.max_marks)))
    return Filter(must=must) if must else None
