"""
Export Pinecone vectors' metadata to JSONL.

This enumerates all vector IDs in a given index/namespace and fetches each vector's
metadata (without needing the stored embedding values).

Large text fields in metadata (e.g. `sql`) are exported as truncated previews to keep
files browsable.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional

from dotenv import load_dotenv
from pinecone import Pinecone


def _load_repo_env() -> None:
    """
    Ensure we load the repo's `.env` even if the script is launched from elsewhere.
    """

    repo_root = Path(__file__).resolve().parent
    env_path = repo_root / ".env"
    if env_path.exists():
        load_dotenv(dotenv_path=str(env_path))


def _truncate_str(val: str, preview_len: int) -> Dict[str, Any]:
    """
    Return a dict containing:
      - `preview`: truncated string (or full string if short enough)
      - `full_length`: original length
      - `is_truncated`: whether truncation occurred
    """

    full_length = len(val)
    if preview_len is None or preview_len <= 0 or full_length <= preview_len:
        return {"preview": val, "full_length": full_length, "is_truncated": False}

    return {
        "preview": val[:preview_len] + "...",
        "full_length": full_length,
        "is_truncated": True,
    }


def _apply_preview_to_metadata(
    metadata: Dict[str, Any],
    preview_len: int,
    large_text_keys: Iterable[str],
) -> Dict[str, Any]:
    """
    Truncate selected metadata keys if they contain large strings.
    """

    out = dict(metadata)

    for key in large_text_keys:
        if key not in out:
            continue
        value = out.get(key)
        if not isinstance(value, str):
            continue

        trunc = _truncate_str(value, preview_len)
        out[key] = trunc["preview"]
        out[f"{key}_full_length"] = trunc["full_length"]
        out[f"{key}_is_truncated"] = trunc["is_truncated"]

    return out


def _safe_json_dumps(obj: Any) -> str:
    # ensure_ascii=False so you keep original characters for readability.
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def export_metadata(
    api_key: str,
    index_name: str,
    namespace: str,
    output_path: Path,
    prefix: str = "",
    page_limit: Optional[int] = None,
    fetch_batch_size: int = 100,
    content_preview_length: int = 300,
) -> None:
    pc = Pinecone(api_key=api_key)
    index = pc.Index(index_name)

    stats = index.describe_index_stats()
    ns_breakdown = stats.get("namespaces", {}) if isinstance(stats, dict) else {}
    ns_stats = ns_breakdown.get(namespace) or {}
    expected_count = ns_stats.get("vector_count")

    large_text_keys = [
        # Repo uses these keys heavily for schema/RAG context.
        "sql",
        "ddl",
        "documentation",
        "business_context",
        "enhanced_description",
    ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    written = 0
    exported_vectors_in_namespace = 0

    with output_path.open("w", encoding="utf-8") as f:
        # index.list yields pages of IDs (and handles pagination tokens internally).
        list_kwargs: Dict[str, Any] = {"prefix": prefix or "", "namespace": namespace}
        if page_limit is not None:
            list_kwargs["limit"] = page_limit

        for ids_page in index.list(**list_kwargs):
            # The SDK may yield more IDs than our desired fetch_batch_size.
            # Chunk IDs before fetching to avoid overly large fetch requests.
            for i in range(0, len(ids_page), fetch_batch_size):
                batch_ids = ids_page[i : i + fetch_batch_size]
                fetch_res = index.fetch(
                    ids=batch_ids,
                    namespace=namespace,
                )

                # fetch_res.vectors maps vector_id -> Vector
                vectors_map = getattr(fetch_res, "vectors", {}) or {}
                for vector_id, vector in vectors_map.items():
                    metadata = getattr(vector, "metadata", None) or {}
                    if isinstance(metadata, dict):
                        metadata_out = _apply_preview_to_metadata(
                            metadata=metadata,
                            preview_len=content_preview_length,
                            large_text_keys=large_text_keys,
                        )
                    else:
                        metadata_out = metadata

                    record = {"id": vector_id, "metadata": metadata_out}
                    f.write(_safe_json_dumps(record) + "\n")
                    written += 1

            exported_vectors_in_namespace += len(ids_page)
            if written and written % 500 == 0:
                if expected_count:
                    print(
                        f"Exported {written} vectors (expected ~{expected_count}) to {output_path}"
                    )
                else:
                    print(f"Exported {written} vectors to {output_path}")

    print(
        f"Done. Wrote {written} JSONL vector metadata records to: {output_path}"
    )


def main() -> None:
    _load_repo_env()
    parser = argparse.ArgumentParser(description="Export Pinecone vector metadata to JSONL")
    parser.add_argument("--api-key", default=None, help="Pinecone API key (overrides .env)")
    parser.add_argument("--index", dest="index_name", default=None, help="Pinecone index name")
    parser.add_argument("--namespace", default=None, help="Pinecone namespace")
    parser.add_argument("--prefix", default="", help="Optional vector ID prefix filter")
    parser.add_argument(
        "--page-limit",
        type=int,
        default=None,
        help="Max IDs per ID-list page (SDK pagination). Default: SDK default.",
    )
    parser.add_argument(
        "--fetch-batch-size",
        type=int,
        default=100,
        help="How many IDs to fetch metadata for per network call.",
    )
    parser.add_argument(
        "--content-preview-length",
        type=int,
        default=300,
        help="Truncate large string metadata fields (sql/ddl/documentation/etc) to this length.",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=None,
        help="Output JSONL file path. Default: pinecone_vector_metadata_<index>_<namespace>.jsonl",
    )

    args = parser.parse_args()

    api_key = args.api_key or str(
        __import__("os").environ.get("PINECONE_API_KEY", "")
    )
    index_name = args.index_name or str(
        __import__("os").environ.get("PINECONE_INDEX_NAME", "")
    )
    namespace = args.namespace or str(
        __import__("os").environ.get("PINECONE_NAMESPACE", "")
    )

    missing = [k for k, v in [("PINECONE_API_KEY", api_key), ("PINECONE_INDEX_NAME", index_name), ("PINECONE_NAMESPACE", namespace)] if not v]
    if missing:
        raise SystemExit(f"Missing required Pinecone config values: {', '.join(missing)}")

    if args.output:
        output_path = Path(args.output)
    else:
        safe_ns = namespace if namespace else "default"
        output_path = Path(f"pinecone_vector_metadata_{index_name}_{safe_ns}.jsonl")

    export_metadata(
        api_key=api_key,
        index_name=index_name,
        namespace=namespace,
        output_path=output_path,
        prefix=args.prefix or "",
        page_limit=args.page_limit,
        fetch_batch_size=args.fetch_batch_size,
        content_preview_length=args.content_preview_length,
    )


if __name__ == "__main__":
    main()

