"""
Migrate Pinecone embeddings from type 'question_sql' to 'metabase_question'.

This script:
1. Deletes ALL vectors with type='question_sql' from Pinecone
2. Uploads new vectors from metabase_queries_enhanced_descriptions_all.json
   with type='metabase_question'

The new 'metabase_question' type is used exclusively for matching user questions
to Metabase query descriptions, separate from Vanna's standard Q-SQL pair flow.
"""

import json
import os
import sys
import io
import time
import argparse
from typing import List, Dict
from pinecone import Pinecone, Vector
from openai import OpenAI
from src.config import Config

if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

DEFAULT_JSON_FILE = "data/metabase_extracts/metabase_queries_enhanced_descriptions_all.json"
VECTOR_TYPE = "metabase_question"
UPSERT_BATCH_SIZE = 100
EMBEDDING_BATCH_SIZE = 100


def count_vectors_by_type(index, namespace: str, vec_type: str, openai_client, embedding_model: str) -> int:
    """Count vectors of a given type using a dummy query (Pinecone has no direct count-by-filter API)."""
    dummy_embedding = openai_client.embeddings.create(
        model=embedding_model, input="count query"
    ).data[0].embedding

    query_params = {
        "vector": dummy_embedding,
        "top_k": 10000,
        "filter": {"type": {"$eq": vec_type}},
        "include_metadata": False,
    }
    if namespace:
        query_params["namespace"] = namespace

    results = index.query(**query_params)
    return len(results.matches)


def generate_embeddings_batch(texts: List[str], openai_client, embedding_model: str) -> List[List[float]]:
    """Generate embeddings for a batch of texts using OpenAI batch API."""
    response = openai_client.embeddings.create(model=embedding_model, input=texts)
    return [item.embedding for item in sorted(response.data, key=lambda x: x.index)]


def delete_question_sql_vectors(index, namespace: str):
    """Delete all vectors with type='question_sql'."""
    delete_params = {
        "filter": {"type": {"$eq": "question_sql"}},
    }
    if namespace:
        delete_params["namespace"] = namespace

    index.delete(**delete_params)


def load_enhanced_descriptions(json_file: str) -> List[Dict]:
    """Load enhanced descriptions JSON file."""
    with open(json_file, "r", encoding="utf-8") as f:
        return json.load(f)


