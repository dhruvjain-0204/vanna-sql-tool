"""
Generate enhanced LLM descriptions for Metabase queries that include purpose AND columns.

This script:
1. Loads Metabase queries from JSON file
2. Generates enhanced descriptions that include:
   - Purpose of the query (what it does)
   - Columns returned by the query
3. Saves enhanced descriptions to JSON file
"""

import json
import os
import re
from typing import List, Dict, Optional
from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore


def extract_columns_from_sql(sql: str) -> List[str]:
    """
    Extract column names from SQL SELECT statement.
    
    Args:
        sql: SQL query string
        
    Returns:
        List of column names/aliases
    """
    columns = []
    
    # Find the main SELECT statement (handle CTEs)
    sql_clean = sql
    if 'WITH' in sql.upper():
        # Find the main SELECT after all CTEs
        # Look for SELECT that comes after FROM/JOIN in CTEs
        parts = re.split(r'\)\s*SELECT\s+', sql, flags=re.IGNORECASE | re.DOTALL)
        if len(parts) > 1:
            sql_clean = 'SELECT ' + parts[-1]
        else:
            # Fallback: find SELECT after last closing parenthesis
            last_paren = sql.rfind(')')
            if last_paren > 0:
                sql_clean = sql[last_paren + 1:]
    
    # Extract SELECT clause - look for SELECT ... FROM pattern
    select_match = re.search(r'SELECT\s+(.*?)\s+FROM', sql_clean, re.IGNORECASE | re.DOTALL)
    if not select_match:
        # Try without FROM clause (might end with semicolon or nothing)
        select_match = re.search(r'SELECT\s+(.*?)(?:;|$)', sql_clean, re.IGNORECASE | re.DOTALL)
    
    if select_match:
        select_clause = select_match.group(1).strip()
        
        # Remove comments
        select_clause = re.sub(r'--.*?$', '', select_clause, flags=re.MULTILINE)
        
        # Split by comma, handling nested parentheses and CASE statements
        parts = []
        current_part = ""
        paren_depth = 0
        in_case = False
        case_depth = 0
        
        i = 0
        while i < len(select_clause):
            char = select_clause[i]
            
            # Track CASE statement depth
            if i < len(select_clause) - 4:
                case_check = select_clause[i:i+4].upper()
                if case_check == 'CASE':
                    in_case = True
                    case_depth = paren_depth
                elif case_check == 'END' and in_case and paren_depth == case_depth:
                    in_case = False
            
            if char == '(':
                paren_depth += 1
                current_part += char
            elif char == ')':
                paren_depth -= 1
                current_part += char
            elif char == ',' and paren_depth == 0:
                parts.append(current_part.strip())
                current_part = ""
            else:
                current_part += char
            
            i += 1
        
        if current_part.strip():
            parts.append(current_part.strip())
        
        # Extract column names/aliases
        for part in parts:
            part = part.strip()
            if not part or part.startswith('--'):
                continue
            
            # Remove leading/trailing whitespace
            part = part.strip()
            
            # Check for AS alias (most common pattern)
            # Handle: "expression AS column_name" or "expression AS 'column_name'"
            as_patterns = [
                r'AS\s+["\']?(\w+)["\']?\s*$',  # AS column_name or AS 'column_name'
                r'AS\s+(\w+)',  # AS column_name (anywhere)
            ]
            
            found = False
            for pattern in as_patterns:
                as_match = re.search(pattern, part, re.IGNORECASE)
                if as_match:
                    alias = as_match.group(1)
                    if alias.upper() not in ['SELECT', 'FROM', 'WHERE', 'GROUP', 'ORDER', 'HAVING']:
                        columns.append(alias)
                        found = True
                        break
            
            if not found:
                # Check if it's a simple column reference: table.column or just column
                # Remove CASE statements first
                part_no_case = re.sub(r'CASE.*?END', '', part, flags=re.IGNORECASE | re.DOTALL)
                
                # Look for identifiers at the end (after any function calls)
                # Pattern: something AS alias or just alias
                identifiers = re.findall(r'\b([a-zA-Z_][a-zA-Z0-9_]*)\b', part_no_case)
                
                if identifiers:
                    # Take the last meaningful identifier (skip SQL keywords)
                    sql_keywords = {'SELECT', 'FROM', 'WHERE', 'GROUP', 'BY', 'ORDER', 'HAVING', 
                                   'CASE', 'WHEN', 'THEN', 'ELSE', 'END', 'AS', 'AND', 'OR', 'NOT',
                                   'IN', 'EXISTS', 'NULL', 'IS', 'LIKE', 'BETWEEN'}
                    
                    for ident in reversed(identifiers):
                        if ident.upper() not in sql_keywords and len(ident) > 1:
                            columns.append(ident)
                            found = True
                            break
    
    # Remove duplicates while preserving order
    seen = set()
    unique_columns = []
    for col in columns:
        if col.lower() not in seen:
            seen.add(col.lower())
            unique_columns.append(col)
    
    return unique_columns


