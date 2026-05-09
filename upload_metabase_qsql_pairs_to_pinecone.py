"""Upload Metabase question-SQL pairs from merged JSON to Pinecone.

Vector text for embedding: [question + enhanced_description + full sql]
Stored vector type: "question_sql"
"""

import argparse
import hashlib
import json
import time
from typing import Any, Dict, List, Optional

from pinecone import Vector

from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore


def _to_text(value: Any) -> str:
    if value is None:
        return ""
    return str(value)


def _vector_id(card_id: Optional[Any], combined_text: str) -> str:
    """Create deterministic vector IDs to avoid duplicate inserts."""
    if card_id is not None:
        return f"metabase_qsql_{card_id}"
    digest = hashlib.md5(combined_text.encode("utf-8")).hexdigest()
    return f"metabase_qsql_{digest}"


def _load_records(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON array at {path}")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Upload merged Metabase question-SQL pairs to Pinecone."
    )
    parser.add_argument(
        "--merged_json",
        default=r"E:\Cursor Files\vanna_tool_git\data\metabase_extracts\metabase_queries_20260305_224624_with_enhanced_descriptions.json",
        help="Path to merged JSON file.",
    )
    parser.add_argument(
        "--batch_size",
        type=int,
        default=32,
        help="Pinecone upsert batch size.",
    )
    args = parser.parse_args()

    if args.batch_size <= 0:
        raise ValueError("--batch_size must be greater than 0")

    if not Config.PINECONE_API_KEY or not Config.PINECONE_INDEX_NAME:
        raise RuntimeError("Missing Pinecone configuration in .env")
    if not Config.OPENAI_API_KEY:
        raise RuntimeError("Missing OpenAI configuration in .env")

    records = _load_records(args.merged_json)
    vector_store = PineconeVectorStore()

    total = len(records)
    matched_description = 0
    missing_description = 0
    skipped_invalid = 0
    uploaded = 0
    vectors: List[Vector] = []

    def flush_batch() -> None:
        nonlocal vectors, uploaded
        if not vectors:
            return
        params: Dict[str, Any] = {"vectors": vectors}
        if vector_store.namespace:
            params["namespace"] = vector_store.namespace
        vector_store.index.upsert(**params)
        uploaded += len(vectors)
        vectors = []

    for idx, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            skipped_invalid += 1
            continue

        question = _to_text(rec.get("question")).strip()
        sql = _to_text(rec.get("sql")).strip()
        enhanced = rec.get("enhanced_description")
        enhanced_text = _to_text(enhanced).strip()

        if not question or not sql:
            skipped_invalid += 1
            continue

        if enhanced is None:
            missing_description += 1
        else:
            matched_description += 1

        # Required embedding text: [title + enhanced description + full sql]
        combined_text = f"{question}\n{enhanced_text}\n{sql}"
        embedding = vector_store._generate_embedding(combined_text)

        card_id = rec.get("card_id")
        metadata: Dict[str, Any] = {
            "type": "question_sql",
            "source": "metabase",
            "question": question,
            "sql": sql,
            "enhanced_description": enhanced if enhanced is not None else "",
            "timestamp": time.time(),
        }

        if card_id is not None:
            metadata["card_id"] = card_id
        if rec.get("metabase_url"):
            metadata["metabase_url"] = rec["metabase_url"]
        if rec.get("location"):
            metadata["location"] = rec["location"]

        vec_id = _vector_id(card_id, combined_text)
        vectors.append(Vector(id=vec_id, values=embedding, metadata=metadata))

        if len(vectors) >= args.batch_size:
            flush_batch()
            print(f"Upserted {uploaded}/{total} records...")

        if idx % 100 == 0:
            print(f"Prepared {idx}/{total} records...")

    flush_batch()

    print("\nUpload complete")
    print(f"Input records: {total}")
    print(f"Uploaded vectors: {uploaded}")
    print(f"Skipped invalid records: {skipped_invalid}")
    print(f"Records with enhanced_description: {matched_description}")
    print(f"Records missing enhanced_description: {missing_description}")
    print(f"Vector type used: question_sql")
    print(f"Index: {Config.PINECONE_INDEX_NAME}")
    print(f"Namespace: {vector_store.namespace or '<default>'}")


if __name__ == "__main__":
    main()

