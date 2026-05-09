"""
Generate enhanced LLM descriptions for Metabase queries that include:
- An exact/technical fetch statement (1-2 sentences)
- A natural-language "use this when..." statement (1-2 sentences)
- A "Columns returned" section with column descriptions

This is a variant of `generate_enhanced_metabase_descriptions.py` with a different
prompt/output contract for the purpose text.
"""

import argparse
import json
import os
import re
from typing import Dict, List, Optional

from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore


def extract_columns_from_sql(sql: str) -> List[str]:
    """
    Extract column names from SQL SELECT statement (best-effort).
    """
    columns: List[str] = []

    sql_clean = sql
    if "WITH" in sql.upper():
        parts = re.split(r"\)\s*SELECT\s+", sql, flags=re.IGNORECASE | re.DOTALL)
        if len(parts) > 1:
            sql_clean = "SELECT " + parts[-1]
        else:
            last_paren = sql.rfind(")")
            if last_paren > 0:
                sql_clean = sql[last_paren + 1 :]

    select_match = re.search(
        r"SELECT\s+(.*?)\s+FROM", sql_clean, re.IGNORECASE | re.DOTALL
    )
    if not select_match:
        select_match = re.search(
            r"SELECT\s+(.*?)(?:;|$)", sql_clean, re.IGNORECASE | re.DOTALL
        )

    if select_match:
        select_clause = select_match.group(1).strip()
        select_clause = re.sub(r"--.*?$", "", select_clause, flags=re.MULTILINE)

        parts: List[str] = []
        current_part = ""
        paren_depth = 0
        in_case = False
        case_depth = 0

        i = 0
        while i < len(select_clause):
            char = select_clause[i]

            # Track CASE statement depth so we don't split inside it.
            if i < len(select_clause) - 4:
                case_check = select_clause[i : i + 4].upper()
                if case_check == "CASE":
                    in_case = True
                    case_depth = paren_depth
                elif (
                    case_check == "END" and in_case and paren_depth == case_depth
                ):
                    in_case = False

            if char == "(":
                paren_depth += 1
                current_part += char
            elif char == ")":
                paren_depth -= 1
                current_part += char
            elif char == "," and paren_depth == 0:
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
            if not part or part.startswith("--"):
                continue

            part = part.strip()

            as_patterns = [
                r"AS\s+[\"']?(\w+)[\"']?\s*$",  # AS column_name or AS 'column_name'
                r"AS\s+(\w+)",  # AS column_name (anywhere)
            ]

            found = False
            for pattern in as_patterns:
                as_match = re.search(pattern, part, re.IGNORECASE)
                if as_match:
                    alias = as_match.group(1)
                    if alias.upper() not in [
                        "SELECT",
                        "FROM",
                        "WHERE",
                        "GROUP",
                        "ORDER",
                        "HAVING",
                    ]:
                        columns.append(alias)
                        found = True
                        break

            if not found:
                # Remove CASE blocks then pick last identifier-ish token.
                part_no_case = re.sub(
                    r"CASE.*?END", "", part, flags=re.IGNORECASE | re.DOTALL
                )

                identifiers = re.findall(
                    r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", part_no_case
                )
                if identifiers:
                    sql_keywords = {
                        "SELECT",
                        "FROM",
                        "WHERE",
                        "GROUP",
                        "BY",
                        "ORDER",
                        "HAVING",
                        "CASE",
                        "WHEN",
                        "THEN",
                        "ELSE",
                        "END",
                        "AS",
                        "AND",
                        "OR",
                        "NOT",
                        "IN",
                        "EXISTS",
                        "NULL",
                        "IS",
                        "LIKE",
                        "BETWEEN",
                    }
                    for ident in reversed(identifiers):
                        if ident.upper() not in sql_keywords and len(ident) > 1:
                            columns.append(ident)
                            found = True
                            break

    # Remove duplicates while preserving order.
    seen = set()
    unique_columns: List[str] = []
    for col in columns:
        if col.lower() not in seen:
            seen.add(col.lower())
            unique_columns.append(col)

    return unique_columns


def generate_enhanced_description(
    vector_store: PineconeVectorStore,
    title: str,
    sql: str,
) -> str:
    if not vector_store.anthropic_client:
        raise RuntimeError(
            "Anthropic client not available. Please set ANTHROPIC_API_KEY."
        )

    columns = extract_columns_from_sql(sql)

    # Keep SQL short enough for context.
    sql_preview = sql[:2000] + "..." if len(sql) > 2000 else sql

    columns_text = ""
    if columns:
        columns_text = (
            "\n\nColumns returned:\n"
            + "\n".join(f"- {col}" for col in columns[:30])
        )
        if len(columns) > 30:
            columns_text += f"\n... and {len(columns) - 30} more columns"

    prompt = f"""Given this Metabase query title and SQL, generate an enhanced description that includes:
Title: {title}

SQL:
{sql_preview}
{columns_text}

Generate the description as:
First paragraph: 1-2 sentences that exactly/technically describe what this query fetches/returns (include the key filters/time window/grain implied by the SQL and mention the returned columns at a high level).
Second paragraph: 1-2 sentences that start with "Use this when someone asks about..." describing when a user would ask for this query (natural-language intent).

Do NOT add headings, labels, or bullet points for the first two paragraphs. Just write the two paragraphs separated by a newline.

Then write:
Columns returned:
- Column Name: Description of what this column represents

Example:
This query fetches message-level rows for a given account within a date range by joining messages to conversation metadata, producing sender/contact/inbox/template fields alongside message content.
Use this when someone asks about message content or conversation history for a specific account and time window so you can analyze customer communications.

Columns returned:
- created_at_content: Timestamp when the message was created
- user_id: Contact ID if the sender is a contact
- agent_id: Agent/user ID if the sender is an agent
"""

    response = vector_store.anthropic_client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=700,
        messages=[{"role": "user", "content": prompt}],
    )
    description = response.content[0].text.strip()
    return description