def generate_enhanced_description(
    vector_store: PineconeVectorStore,
    title: str,
    sql: str
) -> str:
    """
    Generate enhanced description with purpose and columns.
    
    Args:
        vector_store: PineconeVectorStore instance
        title: Metabase query title
        sql: SQL query string
        
    Returns:
        Enhanced description string
    """
    if not vector_store.anthropic_client:
        raise RuntimeError("Anthropic client not available. Please set ANTHROPIC_API_KEY.")
    
    # Extract columns from SQL
    columns = extract_columns_from_sql(sql)
    
    # Truncate SQL if too long (keep first 2000 chars for better context)
    sql_preview = sql[:2000] + "..." if len(sql) > 2000 else sql
    
    # Build prompt
    columns_text = ""
    if columns:
        columns_text = "\n\nColumns returned:\n" + "\n".join(f"- {col}" for col in columns[:30])  # Limit to 30 columns
        if len(columns) > 30:
            columns_text += f"\n... and {len(columns) - 30} more columns"
    
    prompt = f"""Given this Metabase query title and SQL, generate an enhanced description that includes:
1. The purpose of the query (what it does and when to use it)
2. The columns/fields returned by the query

Title: {title}

SQL:
{sql_preview}
{columns_text}

Generate a description in the following format:

[Purpose section]: Explain what this query does, when someone would use it, and what problem it solves. Use natural language that matches how users would ask questions. Start with phrases like "Use this when someone asks about..." or "This query helps track..." or "Use this to find..."

[Columns section]: List the key columns returned, explaining what each represents. Format as:
Columns returned:
- Column Name: Description of what this column represents
- Column Name: Description of what this column represents

Example format:
"Use this when someone asks about message content, conversation details, or customer interactions within a date range. This query retrieves all messages along with associated conversation metadata including agent assignments, contact information, and inbox details.

Columns returned:
- created_at_content: Timestamp when the message was created
- user_id: Contact ID if message is from a contact
- agent_id: Agent ID if message is from an agent/user
- inbox_id: Inbox identifier
- template_id: Template ID if message used a template
- display_id: Conversation display ID (ticket ID)
- incoming_or_outcoming: Message direction (Incoming/Outgoing/Activity/etc.)
- contact_name: Name of the contact
- phone_number: Contact phone number
- email: Contact email address
- content: Message content/text
- sender_type: Type of sender (contact/user)"

Generate the description:"""

    try:
        response = vector_store.anthropic_client.messages.create(
            model="claude-sonnet-4-5",
            max_tokens=500,
            messages=[
                {"role": "user", "content": prompt}
            ]
        )
        description = response.content[0].text.strip()
        return description
    except Exception as e:
        raise RuntimeError(f"Failed to generate enhanced description: {str(e)}")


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


