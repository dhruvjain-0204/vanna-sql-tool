"""
Generate LLM descriptions for Metabase queries (for verification before upload).

This script:
1. Loads Metabase queries from JSON file
2. Generates LLM descriptions for each query
3. Saves descriptions to JSON file for review/verification
"""

import json
import os
import time
from pathlib import Path
from typing import List, Dict
from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore


def load_metabase_queries(json_file: str) -> List[Dict]:
    """
    Load Metabase queries from JSON file.
    
    Args:
        json_file: Path to Metabase queries JSON file
        
    Returns:
        List of query dictionaries
    """
    with open(json_file, 'r', encoding='utf-8') as f:
        queries = json.load(f)
    return queries


def generate_descriptions(
    json_file: str,
    vector_store: PineconeVectorStore = None,
    batch_size: int = 10,
    start_index: int = 0,
    max_queries: int = None,
    output_file: str = None
):
    """
    Generate LLM descriptions for Metabase queries.
    
    Args:
        json_file: Path to Metabase queries JSON file
        vector_store: Optional PineconeVectorStore instance
        batch_size: Number of queries to process in each batch
        start_index: Index to start from (for resuming)
        max_queries: Maximum number of queries to process (None for all)
        output_file: Optional output file path. If None, auto-generates from json_file
    """
    if vector_store is None:
        vector_store = PineconeVectorStore()
    
    print("=" * 60)
    print("Generating LLM Descriptions for Metabase Queries")
    print("=" * 60)
    
    # Load queries
    print(f"\nLoading queries from: {json_file}")
    queries = load_metabase_queries(json_file)
    total_queries = len(queries)
    print(f"Loaded {total_queries} queries")
    
    # Apply limits
    if max_queries:
        queries = queries[:max_queries]
        total_queries = len(queries)
    
    queries = queries[start_index:]
    print(f"Processing {len(queries)} queries (starting from index {start_index})")
    
    # Determine output file
    if output_file is None:
        output_file = json_file.replace('.json', '_llm_descriptions.json')
    print(f"Will save descriptions to: {output_file}")
    
    # Load existing descriptions if resuming
    existing_descriptions = {}
    if os.path.exists(output_file) and start_index > 0:
        try:
            with open(output_file, 'r', encoding='utf-8') as f:
                existing_data = json.load(f)
                existing_descriptions = {item['card_id']: item for item in existing_data}
            print(f"Loaded {len(existing_descriptions)} existing descriptions (resuming)")
        except Exception as e:
            print(f"Warning: Could not load existing descriptions: {e}")
    
    # Process in batches
    descriptions_data = list(existing_descriptions.values())
    successful = 0
    failed = 0
    skipped = 0
    
    for i, query in enumerate(queries, start=start_index):
        try:
            title = query.get("question", "")
            sql = query.get("sql", "")
            metabase_url = query.get("metabase_url", "")
            card_id = query.get("card_id")
            location = query.get("location", "")
            
            if not title or not sql or not metabase_url or not card_id:
                print(f"  [{i+1}/{total_queries}] Skipping query (missing required fields)")
                skipped += 1
                continue
            
            # Skip if already generated
            if card_id in existing_descriptions:
                print(f"  [{i+1}/{total_queries}] Skipping (already generated): {title[:50]}...")
                skipped += 1
                continue
            
            # Generate LLM description
            print(f"  [{i+1}/{total_queries}] Generating description for: {title[:50]}...")
            llm_description = vector_store._generate_llm_description(title, sql)
            
            # Save description to list
            descriptions_data.append({
                "card_id": card_id,
                "title": title,
                "llm_description": llm_description,
                "metabase_url": metabase_url,
                "location": location,
                "sql_preview": sql[:200] + "..." if len(sql) > 200 else sql
            })
            
            successful += 1
            
            # Batch processing delay to avoid rate limits
            if (i + 1) % batch_size == 0:
                # Save progress after each batch
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(descriptions_data, f, indent=2, ensure_ascii=False)
                print(f"    Batch complete. Progress saved. Waiting 2 seconds...")
                time.sleep(2)
                
        except Exception as e:
            print(f"  [{i+1}/{total_queries}] Failed: {str(e)}")
            failed += 1
            continue
    
    # Final save
    if descriptions_data:
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(descriptions_data, f, indent=2, ensure_ascii=False)
        print(f"\nSaved {len(descriptions_data)} descriptions to: {output_file}")
    
    print("\n" + "=" * 60)
    print("Description Generation Complete!")
    print("=" * 60)
    print(f"  Total queries: {total_queries}")
    print(f"  Successful: {successful}")
    print(f"  Failed: {failed}")
    print(f"  Skipped: {skipped}")
    print(f"  Total descriptions: {len(descriptions_data)}")
    print(f"\nReview the descriptions file before uploading to Pinecone.")


def main():
    """Main function."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate LLM descriptions for Metabase queries")
    parser.add_argument(
        "--json-file",
        type=str,
        default="data/metabase_extracts/metabase_queries_20260305_224624.json",
        help="Path to Metabase queries JSON file"
    )
    parser.add_argument(
        "--output-file",
        type=str,
        default=None,
        help="Output file path (default: {json_file}_llm_descriptions.json)"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=10,
        help="Number of queries to process per batch"
    )
    parser.add_argument(
        "--start-index",
        type=int,
        default=0,
        help="Index to start from (for resuming)"
    )
    parser.add_argument(
        "--max-queries",
        type=int,
        default=None,
        help="Maximum number of queries to process (for testing)"
    )
    
    args = parser.parse_args()
    
    # Validate JSON file exists
    if not os.path.exists(args.json_file):
        print(f"Error: JSON file not found: {args.json_file}")
        return
    
    # Generate descriptions
    generate_descriptions(
        json_file=args.json_file,
        output_file=args.output_file,
        batch_size=args.batch_size,
        start_index=args.start_index,
        max_queries=args.max_queries
    )


if __name__ == "__main__":
    main()
