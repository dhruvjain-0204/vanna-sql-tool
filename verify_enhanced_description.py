"""
Verify that the enhanced description was uploaded successfully to Pinecone.
"""

from src.pinecone_vector_store import PineconeVectorStore
import json


def verify_enhanced_description(card_id: int = 2902):
    """
    Verify the enhanced description is in Pinecone.
    
    Args:
        card_id: Metabase card ID to verify
    """
    vector_store = PineconeVectorStore()
    
    print("=" * 60)
    print(f"Verifying Enhanced Description for Card ID: {card_id}")
    print("=" * 60)
    
    # Query for the vector by card_id filter
    doc_id = f"metabase_{card_id}"
    
    print(f"\nQuerying for vector: {doc_id}")
    
    try:
        # Use query with filter to find the vector
        query_params = {
            "vector": [0.0] * 1536,  # Dummy vector (we're filtering by metadata)
            "top_k": 1,
            "filter": {
                "type": {"$eq": "question_sql"},
                "source": {"$eq": "metabase"},
                "card_id": {"$eq": card_id}
            },
            "include_metadata": True
        }
        if vector_store.namespace:
            query_params["namespace"] = vector_store.namespace
        
        results = vector_store.index.query(**query_params)
        
        if results.matches and len(results.matches) > 0:
            match = results.matches[0]
            metadata = match.metadata
            vector_id = match.id
            
            print(f"\n[SUCCESS] Vector found in Pinecone!")
            print("-" * 60)
            print(f"Vector ID: {vector_id}")
            print(f"Title: {metadata.get('question', 'N/A')}")
            print(f"Card ID: {metadata.get('card_id', 'N/A')}")
            print(f"Location: {metadata.get('location', 'N/A')}")
            print(f"Metabase URL: {metadata.get('metabase_url', 'N/A')}")
            print(f"Source: {metadata.get('source', 'N/A')}")
            
            # Check for enhanced description
            llm_description = metadata.get('llm_description', '')
            enhanced_description = metadata.get('enhanced_description', '')
            columns = metadata.get('columns', [])
            
            print("\n" + "=" * 60)
            print("Description Check:")
            print("=" * 60)
            
            # Check llm_description first (this is what's used for embedding)
            if llm_description:
                print("[LLM DESCRIPTION FOUND] (used for embedding)")
                print(f"Length: {len(llm_description)} characters")
                print(f"\nPreview (first 500 chars):")
                print("-" * 60)
                print(llm_description[:500] + "..." if len(llm_description) > 500 else llm_description)
                
                # Check if it's the enhanced version
                if "Columns returned:" in llm_description or "Use this when someone asks" in llm_description:
                    print("\n[VERIFIED] This is an enhanced description with columns!")
                else:
                    print("\n[WARNING] This appears to be the old description format")
            
            if enhanced_description:
                print("\n[ENHANCED DESCRIPTION FOUND IN METADATA]")
                print(f"Length: {len(enhanced_description)} characters")
                if enhanced_description != llm_description:
                    print("[NOTE] Enhanced description differs from llm_description")
            
            if columns:
                print(f"\n[COLUMNS FOUND] {len(columns)} columns in metadata:")
                print(f"   {', '.join(columns[:10])}{'...' if len(columns) > 10 else ''}")
            else:
                print("\n[INFO] No columns list in metadata (may be in description text)")
            
            # Show full metadata keys
            print("\n" + "=" * 60)
            print("All Metadata Keys:")
            print("=" * 60)
            for key in sorted(metadata.keys()):
                value = metadata[key]
                if isinstance(value, str) and len(value) > 100:
                    print(f"  - {key}: {value[:100]}... ({len(value)} chars)")
                elif isinstance(value, list):
                    print(f"  - {key}: [{len(value)} items] {str(value)[:100]}")
                else:
                    print(f"  - {key}: {value}")
            
        else:
            print(f"\n[ERROR] Vector {doc_id} not found in Pinecone!")
            print("The vector may not have been uploaded or was deleted.")
            
    except Exception as e:
        print(f"\n[ERROR] Failed to fetch vector: {str(e)}")
        import traceback
        traceback.print_exc()


def compare_with_expected():
    """
    Compare the uploaded description with the expected enhanced description.
    """
    print("\n" + "=" * 60)
    print("Comparing with Expected Enhanced Description")
    print("=" * 60)
    
    # Load expected enhanced description
    try:
        with open("data/metabase_extracts/test_enhanced_description.json", 'r', encoding='utf-8') as f:
            expected_data = json.load(f)
        
        expected_desc = None
        for item in expected_data:
            if item.get("card_id") == 2902:
                expected_desc = item.get("enhanced_description", "")
                break
        
        if expected_desc:
            print(f"\nExpected description length: {len(expected_desc)} characters")
            print(f"Expected preview:")
            print("-" * 60)
            print(expected_desc[:500] + "..." if len(expected_desc) > 500 else expected_desc)
        else:
            print("\n[WARNING] Could not load expected description from file")
            
    except Exception as e:
        print(f"\n[WARNING] Could not load expected description: {str(e)}")


def main():
    """Main function."""
    verify_enhanced_description(card_id=2902)
    compare_with_expected()


if __name__ == "__main__":
    main()