def upload_metabase_question_vectors(
    entries: List[Dict],
    index,
    namespace: str,
    openai_client,
    embedding_model: str,
    start_index: int = 0,
    max_entries: int = None,
):
    """Upload entries as metabase_question vectors using batch embedding + batch upsert."""
    if max_entries is not None:
        entries = entries[:max_entries]
    entries = entries[start_index:]
    total = len(entries)

    print(f"\nUploading {total} entries (starting from index {start_index})")

    successful = 0
    failed = 0
    skipped = 0

    for batch_start in range(0, total, EMBEDDING_BATCH_SIZE):
        batch_entries = entries[batch_start : batch_start + EMBEDDING_BATCH_SIZE]
        batch_num = (batch_start // EMBEDDING_BATCH_SIZE) + 1
        total_batches = (total + EMBEDDING_BATCH_SIZE - 1) // EMBEDDING_BATCH_SIZE

        texts_to_embed = []
        valid_entries = []

        for entry in batch_entries:
            title = entry.get("title", "")
            enhanced_desc = entry.get("enhanced_description", "")
            card_id = entry.get("card_id")
            metabase_url = entry.get("metabase_url", "")

            if not title or not enhanced_desc or not card_id:
                global_idx = batch_start + len(texts_to_embed) + skipped + start_index
                print(f"  [{global_idx + 1}] Skipping (missing title, description, or card_id)")
                skipped += 1
                continue

            combined_text = f"{title}. {enhanced_desc}"
            texts_to_embed.append(combined_text)
            valid_entries.append(entry)

        if not texts_to_embed:
            continue

        try:
            embeddings = generate_embeddings_batch(texts_to_embed, openai_client, embedding_model)
        except Exception as e:
            print(f"  [Batch {batch_num}] Embedding generation failed: {e}")
            failed += len(texts_to_embed)
            continue

        vectors = []
        for entry, embedding in zip(valid_entries, embeddings):
            card_id = entry["card_id"]
            columns = entry.get("columns", [])
            if isinstance(columns, list):
                columns = json.dumps(columns)

            metadata = {
                "type": VECTOR_TYPE,
                "question": entry.get("title", ""),
                "enhanced_description": entry.get("enhanced_description", ""),
                "columns": columns,
                "metabase_url": entry.get("metabase_url", ""),
                "location": entry.get("location", ""),
                "card_id": card_id,
                "sql_preview": entry.get("sql_preview", ""),
                "timestamp": time.time(),
            }

            vectors.append(Vector(id=f"metabase_{card_id}", values=embedding, metadata=metadata))

        for upsert_start in range(0, len(vectors), UPSERT_BATCH_SIZE):
            upsert_batch = vectors[upsert_start : upsert_start + UPSERT_BATCH_SIZE]
            upsert_params = {"vectors": upsert_batch}
            if namespace:
                upsert_params["namespace"] = namespace
            try:
                index.upsert(**upsert_params)
                successful += len(upsert_batch)
            except Exception as e:
                print(f"  [Batch {batch_num}] Upsert failed: {e}")
                failed += len(upsert_batch)

        progress_idx = min(batch_start + EMBEDDING_BATCH_SIZE, total)
        print(f"  [Batch {batch_num}/{total_batches}] Processed {progress_idx}/{total} entries")

        if batch_start + EMBEDDING_BATCH_SIZE < total:
            time.sleep(0.5)

    return successful, failed, skipped


def main():
    parser = argparse.ArgumentParser(
        description="Migrate Pinecone embeddings: delete question_sql, upload metabase_question"
    )
    parser.add_argument(
        "--json-file",
        type=str,
        default=DEFAULT_JSON_FILE,
        help="Path to enhanced descriptions JSON file",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview what will happen without making changes",
    )
    parser.add_argument(
        "--skip-delete",
        action="store_true",
        help="Skip the deletion step (upload only)",
    )
    parser.add_argument(
        "--start-index",
        type=int,
        default=0,
        help="Index to start uploading from (for resuming)",
    )
    parser.add_argument(
        "--max-entries",
        type=int,
        default=None,
        help="Maximum number of entries to upload (for testing)",
    )
    args = parser.parse_args()

    if not os.path.exists(args.json_file):
        print(f"Error: JSON file not found: {args.json_file}")
        return

    print("=" * 70)
    print("MIGRATION: question_sql -> metabase_question")
    print("=" * 70)

    pc = Pinecone(api_key=Config.PINECONE_API_KEY)
    index = pc.Index(Config.PINECONE_INDEX_NAME)
    namespace = Config.PINECONE_NAMESPACE
    openai_client = OpenAI(api_key=Config.OPENAI_API_KEY)
    embedding_model = Config.EMBEDDING_MODEL

    print(f"\n  Index:     {Config.PINECONE_INDEX_NAME}")
    print(f"  Namespace: {namespace}")
    print(f"  Model:     {embedding_model}")
    print(f"  JSON file: {args.json_file}")

    # --- Phase 1: Count existing vectors ---
    print("\n" + "-" * 70)
    print("Phase 1: Counting existing vectors")
    print("-" * 70)

    qs_count = count_vectors_by_type(index, namespace, "question_sql", openai_client, embedding_model)
    mq_count = count_vectors_by_type(index, namespace, VECTOR_TYPE, openai_client, embedding_model)
    print(f"  question_sql vectors:     {qs_count}")
    print(f"  metabase_question vectors: {mq_count}")

    entries = load_enhanced_descriptions(args.json_file)
    print(f"  Entries in JSON file:     {len(entries)}")

    if args.dry_run:
        print("\n[DRY RUN] Would delete {qs_count} question_sql vectors".format(qs_count=qs_count))
        print(f"[DRY RUN] Would upload {len(entries)} metabase_question vectors")
        print("[DRY RUN] No changes made.")
        return

    # --- Phase 2: Delete question_sql vectors ---
    if not args.skip_delete:
        print("\n" + "-" * 70)
        print("Phase 2: Deleting question_sql vectors")
        print("-" * 70)

        if qs_count == 0:
            print("  No question_sql vectors to delete. Skipping.")
        else:
            confirm = input(f"\n  Delete {qs_count} question_sql vectors? [y/N]: ").strip().lower()
            if confirm != "y":
                print("  Aborted by user.")
                return

            print(f"  Deleting {qs_count} question_sql vectors...")
            delete_question_sql_vectors(index, namespace)
            print("  Delete request sent. Waiting 5 seconds for propagation...")
            time.sleep(5)

            remaining = count_vectors_by_type(index, namespace, "question_sql", openai_client, embedding_model)
            print(f"  Remaining question_sql vectors: {remaining}")
    else:
        print("\n  [SKIP] Deletion step skipped (--skip-delete)")

    # --- Phase 3: Upload metabase_question vectors ---
    print("\n" + "-" * 70)
    print("Phase 3: Uploading metabase_question vectors")
    print("-" * 70)

    successful, failed, skipped_count = upload_metabase_question_vectors(
        entries=entries,
        index=index,
        namespace=namespace,
        openai_client=openai_client,
        embedding_model=embedding_model,
        start_index=args.start_index,
        max_entries=args.max_entries,
    )

    # --- Phase 4: Verify ---
    print("\n" + "-" * 70)
    print("Phase 4: Verification")
    print("-" * 70)

    time.sleep(3)
    final_mq = count_vectors_by_type(index, namespace, VECTOR_TYPE, openai_client, embedding_model)
    final_qs = count_vectors_by_type(index, namespace, "question_sql", openai_client, embedding_model)

    print(f"  metabase_question vectors: {final_mq}")
    print(f"  question_sql vectors:      {final_qs}")

    # --- Summary ---
    print("\n" + "=" * 70)
    print("MIGRATION COMPLETE")
    print("=" * 70)
    print(f"  Uploaded:  {successful}")
    print(f"  Failed:    {failed}")
    print(f"  Skipped:   {skipped_count}")
    print(f"  Final metabase_question count: {final_mq}")
    print(f"  Final question_sql count:      {final_qs}")


if __name__ == "__main__":
    main()
