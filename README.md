# Vanna SQL Tool

Natural language to SQL tool using Vanna 2.0, Pinecone vector store, and ClickHouse database.

## Features

- **RAG-based SQL Generation**: Uses Pinecone vector store to retrieve relevant schema documentation, DDL statements, and Q-SQL pairs
- **Configurable RAG Context**: Choose RAG vector types with a comma-separated mode (DDL, documentation, question_sql)
- **Metabase Query Matching**: Automatically redirects to existing Metabase queries when user questions match (semantic matching with LLM descriptions)
- **Enhanced Documentation Support**: Loads and uses enhanced documentation files for better schema understanding
- **ClickHouse Integration**: Connect to ClickHouse database for query execution
- **Read-Only Enforcement**: Validates and blocks any write operations
- **Toggleable Execution**: Choose between SQL generation only or generation + execution (via API endpoint)
- **Conversation Logging**: Complete transcript logging with Pinecone retrieval details, tool calls, and metadata
- **Web UI**: Built-in FastAPI server with default Vanna web interface
- **Health Check & Debug Endpoints**: Monitor system status and debug conversations

## Setup

### Quick Setup (Recommended)

**Windows:**
```bash
setup.bat
```

**Linux/Mac:**
```bash
chmod +x setup.sh
./setup.sh
```

This will automatically:
- Create a virtual environment (`venv/`)
- Install all dependencies from `requirements.txt`
- Isolate your project dependencies from other Python projects

### Manual Setup

1. Create and activate virtual environment:

   **Windows:**
   ```bash
   python -m venv venv
   venv\Scripts\activate
   ```

   **Linux/Mac:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

2. Install dependencies:
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and fill in your credentials:
```bash
cp .env.example .env
```

3. Configure environment variables in `.env`:
   - **Required**:
     - `ANTHROPIC_API_KEY` - Anthropic API key
     - `PINECONE_API_KEY` - Pinecone API key
     - `PINECONE_INDEX_NAME` - Pinecone index name
     - `OPENAI_API_KEY` - OpenAI API key (for embeddings)
     - `CLICKHOUSE_HOST` - ClickHouse host
     - `CLICKHOUSE_USER` - ClickHouse username
     - `CLICKHOUSE_PASSWORD` - ClickHouse password
     - `CLICKHOUSE_DATABASE` - ClickHouse database name
   - **Optional**:
     - `EXECUTION_MODE` - Enable SQL execution (default: false)
    - `RAG_CONTEXT_MODE` - Comma-separated RAG vector types: ddl,documentation,question_sql,lc_business_context (default: ddl,documentation)
     - `METABASE_LLM_MATCH_THRESHOLD` - Metabase match threshold (default: 0.85)
     - `METABASE_TITLE_MATCH_THRESHOLD` - Title match threshold (default: 0.80)
     - `LOG_FULL_CONTENT` - Log full content instead of previews (default: false)
     - `LOG_PREVIEW_LENGTH` - Preview length in characters (default: 300)
     - `SERVER_HOST` - Server host (default: 0.0.0.0)
     - `SERVER_PORT` - Server port (default: 8000)

4. Configure tables to extract:
   - Copy `data/tables_to_extract.txt.example` to `data/tables_to_extract.txt`
   - List one table name per line (only these tables will have schema extracted)

5. Prepare your documentation (optional):
   - **Enhanced Documentation**: Place enhanced documentation files (`*_compiled_enhanced.md`) in `data/` folder
   - The training pipeline will automatically detect and load these files
   - Table names are extracted from filenames automatically
   - Use `python -m src.upload_enhanced_docs` to upload enhanced documentation to Pinecone

6. **Activate virtual environment** (if not already activated):
   
   **Windows:**
   ```bash
   venv\Scripts\activate
   ```
   
   **Linux/Mac:**
   ```bash
   source venv/bin/activate
   ```

7. Run training pipeline to populate Pinecone with schema:
   ```bash
   python -m src.training_pipeline
   ```

