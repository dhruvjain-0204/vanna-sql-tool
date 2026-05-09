"""
Upload test enhanced description to Pinecone and test matching.

This script:
1. Deletes the old embedding for card_id 2902
2. Uploads the new enhanced description
3. Tests matching with sample user inputs
"""

import json
from src.pinecone_vector_store import PineconeVectorStore


def delete_vector_by_card_id(vector_store: PineconeVectorStore, card_id: int):
    """
    Delete a vector from Pinecone by card_id.
    
    Args:
        vector_store: PineconeVectorStore instance
        card_id: Metabase card ID
    """
    doc_id = f"metabase_{card_id}"
    
    print(f"Deleting old vector: {doc_id}")
    
    delete_params = {
        "ids": [doc_id]
    }
    if vector_store.namespace:
        delete_params["namespace"] = vector_store.namespace
    
    try:
        vector_store.index.delete(**delete_params)
        print(f"[SUCCESS] Successfully deleted vector: {doc_id}")
    except Exception as e:
        print(f"[WARNING] Could not delete vector (may not exist): {str(e)}")


def upload_enhanced_description(
    enhanced_desc_file: str,
    card_id: int,
    vector_store: PineconeVectorStore
):
    """
    Upload enhanced description to Pinecone.
    
    Args:
        enhanced_desc_file: Path to enhanced descriptions JSON file
        card_id: Card ID to upload
        vector_store: PineconeVectorStore instance
    """
    # Load enhanced description
    with open(enhanced_desc_file, 'r', encoding='utf-8') as f:
        descriptions = json.load(f)
    
    # Find the description for this card_id
    desc_data = None
    for desc in descriptions:
        if desc.get("card_id") == card_id:
            desc_data = desc
            break
    
    if not desc_data:
        raise ValueError(f"Enhanced description not found for card_id {card_id}")
    
    # Load original query to get SQL
    original_file = "data/metabase_extracts/metabase_queries_20260305_224514.json"
    with open(original_file, 'r', encoding='utf-8') as f:
        queries = json.load(f)
    
    query_data = None
    for query in queries:
        if query.get("card_id") == card_id:
            query_data = query
            break
    
    if not query_data:
        raise ValueError(f"Original query not found for card_id {card_id}")
    
    # Delete old vector first
    delete_vector_by_card_id(vector_store, card_id)
    
    # Upload new enhanced description
    print(f"\nUploading enhanced description for: {desc_data['title']}")
    
    # Use enhanced_description as llm_description (for embedding)
    # Also store it separately in metadata
    vector_store.add_metabase_query(
        title=desc_data['title'],
        sql=query_data['sql'],
        metabase_url=desc_data['metabase_url'],
        card_id=card_id,
        location=desc_data.get('location', ''),
        llm_description=desc_data['enhanced_description'],  # Use enhanced description for embedding
        enhanced_description=desc_data['enhanced_description'],  # Store in metadata too
        columns=desc_data.get('columns', [])
    )
    
    print(f"[SUCCESS] Successfully uploaded enhanced description for card_id {card_id}")


def test_matching(vector_store: PineconeVectorStore, test_queries: list):
    """
    Test matching with sample user inputs.
    
    Args:
        vector_store: PineconeVectorStore instance
        test_queries: List of test user queries
    """
    print("\n" + "=" * 60)
    print("Testing Matching with Sample User Inputs")
    print("=" * 60)
    
    for i, user_query in enumerate(test_queries, 1):
        print(f"\n[{i}] User Query: {user_query}")
        print("-" * 60)
        
        # Get embedding and query top 5 matches
        user_embedding = vector_store._generate_embedding(user_query)
        query_params = {
            "vector": user_embedding,
            "top_k": 5,
            "filter": {
                "type": {"$eq": "question_sql"},
                "source": {"$eq": "metabase"}
            },
            "include_metadata": True
        }
        if vector_store.namespace:
            query_params["namespace"] = vector_store.namespace
        
        results = vector_store.index.query(**query_params)
        
        if results.matches:
            print(f"Top 5 matches:")
            for j, match in enumerate(results.matches, 1):
                similarity = match.score
                question = match.metadata.get("question", "")
                card_id = match.metadata.get("card_id", "")
                is_target = "*** TARGET (2902) ***" if card_id == 2902 else ""
                print(f"   {j}. Similarity: {similarity:.3f} ({similarity*100:.1f}%) | Card ID: {card_id} | {question[:50]}... {is_target}")
            
            # Get the top match
            top_match = results.matches[0]
            from src.config import Config
            similarity_threshold = Config.METABASE_LLM_MATCH_THRESHOLD
            
            if top_match.score >= similarity_threshold:
                match = {
                    "question": top_match.metadata.get("question", ""),
                    "sql": top_match.metadata.get("sql", ""),
                    "metabase_url": top_match.metadata.get("metabase_url", ""),
                    "card_id": top_match.metadata.get("card_id"),
                    "location": top_match.metadata.get("location", ""),
                    "similarity": float(top_match.score)
                }
                print(f"\n[SELECTED MATCH]")
                print(f"   Title: {match['question']}")
                print(f"   Card ID: {match.get('card_id', 'N/A')}")
                print(f"   Similarity: {match['similarity']:.3f} ({match['similarity']*100:.1f}%)")
                print(f"   Location: {match.get('location', 'N/A')}")
                print(f"   Metabase URL: {match['metabase_url']}")
                if match.get('card_id') == 2902:
                    print(f"   *** CORRECT MATCH (card_id 2902) ***")
            else:
                print(f"\n[NO MATCH] Top match below threshold ({top_match.score:.3f} < {similarity_threshold})")
        else:
            print("[NO MATCH] No matches found")


def main():
    """Main function."""
    vector_store = PineconeVectorStore()
    
    # Upload enhanced description
    print("=" * 60)
    print("Uploading Enhanced Description to Pinecone")
    print("=" * 60)
    
    upload_enhanced_description(
        enhanced_desc_file="data/metabase_extracts/test_enhanced_description.json",
        card_id=2902,
        vector_store=vector_store
    )
    
    # Test with sample user inputs tailored for card_id 2902
    test_queries = [
        "Show me message content for conversations",
        "I need to see all messages with contact details and agent information",
        "Get me conversation history with phone numbers and email addresses",
        "Show me customer communication details including message timestamps",
        "I want to track messages with template IDs and display IDs",
        # More specific queries that should match card_id 2902
        "Show me messages with created_at_content, user_id, agent_id, inbox_id, template_id, display_id, contact_name, phone_number, email, content, and sender_type",
        "I need message content query that returns created_at_content, user_id, agent_id, inbox_id, template_id, display_id, contact_name, phone_number, email, content, sender_type columns",
        "Get me a query that shows message content with columns: created_at_content, user_id, agent_id, inbox_id, template_id, display_id, contact_name, phone_number, email, content, sender_type"
    ]
    
    test_matching(vector_store, test_queries)


if __name__ == "__main__":
    main()
