"""
Upload Metabase queries to Pinecone with combined title + description embeddings.

This script:
1. Loads Metabase queries and their LLM descriptions from JSON files
2. Combines title + description for embedding
3. Uploads single vector per query to Pinecone with all metadata
"""

import json
import os
import time
from pathlib import Path
from typing import List, Dict, Optional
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


def load_descriptions(descriptions_file: str) -> Dict[int, Dict]:
    """
    Load LLM descriptions from file.
    
    Args:
        descriptions_file: Path to descriptions JSON file
        
    Returns:
        Dictionary mapping card_id to description data
    """
    if not os.path.exists(descriptions_file):
        return {}
    
    with open(descriptions_file, 'r', encoding='utf-8') as f:
        descriptions_list = json.load(f)
    
    # Convert to dict keyed by card_id
    return {item['card_id']: item for item in descriptions_list}


def upload_metabase_queries(
    json_file: str,
    descriptions_file: str,
    vector_store: PineconeVectorStore = None,
    batch_size: int = 50,
    start_index: int = 0,
    max_queries: int = None
):
    """
    Upload Metabase queries to Pinecone with combined title + description embeddings.
    
    Args:
        json_file: Path to Metabase queries JSON file
        descriptions_file: Path to LLM descriptions JSON file
        vector_store: Optional PineconeVectorStore instance
        batch_size: Number of queries to process in each batch
        start_index: Index to start from (for resuming)
        max_queries: Maximum number of queries to process (None for all)
    """
    if vector_store is None:
        vector_store = PineconeVectorStore()
    
    print("=" * 60)
    print("Uploading Metabase Queries to Pinecone")
    print("=" * 60)
    
    # Load queries
    print(f"\nLoading queries from: {json_file}")
    queries = load_metabase_queries(json_file)
    total_queries = len(queries)
    print(f"Loaded {total_queries} queries")
    
    # Load descriptions
    print(f"\nLoading descriptions from: {descriptions_file}")
    descriptions_dict = load_descriptions(descriptions_file)
    print(f"Loaded {len(descriptions_dict)} descriptions")
    
    if not descriptions_dict:
        print("ERROR: No descriptions found! Please run generate_metabase_descriptions.py first.")
        return
    
    # Apply limits
    if max_queries:
        queries = queries[:max_queries]
        total_queries = len(queries)
    
    queries = queries[start_index:]
    print(f"Processing {len(queries)} queries (starting from index {start_index})")
    
    # Process in batches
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
            
            # Get description
            description_data = descriptions_dict.get(card_id)
            if not description_data:
                print(f"  [{i+1}/{total_queries}] Skipping query (no description found for card_id {card_id})")
                skipped += 1
                continue
            
            llm_description = description_data.get("llm_description", "")
            if not llm_description:
                print(f"  [{i+1}/{total_queries}] Skipping query (empty description for card_id {card_id})")
                skipped += 1
                continue
            
            # Upload to Pinecone (combines title + description)
            print(f"  [{i+1}/{total_queries}] Uploading: {title[:50]}...")
            vector_store.add_metabase_query(
                title=title,
                sql=sql,
                metabase_url=metabase_url,
                card_id=card_id,
                location=location,
                llm_description=llm_description
            )
            successful += 1
            
            # Batch processing delay to avoid rate limits
            if (i + 1) % batch_size == 0:
                print(f"    Batch complete. Waiting 1 second...")
                time.sleep(1)
                
        except Exception as e:
            print(f"  [{i+1}/{total_queries}] Failed: {str(e)}")
            failed += 1
            continue
    
    print("\n" + "=" * 60)
    print("Upload Complete!")
    print("=" * 60)
    print(f"  Total queries: {total_queries}")
    print(f"  Successful: {successful}")
    print(f"  Failed: {failed}")
    print(f"  Skipped: {skipped}")
    print(f"\nQueries are now available for matching in Pinecone.")


def main():
    """Main function."""
    import argparse
    
    parser = argparse.ArgumentParser(description="Upload Metabase queries to Pinecone")
    parser.add_argument(
        "--json-file",
        type=str,
        default="data/metabase_extracts/metabase_queries_20260305_224624.json",
        help="Path to Metabase queries JSON file"
    )
    parser.add_argument(
        "--descriptions-file",
        type=str,
        default=None,
        help="Path to LLM descriptions JSON file (default: {json_file}_llm_descriptions.json)"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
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
    
    # Auto-determine descriptions file if not provided
    if args.descriptions_file is None:
        args.descriptions_file = args.json_file.replace('.json', '_llm_descriptions.json')
    
    # Validate descriptions file exists
    if not os.path.exists(args.descriptions_file):
        print(f"Error: Descriptions file not found: {args.descriptions_file}")
        print("Please run generate_metabase_descriptions.py first to generate descriptions.")
        return
    
    # Upload queries
    upload_metabase_queries(
        json_file=args.json_file,
        descriptions_file=args.descriptions_file,
        batch_size=args.batch_size,
        start_index=args.start_index,
        max_queries=args.max_queries
    )


if __name__ == "__main__":
    main()
