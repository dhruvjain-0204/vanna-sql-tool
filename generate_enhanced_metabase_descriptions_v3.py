"""
Generate enhanced descriptions for a sample of 3 Metabase queries using the
exact approved prompt contract:

  Paragraph 1 – technical fetch description (grain, filters, row shape)
  Paragraph 2 – "Use this when someone asks about..."
  Columns returned – bullet list

Usage (run from repo root):
    python generate_enhanced_metabase_descriptions_v3.py
    python generate_enhanced_metabase_descriptions_v3.py --card-ids 2902,2474,2774
    python generate_enhanced_metabase_descriptions_v3.py --max-queries 3
"""

import argparse
import json
import os
import re
from typing import Dict, List, Optional

import anthropic
from dotenv import load_dotenv

load_dotenv()

# ---------------------------------------------------------------------------
# Exact approved base prompt (verbatim – do not alter the instruction block)
# ---------------------------------------------------------------------------
BASE_PROMPT_TEMPLATE = """\
Given this Metabase query title and SQL (and an optional list of candidate output columns), generate an enhanced description that matches the exact formatting below.

Generate the description as:
First paragraph: 1-2 sentences that exactly/technically describe what this query fetches/returns (include the key filters/time window/grain implied by the SQL and describe the shape of each row).
Second paragraph: 1-2 sentences that start with "Use this when someone asks about..." describing when a user would ask for this query (natural-language intent).

Do NOT add headings, labels, or bullet points for the first two paragraphs. Just write the two paragraphs separated by a newline.

Then write:
Columns returned:
- Column Name: Description of what this column represents

---
Title: {title}

SQL:
{sql}
{columns_section}"""


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def extract_columns_from_sql(sql: str) -> List[str]:
    """Best-effort extraction of SELECT aliases from a SQL string."""
    sql_clean = sql
    if "WITH" in sql.upper():
        parts = re.split(r"\)\s*SELECT\s+", sql, flags=re.IGNORECASE | re.DOTALL)
        if len(parts) > 1:
            sql_clean = "SELECT " + parts[-1]
        else:
            last_paren = sql.rfind(")")
            if last_paren > 0:
                sql_clean = sql[last_paren + 1:]

    select_match = re.search(
        r"SELECT\s+(.*?)\s+FROM", sql_clean, re.IGNORECASE | re.DOTALL
    )
    if not select_match:
        select_match = re.search(
            r"SELECT\s+(.*?)(?:;|$)", sql_clean, re.IGNORECASE | re.DOTALL
        )

    if not select_match:
        return []

    select_clause = re.sub(r"--.*?$", "", select_match.group(1).strip(), flags=re.MULTILINE)

    parts: List[str] = []
    current_part = ""
    paren_depth = 0
    in_case = False
    case_depth = 0
    i = 0
    while i < len(select_clause):
        char = select_clause[i]
        if i < len(select_clause) - 4:
            case_check = select_clause[i: i + 4].upper()
            if case_check == "CASE":
                in_case = True
                case_depth = paren_depth
            elif case_check == "END " and in_case and paren_depth == case_depth:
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

    sql_keywords = {
        "SELECT", "FROM", "WHERE", "GROUP", "BY", "ORDER", "HAVING",
        "CASE", "WHEN", "THEN", "ELSE", "END", "AS", "AND", "OR",
        "NOT", "IN", "EXISTS", "NULL", "IS", "LIKE", "BETWEEN",
    }

    columns: List[str] = []
    for part in parts:
        part = part.strip()
        if not part or part.startswith("--"):
            continue
        found = False
        for pattern in [r"AS\s+[\"'`]?(\w+)[\"'`]?\s*$", r"AS\s+(\w+)"]:
            m = re.search(pattern, part, re.IGNORECASE)
            if m:
                alias = m.group(1)
                if alias.upper() not in sql_keywords:
                    columns.append(alias)
                    found = True
                    break
        if not found:
            part_no_case = re.sub(r"CASE.*?END", "", part, flags=re.IGNORECASE | re.DOTALL)
            identifiers = re.findall(r"\b([a-zA-Z_][a-zA-Z0-9_]*)\b", part_no_case)
            for ident in reversed(identifiers):
                if ident.upper() not in sql_keywords and len(ident) > 1:
                    columns.append(ident)
                    break

    seen: set = set()
    unique: List[str] = []
    for col in columns:
        if col.lower() not in seen:
            seen.add(col.lower())
            unique.append(col)
    return unique