def load_metabase_queries(json_file: str) -> List[Dict]:
    with open(json_file, "r", encoding="utf-8") as f:
        return json.load(f)


def generate_enhanced_descriptions(
    json_file: str,
    vector_store: Optional[PineconeVectorStore] = None,
    batch_size: int = 10,
    start_index: int = 0,
    max_queries: Optional[int] = None,
    output_file: Optional[str] = None,
    specific_card_ids: Optional[List[int]] = None,
) -> None:
    if vector_store is None:
        vector_store = PineconeVectorStore()

    print("=" * 60)
    print("Generating Enhanced LLM Descriptions (v2: exact+nL purpose + columns)")
    print("=" * 60)

    queries = load_metabase_queries(json_file)
    if specific_card_ids:
        specific_set = set(specific_card_ids)
        queries = [q for q in queries if q.get("card_id") in specific_set]

    total_queries = len(queries)
    if max_queries:
        queries = queries[:max_queries]
        total_queries = len(queries)

    queries = queries[start_index:]

    if output_file is None:
        base_name = json_file.replace(".json", "")
        output_file = f"{base_name}_enhanced_descriptions_v2.json"

    print(f"Will save descriptions to: {output_file}")
    print(f"Processing {len(queries)} queries")

    descriptions_data: List[Dict] = []
    for i, query in enumerate(queries, start=1):
        title = query.get("question", "")
        sql = query.get("sql", "")
        card_id = query.get("card_id")
        metabase_url = query.get("metabase_url", "")
        location = query.get("location", "")

        if not title or not sql or card_id is None:
            print(f"  [{i}/{total_queries}] Skipping (missing required fields)")
            continue

        print(f"  [{i}/{total_queries}] Generating for card_id={card_id} title='{title[:60]}...'")
        enhanced_description = generate_enhanced_description(vector_store, title, sql)
        columns = extract_columns_from_sql(sql)

        descriptions_data.append(
            {
                "card_id": card_id,
                "title": title,
                "enhanced_description": enhanced_description,
                "columns": columns,
                "metabase_url": metabase_url,
                "location": location,
                "sql_preview": sql[:200] + "..." if len(sql) > 200 else sql,
            }
        )

        if i % batch_size == 0:
            with open(output_file, "w", encoding="utf-8") as f:
                json.dump(descriptions_data, f, indent=2, ensure_ascii=False)

    # Final save
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(descriptions_data, f, indent=2, ensure_ascii=False)

    print(f"Saved {len(descriptions_data)} enhanced descriptions to: {output_file}")


def parse_card_ids(card_ids_str: str) -> List[int]:
    parts = [p.strip() for p in card_ids_str.split(",") if p.strip()]
    return [int(p) for p in parts]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate enhanced LLM descriptions (v2: exact+nL purpose + columns) for Metabase queries"
    )
    parser.add_argument(
        "--json-file",
        type=str,
        default="data/metabase_extracts/metabase_queries_20260305_224514.json",
        help="Path to Metabase queries JSON file",
    )
    parser.add_argument(
        "--output-file",
        type=str,
        default=None,
        help="Output file path (default: <json_file>_enhanced_descriptions_v2.json)",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=3,
        help="Number of queries to process per batch (for periodic saving)",
    )
    parser.add_argument(
        "--start-index",
        type=int,
        default=0,
        help="Index to start from (for resuming)",
    )
    parser.add_argument(
        "--max-queries",
        type=int,
        default=None,
        help="Maximum number of queries to process (for testing)",
    )
    parser.add_argument(
        "--card-ids",
        type=str,
        default=None,
        help="Comma-separated list of card_ids to generate (e.g. 2902,2474,2774)",
    )

    args = parser.parse_args()

    if not os.path.exists(args.json_file):
        raise FileNotFoundError(f"JSON file not found: {args.json_file}")

    specific_card_ids = parse_card_ids(args.card_ids) if args.card_ids else None

    generate_enhanced_descriptions(
        json_file=args.json_file,
        output_file=args.output_file,
        batch_size=args.batch_size,
        start_index=args.start_index,
        max_queries=args.max_queries,
        specific_card_ids=specific_card_ids,
        vector_store=None,
    )


if __name__ == "__main__":
    main()

