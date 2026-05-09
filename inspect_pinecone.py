"""Comprehensive Pinecone inspection script - works with API key only."""

import json
import os
import sys
import io
from collections import defaultdict
from typing import Dict, List, Optional
from pinecone import Pinecone
from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore

# Fix Windows console encoding issues
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')


def inspect_pinecone_index(
    api_key: Optional[str] = None,
    index_name: Optional[str] = None,
    namespace: Optional[str] = None,
    export_json: bool = False
):
    """
    Inspect Pinecone index contents using API key only.
    
    Args:
        api_key: Pinecone API key (uses Config if None)
        index_name: Index name (uses Config if None)
        namespace: Namespace (uses Config if None, empty string = default)
        export_json: If True, export results to JSON file
    """
    print("=" * 80)
    print("PINECONE INDEX INSPECTION")
    print("=" * 80)
    
    # Use provided values or fall back to Config
    api_key = api_key or Config.PINECONE_API_KEY
    index_name = index_name or Config.PINECONE_INDEX_NAME
    namespace = namespace if namespace is not None else Config.PINECONE_NAMESPACE
    
    if not api_key:
        raise ValueError("PINECONE_API_KEY is required")
    if not index_name:
        raise ValueError("PINECONE_INDEX_NAME is required")
    
    print(f"\n📌 Configuration:")
    print(f"   API Key: {api_key[:20]}...{api_key[-10:]}")
    print(f"   Index Name: {index_name}")
    print(f"   Namespace: '{namespace}' (default)" if not namespace else f"   Namespace: '{namespace}'")
    print(f"   Environment: {Config.PINECONE_ENVIRONMENT}")
    
    # Initialize Pinecone client
    pc = Pinecone(api_key=api_key)
    
    # List all indexes (in case you're not sure which one)
    print(f"\n📋 Available Indexes:")
    try:
        all_indexes = pc.list_indexes()
        for idx in all_indexes:
            marker = " ← USING THIS" if idx.name == index_name else ""
            print(f"   - {idx.name}{marker}")
    except Exception as e:
        print(f"   ⚠️  Could not list indexes: {e}")
    
    # Connect to index
    print(f"\n🔗 Connecting to index '{index_name}'...")
    try:
        index = pc.Index(index_name)
    except Exception as e:
        print(f"   ❌ Failed to connect: {e}")
        raise
    
    # Get index statistics
    print(f"\n📊 Index Statistics:")
    stats = index.describe_index_stats()
    print(f"   Total vectors: {stats.get('total_vector_count', 0):,}")
    print(f"   Dimension: {stats.get('dimension', 'N/A')}")
    print(f"   Index fullness: {stats.get('index_fullness', 0):.2%}")
    
    # Namespace breakdown
    namespaces = stats.get('namespaces', {})
    if namespaces:
        print(f"\n   Namespace Breakdown:")
        for ns_name, ns_stats in namespaces.items():
            ns_display = f"'{ns_name}'" if ns_name else "'<default>'"
            count = ns_stats.get('vector_count', 0)
            print(f"      {ns_display}: {count:,} vectors")
    
    # Initialize vector store for queries
    vs = PineconeVectorStore()
    
    # Query by type to get counts
    print(f"\n🔍 Analyzing Content by Type:")
    
    # Generate a dummy embedding for queries
    dummy_embedding = vs._generate_embedding("schema database table")
    
    query_params_base = {
        "vector": dummy_embedding,
        "top_k": 1000,  # Get up to 1000 results
        "include_metadata": True
    }
    if namespace:
        query_params_base["namespace"] = namespace
    
    type_counts = {}
    type_samples = defaultdict(list)
    
    # Query each type
    for vec_type in ["ddl", "documentation", "question_sql", "metabase_question", "lc_business_context"]:
        query_params = query_params_base.copy()
        query_params["filter"] = {"type": {"$eq": vec_type}}
        
        try:
            results = index.query(**query_params)
            type_counts[vec_type] = len(results.matches)
            
            # Store samples
            for match in results.matches[:5]:  # Keep top 5 samples
                type_samples[vec_type].append({
                    "id": match.id,
                    "score": match.score,
                    "metadata": match.metadata
                })
            
            print(f"   {vec_type}: {len(results.matches):,} vectors")
        except Exception as e:
            print(f"   {vec_type}: Error querying - {e}")
            type_counts[vec_type] = 0
    
    # Detailed breakdown for each type
    print(f"\n📝 Detailed Content Breakdown:")
    
    # DDL breakdown
    if type_counts.get("ddl", 0) > 0:
        print(f"\n   🔷 DDL Statements:")
        ddl_samples = type_samples.get("ddl", [])
        for i, sample in enumerate(ddl_samples[:3], 1):
            meta = sample["metadata"]
            table = meta.get("table_name", "N/A")
            db = meta.get("database", "N/A")
            ddl_preview = meta.get("ddl", "")[:100].replace("\n", " ")
            print(f"      [{i}] ID: {sample['id']}")
            print(f"          Table: {table}, Database: {db}")
            print(f"          Preview: {ddl_preview}...")
    
    # Documentation breakdown
    if type_counts.get("documentation", 0) > 0:
        print(f"\n   🔷 Documentation:")
        doc_samples = type_samples.get("documentation", [])
        
        # Group by source_type
        by_source = defaultdict(int)
        for sample in doc_samples:
            source = sample["metadata"].get("source_type", "unknown")
            by_source[source] += 1
        
        print(f"      Source types found:")
        for source, count in by_source.items():
            print(f"         - {source}: {count} samples")
        
        for i, sample in enumerate(doc_samples[:3], 1):
            meta = sample["metadata"]
            table = meta.get("table_name", "N/A")
            file_name = meta.get("file_name", "N/A")
            source_type = meta.get("source_type", "N/A")
            doc_preview = meta.get("documentation", "")[:100].replace("\n", " ")
            print(f"      [{i}] ID: {sample['id']}")
            print(f"          Table: {table}, File: {file_name}")
            print(f"          Source: {source_type}")
            print(f"          Preview: {doc_preview}...")
    
    # Question-SQL breakdown
    if type_counts.get("question_sql", 0) > 0:
        print(f"\n   🔷 Question-SQL Pairs:")
        qsql_samples = type_samples.get("question_sql", [])
        
        # Group by source
        by_source = defaultdict(int)
        for sample in qsql_samples:
            source = sample["metadata"].get("source", "unknown")
            by_source[source] += 1
        
        print(f"      Sources found:")
        for source, count in by_source.items():
            print(f"         - {source}: {count} samples")
        
        for i, sample in enumerate(qsql_samples[:3], 1):
            meta = sample["metadata"]
            question = meta.get("question", "N/A")
            source = meta.get("source", "N/A")
            sql_preview = meta.get("sql", "")[:100].replace("\n", " ")
            print(f"      [{i}] ID: {sample['id']}")
            print(f"          Question: {question[:80]}...")
            print(f"          Source: {source}")
            print(f"          SQL Preview: {sql_preview}...")
    
    # Metabase Question breakdown
    if type_counts.get("metabase_question", 0) > 0:
        print(f"\n   🔷 Metabase Questions:")
        mq_samples = type_samples.get("metabase_question", [])
        
        by_location = defaultdict(int)
        for sample in mq_samples:
            loc = sample["metadata"].get("location", "unknown")
            by_location[loc] += 1
        
        print(f"      Locations found:")
        for loc, count in by_location.items():
            print(f"         - {loc}: {count} samples")
        
        for i, sample in enumerate(mq_samples[:3], 1):
            meta = sample["metadata"]
            question = meta.get("question", "N/A")
            card_id = meta.get("card_id", "N/A")
            desc_preview = meta.get("enhanced_description", "")[:100].replace("\n", " ")
            print(f"      [{i}] ID: {sample['id']}")
            print(f"          Card ID: {card_id} | Question: {question[:80]}...")
            print(f"          Description: {desc_preview}...")

    # LC Business Context breakdown
    if type_counts.get("lc_business_context", 0) > 0:
        print(f"\n   🔷 LC Business Context:")
        lc_samples = type_samples.get("lc_business_context", [])

        by_subtype = defaultdict(int)
        for sample in lc_samples:
            subtype = sample["metadata"].get("subtype", "unknown")
            by_subtype[subtype] += 1

        print(f"      Subtypes found:")
        for subtype, count in by_subtype.items():
            print(f"         - {subtype}: {count} samples")

        for i, sample in enumerate(lc_samples[:3], 1):
            meta = sample["metadata"]
            client_id = meta.get("client_id", "N/A")
            client_name = meta.get("client_name", "N/A")
            subtype = meta.get("subtype", "N/A")
            context_preview = meta.get("business_context", "")[:100].replace("\n", " ")
            print(f"      [{i}] ID: {sample['id']}")
            print(f"          Client ID: {client_id} | Client Name: {client_name[:80]}...")
            print(f"          Subtype: {subtype}")
            print(f"          Context Preview: {context_preview}...")
    
    # Fetch all vector IDs (for complete inventory)
    print(f"\n📦 Fetching All Vector IDs...")
    try:
        # Use list_paginated to get all IDs
        all_ids = []
        # Note: Pinecone doesn't have a direct "list all IDs" API
        # We'll use query with a very broad filter
        query_params = query_params_base.copy()
        query_params["top_k"] = 10000  # Max allowed
        
        results = index.query(**query_params)
        all_ids = [match.id for match in results.matches]
        
        print(f"   Retrieved {len(all_ids):,} vector IDs")
        
        # Group IDs by prefix (ddl_, doc_, metabase_, etc.)
        id_prefixes = defaultdict(int)
        for vec_id in all_ids:
            prefix = vec_id.split("_")[0] if "_" in vec_id else "other"
            id_prefixes[prefix] += 1
        
        print(f"\n   Vector ID Prefixes:")
        for prefix, count in sorted(id_prefixes.items()):
            print(f"      {prefix}_*: {count:,} vectors")
            
    except Exception as e:
        print(f"   ⚠️  Could not fetch all IDs: {e}")
        all_ids = []
    
    # Export to JSON if requested
    if export_json:
        export_data = {
            "index_name": index_name,
            "namespace": namespace or "<default>",
            "stats": {
                "total_vectors": stats.get('total_vector_count', 0),
                "dimension": stats.get('dimension'),
                "namespaces": {k: v.get('vector_count', 0) for k, v in namespaces.items()}
            },
            "type_counts": type_counts,
            "samples": {
                k: [
                    {
                        "id": s["id"],
                        "score": s["score"],
                        "metadata": {k: v for k, v in s["metadata"].items() if k not in ["ddl", "documentation", "sql"]}  # Exclude large content
                    }
                    for s in v[:10]  # Top 10 samples
                ]
                for k, v in type_samples.items()
            },
            "vector_ids": all_ids[:1000]  # First 1000 IDs
        }
        
        export_file = f"pinecone_inspection_{index_name}_{namespace or 'default'}.json"
        with open(export_file, "w", encoding="utf-8") as f:
            json.dump(export_data, f, indent=2, ensure_ascii=False)
        print(f"\n💾 Exported inspection data to: {export_file}")
    
    print("\n" + "=" * 80)
    print("✅ Inspection Complete")
    print("=" * 80)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Inspect Pinecone index contents")
    parser.add_argument("--api-key", help="Pinecone API key (uses Config if not provided)")
    parser.add_argument("--index", help="Index name (uses Config if not provided)")
    parser.add_argument("--namespace", help="Namespace (uses Config if not provided)")
    parser.add_argument("--export-json", action="store_true", help="Export results to JSON file")
    
    args = parser.parse_args()
    
    try:
        inspect_pinecone_index(
            api_key=args.api_key,
            index_name=args.index,
            namespace=args.namespace,
            export_json=args.export_json
        )
    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
