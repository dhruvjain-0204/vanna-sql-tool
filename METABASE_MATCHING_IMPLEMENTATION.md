# Metabase Query Matching Implementation

## Overview

This feature enables automatic redirection to existing Metabase queries when a user's question matches an existing query in the Metabase extracts. The system uses LLM-generated descriptions for semantic matching with title fallback.

## Architecture

### Storage Structure in Pinecone

Each Metabase query is stored as **ONE vector** in Pinecone:

- **Vector ID**: `metabase_{card_id}`
- **Embedding**: Combined title + LLM description embedding
- **Metadata**:
  - `type`: "question_sql"
  - `question`: Original title
  - `sql`: SQL query
  - `llm_description`: LLM-generated description
  - `metabase_url`: URL to Metabase query
  - `card_id`: Metabase card ID
  - `location`: Collection/folder location
  - `source`: "metabase"
  - `timestamp`: Upload timestamp

### Matching Process

- **Single Match**: User query → Combined title + description embeddings
  - Threshold: 0.85 (configurable via `METABASE_LLM_MATCH_THRESHOLD`)
  - Returns match if similarity >= threshold
  - The combined embedding includes both title and description for better semantic matching

## Files Modified

### 1. `src/config.py`
- Added `METABASE_LLM_MATCH_THRESHOLD` (default: 0.85)
- Added `METABASE_TITLE_MATCH_THRESHOLD` (default: 0.80)

### 2. `src/pinecone_vector_store.py`
- Added `_generate_llm_description()`: Generates descriptive text using Anthropic Claude
- Updated `add_metabase_query()`: Stores single vector with combined title + description embedding
- Added `find_metabase_match()`: Single-stage matching against combined embeddings

### 3. `src/custom_tools.py`
- Updated `GenerateSqlTool.execute()`: Checks for Metabase match before SQL generation
- Returns redirect response with Metabase link if match found

### 4. `generate_metabase_descriptions.py`
- Generates LLM descriptions for Metabase queries
- Saves descriptions to `{json_file}_llm_descriptions.json` for verification
- Supports batching, resuming, and progress saving

### 5. `upload_metabase_queries.py`
- Uploads Metabase queries to Pinecone using pre-generated descriptions
- Combines title + description for single vector embedding
- Requires descriptions file from `generate_metabase_descriptions.py`

## Usage

### Step 1: Generate Descriptions (for verification)

```bash
# Generate descriptions for all queries
python generate_metabase_descriptions.py

# Test with first 10 queries
python generate_metabase_descriptions.py --max-queries 10

# Resume from index 100
python generate_metabase_descriptions.py --start-index 100

# Custom output file
python generate_metabase_descriptions.py --output-file custom_descriptions.json
```

**Review the descriptions file** (`{json_file}_llm_descriptions.json`) to verify quality before uploading.

### Step 2: Upload to Pinecone

```bash
# Upload all queries (uses default descriptions file)
python upload_metabase_queries.py

# Test with first 10 queries
python upload_metabase_queries.py --max-queries 10

# Resume from index 100
python upload_metabase_queries.py --start-index 100

# Use custom descriptions file
python upload_metabase_queries.py --descriptions-file custom_descriptions.json
```

### Configuration

Add to `.env` (optional, defaults are fine):
```bash
METABASE_LLM_MATCH_THRESHOLD=0.85
```

Note: `METABASE_TITLE_MATCH_THRESHOLD` is no longer used since we use a single combined vector.

## Output Files

### LLM Descriptions File
When uploading, descriptions are saved to:
- `{original_json_file}_llm_descriptions.json`

Format:
```json
[
  {
    "card_id": 3129,
    "title": "A/B Sales Agent ( Order ID )",
    "llm_description": "This query shows A/B test results...",
    "metabase_url": "https://metabase.limechat.ai/question/3129",
    "location": "",
    "sql_preview": "WITH date_params AS..."
  }
]
```

## Flow Diagram

```
User Query
    ↓
Generate SQL Tool
    ↓
Check Metabase Match (combined title + description)
    └─→ Similarity >= 0.85?
        └─→ YES → Return Metabase Link
            └─→ NO → Generate New SQL
```

## Benefits

1. **Avoids Duplicate Work**: Redirects users to existing queries
2. **Better User Experience**: Direct links to Metabase dashboards
3. **Semantic Matching**: Combined title + description embeddings match natural language queries
4. **Simplified Architecture**: Single vector per query (more efficient)
5. **Audit Trail**: Descriptions saved for review and improvement
6. **Verification Step**: Descriptions generated separately for review before upload

## Notes

- Each query requires 1 LLM API call for description generation (during Step 1)
- Descriptions are saved to JSON file for verification before upload
- Combined title + description provides better semantic matching than title alone
- Single vector per query reduces storage and simplifies matching
- Matching is done at query time (no additional cost)
