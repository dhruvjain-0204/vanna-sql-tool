import argparse
import json
import os
from typing import Any, Dict, List, Optional, Tuple


def _load_json_array(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)

    if not isinstance(data, list):
        raise ValueError(f"Expected a JSON array at {path}, got {type(data).__name__}")
    # We expect each item to be an object/dict (but keep validation light)
    return data  # type: ignore[return-value]


def _card_key(card_id: Any) -> Optional[str]:
    if card_id is None:
        return None
    try:
        return str(int(card_id)) if isinstance(card_id, bool) is False else str(card_id)
    except (TypeError, ValueError):
        return str(card_id)


def _build_enhanced_map(
    enhanced_records: List[Dict[str, Any]],
) -> Dict[str, Optional[str]]:
    """
    Map card_id (as string) -> enhanced_description.
    If duplicates exist, keep the first one encountered.
    """
    out: Dict[str, Optional[str]] = {}
    for rec in enhanced_records:
        if not isinstance(rec, dict):
            continue
        key = _card_key(rec.get("card_id"))
        if not key:
            continue
        if key in out:
            continue  # keep first
        out[key] = rec.get("enhanced_description", None)
    return out


def merge_metabase_queries(
    base_records: List[Dict[str, Any]],
    enhanced_records: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], int, int]:
    enhanced_map = _build_enhanced_map(enhanced_records)

    merged: List[Dict[str, Any]] = []
    matched = 0

    for rec in base_records:
        if not isinstance(rec, dict):
            continue
        new_rec = dict(rec)  # keep all original fields as-is

        key = _card_key(rec.get("card_id"))
        if key and key in enhanced_map:
            new_rec["enhanced_description"] = enhanced_map[key]
            matched += 1
        else:
            new_rec["enhanced_description"] = None

        merged.append(new_rec)

    missing = len(base_records) - matched
    return merged, matched, missing


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge Metabase query list with enhanced descriptions by card_id."
    )
    parser.add_argument(
        "--base_json",
        default=r"E:\Cursor Files\vanna_tool_git\data\metabase_extracts\metabase_queries_20260305_224624.json",
        help="Path to metabase_queries_*.json (base records).",
    )
    parser.add_argument(
        "--enhanced_json",
        default=r"E:\Cursor Files\vanna_tool_git\data\metabase_extracts\metabase_queries_enhanced_descriptions_all.json",
        help="Path to metabase_queries_enhanced_descriptions_all.json (enhanced records).",
    )
    parser.add_argument(
        "--out_json",
        default=r"E:\Cursor Files\vanna_tool_git\data\metabase_extracts\metabase_queries_20260305_224624_with_enhanced_descriptions.json",
        help="Output path for merged JSON array.",
    )

    args = parser.parse_args()

    base_records = _load_json_array(args.base_json)
    enhanced_records = _load_json_array(args.enhanced_json)

    merged, matched, missing = merge_metabase_queries(base_records, enhanced_records)

    out_dir = os.path.dirname(args.out_json)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    with open(args.out_json, "w", encoding="utf-8") as f:
        json.dump(merged, f, ensure_ascii=False)

    total = len(base_records)
    non_null = sum(1 for r in merged if r.get("enhanced_description") is not None)

    print("Merge complete")
    print(f"Base records: {total}")
    print(f"Matched enhanced descriptions: {matched}")
    print(f"Missing enhanced descriptions: {missing}")
    print(f"Output records: {len(merged)}")
    print(f"Non-null enhanced_description in output: {non_null}")


if __name__ == "__main__":
    main()