8. (Optional) Upload Metabase queries for matching:
   
   **Step 1: Generate descriptions (for verification):**
   ```bash
   python generate_metabase_descriptions.py
   ```
   Review the generated descriptions file before uploading.
   
   **Step 2: Upload to Pinecone:**
   ```bash
   python upload_metabase_queries.py
   ```
   This uploads queries with combined title + description embeddings to Pinecone for automatic matching.

9. Start the FastAPI server:
   ```bash
   python -m src.main
   ```

10. Access the web UI at `http://localhost:8000`

**Note:** Always activate the virtual environment before running any Python commands in this project. This ensures you're using the correct dependencies and avoids conflicts with other Python projects.

## Pinecone Metadata Export

To export all vectors' metadata (from your Pinecone `index` + `namespace`) to a browsable JSONL file:

```bash
python export_pinecone_vectors_metadata.py
```

By default this reads `PINECONE_API_KEY`, `PINECONE_INDEX_NAME`, and `PINECONE_NAMESPACE` from `.env`, and truncates large metadata fields like `sql`/`ddl`/`documentation` to a preview length (defaults to `300`).

Example:

```bash
python export_pinecone_vectors_metadata.py --content-preview-length 1000
```

Output file:
- `pinecone_vector_metadata_<index>_<namespace>.jsonl` (or use `--output <path>`)

## API Endpoints

### Health Check
- `GET /health` - Check system health and configuration status

### Execution Mode
- `GET /api/config/execution-mode` - Get current execution mode
- `POST /api/config/execution-mode` - Toggle execution mode
  ```json
  {
    "enabled": true
  }
  ```

### Debug Endpoints
- `GET /api/debug/conversations` - View active conversations
- `GET /api/debug/metabase-match?question=<your_question>` - Test Metabase query matching

## RAG Context Mode Configuration

The tool supports comma-separated vector type selection for RAG retrieval, controlled by the `RAG_CONTEXT_MODE` environment variable.

Supported values:
- **`ddl`**: DDL statements
- **`documentation`**: Enhanced documentation chunks
- **`question_sql`**: Similar question-SQL examples
- **`lc_business_context`**: Client-level business context vectors (`lc_client_name_id` subtype)

Examples:
- **`ddl,documentation`** (default): Use DDL + documentation, exclude Q-SQL examples
- **`ddl`**: Use only DDL
- **`documentation,question_sql`**: Use docs + similar Q-SQL examples
- **`ddl,documentation,question_sql`**: Use all three sources
- **`ddl,documentation,lc_business_context`**: Use schema + docs + resolved client context

To configure, add to your `.env` file:
```bash
# Use DDL + documentation (default)
RAG_CONTEXT_MODE=ddl,documentation

# Use only DDL
RAG_CONTEXT_MODE=ddl

# Use only documentation
RAG_CONTEXT_MODE=documentation

# Use all three context types
RAG_CONTEXT_MODE=ddl,documentation,question_sql

# Use schema + docs + lc business context
RAG_CONTEXT_MODE=ddl,documentation,lc_business_context
```

This allows you to test and compare the effectiveness of different context sources for SQL generation. The mode is validated at startup and will raise an error if an invalid value is provided.

## RAG Table Allowlist Filter

DDL and documentation retrieval can be restricted to an explicit table allowlist at query time.

- Allowlist file: `data/rag_table_allowlist.txt`
- Format: one table name per line (`#` comments and blank lines are ignored)
- Applied retrieval types:
  - `type=ddl`
  - `type=documentation`
- Not applied to:
  - `question_sql`
  - `metabase_question`

Environment variables:
```bash
# Relative or absolute path to allowlist file
RAG_TABLE_ALLOWLIST_PATH=data/rag_table_allowlist.txt

# If true, fail when allowlist file is missing/empty.
# If false (default), fallback to type-only retrieval with warning logs.
RAG_TABLE_FILTER_STRICT=false
```

Notes:
- This is retrieval-time filtering only. It does not delete vectors already stored in Pinecone.
- If you want strict data isolation, use a clean namespace and upload only allowed tables.

