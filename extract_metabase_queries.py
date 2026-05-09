"""
Extract native SQL queries from Metabase and prepare them for upload to Vanna tool.

This script:
1. Authenticates with Metabase API using credentials from metabase_config.py
2. Fetches all cards/questions from Metabase
3. Extracts SQL queries from native queries only
4. Builds folder hierarchy path for each query
5. Saves question-SQL pairs with location to JSON/CSV files
"""

import requests
import json
import csv
import os
from typing import List, Dict, Optional
from datetime import datetime
from pathlib import Path

# Import configuration
try:
    from metabase_config import METABASE_URL, METABASE_EMAIL, METABASE_SESSION_COOKIE
except ImportError:
    print("Error: metabase_config.py not found. Please create it with your credentials.")
    exit(1)


class MetabaseExtractor:
    """Extract native SQL queries from Metabase API."""
    
    def __init__(self, metabase_url: str, email: str, session_cookie: str):
        """
        Initialize Metabase extractor.
        
        Args:
            metabase_url: Base URL of Metabase instance (e.g., https://metabase.yourcompany.com)
            email: Admin email (for reference/logging)
            session_cookie: Metabase session cookie value (extract from browser)
        """
        # Remove trailing slash if present
        self.base_url = metabase_url.rstrip('/')
        self.api_url = f"{self.base_url}/api"
        self.email = email
        self.session_cookie = session_cookie
        self.session = requests.Session()
        self.collections_cache: Dict[int, Dict] = {}  # Cache for collection details
    
    def authenticate(self) -> bool:
        """
        Authenticate with Metabase using session cookie.
        
        Returns:
            True if authentication successful, False otherwise
        """
        try:
            # Use session cookie authentication
            # Set the cookie in the session
            self.session.cookies.set('metabase.SESSION', self.session_cookie, domain='metabase.limechat.ai')
            
            # Also set it in headers as a fallback
            self.session.headers.update({
                'Cookie': f'metabase.SESSION={self.session_cookie}'
            })
            
            # Test authentication by making a simple API call to get current user
            test_url = f"{self.api_url}/user/current"
            response = self.session.get(test_url)
            response.raise_for_status()
            
            user_data = response.json()
            user_email = user_data.get('email', self.email)
            print(f"[OK] Successfully authenticated as {user_email}")
            return True
                
        except requests.exceptions.RequestException as e:
            print(f"[ERROR] Authentication failed: {str(e)}")
            if hasattr(e, 'response') and e.response is not None:
                print(f"  Status code: {e.response.status_code}")
                try:
                    error_data = e.response.json()
                    print(f"  Error details: {error_data}")
                except:
                    print(f"  Response text: {e.response.text[:200]}")
            return False
    
    def get_all_collections(self) -> Dict[int, Dict]:
        """
        Fetch all collections (folders) from Metabase and cache them.
        
        Returns:
            Dictionary mapping collection_id to collection details
        """
        try:
            collections_url = f"{self.api_url}/collection"
            response = self.session.get(collections_url)
            response.raise_for_status()
            
            collections = response.json()
            
            # Build cache: collection_id -> collection details
            for collection in collections:
                collection_id = collection.get("id")
                if collection_id:
                    self.collections_cache[collection_id] = collection
            
            print(f"[OK] Loaded {len(self.collections_cache)} collections")
            return self.collections_cache
            
        except requests.exceptions.RequestException as e:
            print(f"[ERROR] Failed to fetch collections: {str(e)}")
            return {}
    
    def get_collection_path(self, collection_id: Optional[int]) -> str:
        """
        Build the full folder path for a collection.
        
        Args:
            collection_id: ID of the collection (None for root)
            
        Returns:
            Folder path as string (e.g., "CRM > Agent")
            Returns empty string if collection_id is None (root)
        """
        if collection_id is None:
            return ""
        
        path_parts = []
        current_id = collection_id
        visited = set()  # Prevent infinite loops
        
        # Build path by traversing up the parent chain
        while current_id and current_id not in visited:
            visited.add(current_id)
            
            # Check if we need to fetch full collection details
            # The list endpoint might not include parent_id, so fetch individual collection if missing
            needs_fetch = (
                current_id not in self.collections_cache or 
                "parent_id" not in self.collections_cache[current_id]
            )
            
            if needs_fetch:
                try:
                    collection_url = f"{self.api_url}/collection/{current_id}"
                    response = self.session.get(collection_url)
                    response.raise_for_status()
                    coll = response.json()
                    self.collections_cache[current_id] = coll
                except Exception as e:
                    # If we can't fetch, break to avoid infinite loop
                    break
            
            if current_id in self.collections_cache:
                coll = self.collections_cache[current_id]
                name = coll.get("name", f"Collection {current_id}")
                path_parts.insert(0, name)
                
                # Move to parent - ensure we get parent_id
                parent_id = coll.get("parent_id")
                
                # Stop if no parent (reached root)
                if parent_id is None:
                    break
                    
                current_id = parent_id
            else:
                break
        
        if not path_parts:
            return ""
        
        return " > ".join(path_parts)
    
    def get_all_cards(self) -> List[Dict]:
        """
        Fetch all cards/questions from Metabase.
        
        Returns:
            List of card dictionaries
        """
        try:
            cards_url = f"{self.api_url}/card"
            all_cards = []
            
            # Metabase API supports pagination, but let's start with fetching all
            response = self.session.get(cards_url)
            response.raise_for_status()
            
            cards = response.json()
            
            if isinstance(cards, list):
                all_cards = cards
            else:
                # If response is paginated
                all_cards = cards.get("data", [])
            
            print(f"[OK] Found {len(all_cards)} cards/questions")
            return all_cards
            
        except requests.exceptions.RequestException as e:
            print(f"[ERROR] Failed to fetch cards: {str(e)}")
            return []
    
    def extract_sql_from_card(self, card: Dict) -> Optional[str]:
        """
        Extract SQL query from a card (only for native queries).
        
        Args:
            card: Card dictionary from Metabase API
            
        Returns:
            SQL query string or None if not a native query
        """
        # Check if it's a native query
        dataset_query = card.get("dataset_query", {})
        query_type = dataset_query.get("type")
        
        if query_type == "native":
            native_query = dataset_query.get("native", {})
            sql = native_query.get("query", "")
            return sql.strip() if sql else None
        
        # Not a native query (structured/GUI builder query)
        return None
    
    def extract_question_sql_pairs(self, cards: List[Dict]) -> List[Dict]:
        """
        Extract question-SQL pairs from cards (native queries only).
        
        Args:
            cards: List of card dictionaries
            
        Returns:
            List of dictionaries with 'question', 'sql', 'location', and metadata
        """
        pairs = []
        native_count = 0
        structured_count = 0
        
        for idx, card in enumerate(cards, 1):
            card_id = card.get("id")
            card_name = card.get("name", f"Untitled Question {card_id}")
            collection_id = card.get("collection_id")
            
            # Get SQL from card (only for native queries)
            sql = self.extract_sql_from_card(card)
            
            # Track query types
            dataset_query = card.get("dataset_query", {})
            query_type = dataset_query.get("type", "unknown")
            
            if query_type == "native":
                native_count += 1
            elif query_type == "query":
                structured_count += 1
            
            # Only include cards with SQL queries (native queries)
            if sql:
                # Get folder path
                location = self.get_collection_path(collection_id)
                
                # Build Metabase URL for this query
                metabase_url = f"{self.base_url}/question/{card_id}"
                
                # Handle creator field which might be None
                creator_info = card.get("creator")
                creator_name = ""
                if creator_info and isinstance(creator_info, dict):
                    creator_name = creator_info.get("common_name", "")
                
                pair = {
                    "question": card_name,
                    "sql": sql,
                    "location": location,
                    "metabase_url": metabase_url,
                    "card_id": card_id,
                    "description": card.get("description", ""),
                    "database_id": card.get("database_id"),
                    "collection_id": collection_id,
                    "created_at": card.get("created_at"),
                    "updated_at": card.get("updated_at"),
                    "creator": creator_name,
                }
                pairs.append(pair)
                print(f"  [{idx}/{len(cards)}] [OK] Extracted: {card_name[:50]}...")
            else:
                print(f"  [{idx}/{len(cards)}] [SKIP] Skipped ({query_type}): {card_name[:50]}...")
        
        print(f"\n  Summary:")
        print(f"    Native queries extracted: {len(pairs)}")
        print(f"    Structured queries skipped: {structured_count}")
        print(f"    Other/Unknown skipped: {len(cards) - native_count - structured_count}")
        
        return pairs
    
    def save_to_json(self, pairs: List[Dict], output_file: str):
        """
        Save question-SQL pairs to JSON file.
        
        Args:
            pairs: List of question-SQL pair dictionaries
            output_file: Path to output JSON file
        """
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(pairs, f, indent=2, ensure_ascii=False)
        
        print(f"[OK] Saved {len(pairs)} pairs to {output_file}")
    
    def save_to_csv(self, pairs: List[Dict], output_file: str):
        """
        Save question-SQL pairs to CSV file.
        
        Args:
            pairs: List of question-SQL pair dictionaries
            output_file: Path to output CSV file
        """
        output_path = Path(output_file)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        
        if not pairs:
            print("No pairs to save")
            return
        
        # Flatten metadata for CSV
        csv_rows = []
        for pair in pairs:
            row = {
                "question": pair["question"],
                "sql": pair["sql"],
                "location": pair["location"],
                "metabase_url": pair.get("metabase_url", ""),
                "card_id": pair.get("card_id", ""),
                "description": pair.get("description", ""),
                "database_id": pair.get("database_id", ""),
                "creator": pair.get("creator", ""),
                "created_at": pair.get("created_at", ""),
            }
            csv_rows.append(row)
        
        with open(output_path, 'w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=csv_rows[0].keys())
            writer.writeheader()
            writer.writerows(csv_rows)
        
        print(f"[OK] Saved {len(pairs)} pairs to {output_file}")
    
    def extract_all(self, output_dir: str = "data/metabase_extracts") -> List[Dict]:
        """
        Extract all native SQL queries from Metabase.
        
        Args:
            output_dir: Directory to save output files
            
        Returns:
            List of question-SQL pair dictionaries
        """
        print("=" * 60)
        print("Metabase Query Extraction")
        print("=" * 60)
        
        # Validate credentials
        if not self.base_url or not self.email or not self.session_cookie:
            print("[ERROR] Missing Metabase credentials in metabase_config.py")
            print("  Please fill in METABASE_URL, METABASE_EMAIL, and METABASE_SESSION_COOKIE")
            return []
        
        # Authenticate
        print("\n1. Authenticating with Metabase...")
        if not self.authenticate():
            return []
        
        # Load collections first (needed for building paths)
        print("\n2. Loading collections (folders)...")
        self.get_all_collections()
        
        # Get all cards
        print("\n3. Fetching all cards/questions...")
        cards = self.get_all_cards()
        if not cards:
            print("No cards found")
            return []
        
        # Extract question-SQL pairs
        print("\n4. Extracting SQL queries from native queries...")
        pairs = self.extract_question_sql_pairs(cards)
        
        if not pairs:
            print("\n[ERROR] No native SQL queries found in cards")
            return []
        
        # Save to files
        print(f"\n5. Saving extracted queries...")
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        json_file = output_path / f"metabase_queries_{timestamp}.json"
        csv_file = output_path / f"metabase_queries_{timestamp}.csv"
        
        self.save_to_json(pairs, json_file)
        self.save_to_csv(pairs, csv_file)
        
        print("\n" + "=" * 60)
        print("[SUCCESS] Extraction complete!")
        print("=" * 60)
        print(f"  Total cards processed: {len(cards)}")
        print(f"  Native SQL queries extracted: {len(pairs)}")
        print(f"  Output files:")
        print(f"    - {json_file}")
        print(f"    - {csv_file}")
        print("\nNext steps:")
        print("  1. Review the extracted queries in the output files")
        print("  2. Use an upload script to add them to Vanna tool")
        
        return pairs


def main():
    """Main function to run the extraction."""
    # Load configuration
    if not METABASE_URL or not METABASE_EMAIL or not METABASE_SESSION_COOKIE:
        print("Error: Please configure Metabase credentials in metabase_config.py")
        print("\nExample configuration:")
        print("  METABASE_URL = 'https://metabase.yourcompany.com'")
        print("  METABASE_EMAIL = 'your.email@company.com'")
        print("  METABASE_SESSION_COOKIE = 'your_session_cookie_here'")
        print("\nTo get your session cookie:")
        print("  1. Log in to Metabase in your browser")
        print("  2. Open DevTools (F12)")
        print("  3. Go to Application/Storage tab > Cookies > metabase.limechat.ai")
        print("  4. Copy the value of 'metabase.SESSION' cookie")
        return
    
    # Create extractor and run extraction
    extractor = MetabaseExtractor(
        metabase_url=METABASE_URL,
        email=METABASE_EMAIL,
        session_cookie=METABASE_SESSION_COOKIE
    )
    
    # Extract all native SQL queries
    pairs = extractor.extract_all(
        output_dir="data/metabase_extracts"
    )
    
    if pairs:
        print(f"\n[SUCCESS] Successfully extracted {len(pairs)} question-SQL pairs")


if __name__ == "__main__":
    main()