def build_prompt(title: str, sql: str) -> str:
    sql_preview = sql[:2000] + "\n...(truncated)" if len(sql) > 2000 else sql
    columns = extract_columns_from_sql(sql)

    columns_section = ""
    if columns:
        col_lines = "\n".join(f"- {c}" for c in columns[:30])
        columns_section = f"\nCandidate columns (from SQL SELECT):\n{col_lines}\n"
        if len(columns) > 30:
            columns_section += f"... and {len(columns) - 30} more\n"

    return BASE_PROMPT_TEMPLATE.format(
        title=title,
        sql=sql_preview,
        columns_section=columns_section,
    )


def call_claude(client: anthropic.Anthropic, prompt: str) -> str:
    response = client.messages.create(
        model="claude-opus-4-5",
        max_tokens=800,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text.strip()


def load_queries(json_file: str) -> List[Dict]:
    with open(json_file, "r", encoding="utf-8") as f:
        return json.load(f)


# ---------------------------------------------------------------------------
# Main pipeline
# ---------------------------------------------------------------------------

def run(
    json_file: str,
    output_file: str,
    max_queries: Optional[int],
    card_ids: Optional[List[int]],
) -> None:
    api_key = os.getenv("ANTHROPIC_API_KEY", "")
    if not api_key:
        raise RuntimeError("ANTHROPIC_API_KEY not set. Check your .env file.")

    client = anthropic.Anthropic(api_key=api_key)

    print("=" * 60)
    print("Generating Enhanced Descriptions (v3)")
    print("=" * 60)

    queries = load_queries(json_file)

    if card_ids:
        id_set = set(card_ids)
        queries = [q for q in queries if q.get("card_id") in id_set]
    elif max_queries:
        queries = queries[:max_queries]

    print(f"Processing {len(queries)} queries → {output_file}\n")

    results: List[Dict] = []
    for i, query in enumerate(queries, start=1):
        title = query.get("question", "").strip()
        sql = query.get("sql", "").strip()
        card_id = query.get("card_id")

        if not title or not sql or card_id is None:
            print(f"  [{i}/{len(queries)}] Skipping card_id={card_id} (missing fields)")
            continue

        print(f'  [{i}/{len(queries)}] card_id={card_id}  "{title[:70]}"')
        prompt = build_prompt(title, sql)
        description = call_claude(client, prompt)

        results.append({
            "card_id": card_id,
            "title": title,
            "enhanced_description": description,
            "columns": extract_columns_from_sql(sql),
            "metabase_url": query.get("metabase_url", ""),
            "location": query.get("location", ""),
            "sql_preview": sql[:300] + "..." if len(sql) > 300 else sql,
        })
        print(f"         Done.\n")

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2, ensure_ascii=False)

    print(f"Saved {len(results)} descriptions → {output_file}")


def parse_card_ids(s: str) -> List[int]:
    return [int(p.strip()) for p in s.split(",") if p.strip()]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate enhanced Metabase descriptions (v3 prompt)"
    )
    parser.add_argument(
        "--json-file",
        default="data/metabase_extracts/metabase_queries_20260305_224514.json",
        help="Path to metabase queries JSON",
    )
    parser.add_argument(
        "--output-file",
        default=None,
        help="Output JSON path (default: auto-named _v3_sample.json)",
    )
    parser.add_argument(
        "--max-queries",
        type=int,
        default=None,
        help="Number of queries to process (default: all). Pass 3 for a sample run.",
    )
    parser.add_argument(
        "--card-ids",
        default=None,
        help="Comma-separated card_ids to process (overrides --max-queries)",
    )
    args = parser.parse_args()

    if not os.path.exists(args.json_file):
        raise FileNotFoundError(f"JSON file not found: {args.json_file}")

    output_file = args.output_file or args.json_file.replace(
        ".json", f"_enhanced_descriptions_v3_sample.json"
    )

    card_ids = parse_card_ids(args.card_ids) if args.card_ids else None

    run(
        json_file=args.json_file,
        output_file=output_file,
        max_queries=args.max_queries,
        card_ids=card_ids,
    )


if __name__ == "__main__":
    main()