## Metabase Query Matching

The tool can automatically redirect users to existing Metabase queries when their question matches an existing query. This feature:

- **Generates LLM Descriptions**: Uses Anthropic Claude to create descriptive text from Metabase query titles and SQL
- **Two-Stage Matching**: 
  - Primary: Matches against LLM-generated descriptions (threshold: 0.85)
  - Fallback: Matches against original titles (threshold: 0.80)
- **Saves Descriptions**: LLM descriptions are saved to `{json_file}_llm_descriptions.json` for review

### Configuration

Add to your `.env` file (optional, defaults shown):
```bash
METABASE_LLM_MATCH_THRESHOLD=0.85
METABASE_TITLE_MATCH_THRESHOLD=0.80
```

### Upload Metabase Queries

**Step 1: Generate descriptions:**
```bash
# Generate descriptions for all queries
python generate_metabase_descriptions.py

# Test with first 10 queries
python generate_metabase_descriptions.py --max-queries 10
```

**Step 2: Upload to Pinecone:**
```bash
# Upload all queries (uses default descriptions file)
python upload_metabase_queries.py

# Test with first 10 queries
python upload_metabase_queries.py --max-queries 10
```

See `METABASE_MATCHING_IMPLEMENTATION.md` for detailed documentation.

## Conversation Logging

The tool automatically logs all conversations to JSON files in `logs/conversations/`. Each conversation includes:

- User messages and agent responses
- Tool calls with arguments and results
- Pinecone retrieval details (DDLs, documentation, Q-SQL pairs) with similarity scores
- Prompt previews or full content (configurable)
- Metadata (timestamps, user info, RAG mode, etc.)

### Configuration

```bash
# Log full content instead of previews (default: false)
LOG_FULL_CONTENT=true

# Preview length in characters (default: 300)
LOG_PREVIEW_LENGTH=500
```

### Viewing Logs

```bash
# List conversation files
ls logs/conversations/

# View a specific conversation (with jq for formatting)
cat logs/conversations/conversation_*.json | jq

# Search conversations
grep -r "your search term" logs/conversations/
```

See `CONVERSATION_LOGGING.md` for detailed documentation.

## Project Structure

```
vanna_tool_git/
├── src/
│   ├── config.py                  # Configuration management
│   ├── pinecone_vector_store.py   # Custom Pinecone implementation
│   ├── clickhouse_runner.py        # ClickHouse SQL runner
│   ├── sql_validator.py           # Read-only SQL validation
│   ├── custom_tools.py            # Custom tools for SQL generation
│   ├── agent_setup.py             # Agent configuration
│   ├── system_prompt_builder.py   # Custom system prompt
│   ├── user_resolver.py           # User resolution
│   ├── training_pipeline.py       # Training data ingestion
│   ├── conversation_logger.py     # Conversation transcript logging
│   ├── chat_middleware.py         # Chat handler wrapper for logging
│   ├── documentation_loader.py  # Enhanced documentation file loading
│   ├── upload_enhanced_docs.py    # Upload enhanced docs to Pinecone
│   ├── log_config.py              # Centralized logging configuration
│   └── main.py                    # FastAPI server
├── data/                           # Data files
│   ├── tables_to_extract.txt      # List of tables to extract schema for
│   ├── metabase_extracts/          # Metabase query extracts (JSON)
│   └── *_compiled_enhanced.md      # Enhanced documentation files
├── logs/                           # Log files
│   ├── debug/                     # Debug logs
│   ├── server/                    # Server logs
│   ├── test/                      # Test logs
│   └── conversations/             # Conversation transcript JSON files
├── generate_metabase_descriptions.py  # Generate LLM descriptions
├── upload_metabase_queries.py      # Upload Metabase queries to Pinecone
├── extract_metabase_queries.py     # Extract queries from Metabase API
├── inspect_pinecone.py            # Inspect Pinecone index
├── requirements.txt
├── .env.example
├── setup.bat / setup.sh           # Setup scripts
└── README.md
```