def generate_enhanced_descriptions(
    json_file: str,
    vector_store: PineconeVectorStore = None,
    batch_size: int = 10,
    start_index: int = 0,
    max_queries: int = None,
    output_file: str = None,
    specific_card_id: int = None
):
    """
    Generate enhanced descriptions for Metabase queries.
    
    Args:
        json_file: Path to Metabase queries JSON file
        vector_store: Optional PineconeVectorStore instance
        batch_size: Number of queries to process in each batch
        start_index: Index to start from (for resuming)
        max_queries: Maximum number of queries to process (None for all)
        output_file: Optional output file path
        specific_card_id: If provided, only generate for this card_id
    """
    if vector_store is None:
        vector_store = PineconeVectorStore()
    
    print("=" * 60)
    print("Generating Enhanced LLM Descriptions (Purpose + Columns)")
    print("=" * 60)
    
    # Load queries
    print(f"\nLoading queries from: {json_file}")
    queries = load_metabase_queries(json_file)
    total_queries = len(queries)
    print(f"Loaded {total_queries} queries")
    
    # Filter by specific card_id if provided
    if specific_card_id:
        queries = [q for q in queries if q.get("card_id") == specific_card_id]
        if not queries:
            print(f"ERROR: No query found with card_id {specific_card_id}")
            return
        print(f"Filtered to 1 query (card_id: {specific_card_id})")
    
    # Apply limits
    if max_queries:
        queries = queries[:max_queries]
        total_queries = len(queries)
    
    queries = queries[start_index:]
    print(f"Processing {len(queries)} queries (starting from index {start_index})")
    
    # Determine output file
    if output_file is None:
        base_name = json_file.replace('.json', '')
        output_file = f"{base_name}_enhanced_descriptions.json"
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
    
    # Process queries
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
            
            # Generate enhanced description
            print(f"  [{i+1}/{total_queries}] Generating enhanced description for: {title[:50]}...")
            enhanced_description = generate_enhanced_description(vector_store, title, sql)
            
            # Extract columns for metadata
            columns = extract_columns_from_sql(sql)
            
            # Save description to list
            descriptions_data.append({
                "card_id": card_id,
                "title": title,
                "enhanced_description": enhanced_description,
                "columns": columns,
                "metabase_url": metabase_url,
                "location": location,
                "sql_preview": sql[:200] + "..." if len(sql) > 200 else sql
            })
            
            successful += 1
            
            # Batch processing delay
            if (i + 1) % batch_size == 0:
                # Save progress after each batch
                with open(output_file, 'w', encoding='utf-8') as f:
                    json.dump(descriptions_data, f, indent=2, ensure_ascii=False)
                print(f"    Batch complete. Progress saved. Waiting 2 seconds...")
                import time
                time.sleep(2)
                
        except Exception as e:
            print(f"  [{i+1}/{total_queries}] Failed: {str(e)}")
            import traceback
            traceback.print_exc()
            failed += 1
            continue
    
    # Final save
    if descriptions_data:
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(descriptions_data, f, indent=2, ensure_ascii=False)
        print(f"\nSaved {len(descriptions_data)} enhanced descriptions to: {output_file}")
    
    print("\n" + "=" * 60)
    print("Enhanced Description Generation Complete!")
    print("=" * 60)
    print(f"  Total queries: {total_queries}")
    print(f"  Successful: {successful}")
    print(f"  Failed: {failed}")
    print(f"  Skipped: {skipped}")
    print(f"  Total descriptions: {len(descriptions_data)}")


def main():
    """Main function."""
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Generate enhanced LLM descriptions (purpose + columns) for Metabase queries"
    )
    parser.add_argument(
        "--json-file",
        type=str,
        default="data/metabase_extracts/metabase_queries_20260305_224514.json",
        help="Path to Metabase queries JSON file"
    )
    parser.add_argument(
        "--output-file",
        type=str,
        default=None,
        help="Output file path (default: {json_file}_enhanced_descriptions.json)"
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
    parser.add_argument(
        "--card-id",
        type=int,
        default=None,
        help="Generate description for specific card_id only (for testing)"
    )
    
    args = parser.parse_args()
    
    # Validate JSON file exists
    if not os.path.exists(args.json_file):
        print(f"Error: JSON file not found: {args.json_file}")
        return
    
    # Generate enhanced descriptions
    generate_enhanced_descriptions(
        json_file=args.json_file,
        output_file=args.output_file,
        batch_size=args.batch_size,
        start_index=args.start_index,
        max_queries=args.max_queries,
        specific_card_id=args.card_id
    )


if __name__ == "__main__":
    main()
