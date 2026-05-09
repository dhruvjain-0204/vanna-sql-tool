# Vanna SQL Tool - Project State Analysis

## Project Overview
This is a Natural Language to SQL conversion tool built on Vanna 2.0 framework. It uses RAG (Retrieval-Augmented Generation) to generate SQL queries from natural language questions by retrieving relevant database schema information from a Pinecone vector store. The tool includes Metabase query matching, conversation logging, and enhanced documentation support.

## Technology Stack
- **Framework**: Vanna 2.0 (SQL generation framework)
- **LLM**: Anthropic Claude (claude-sonnet-4-5)
- **Vector Database**: Pinecone (for schema/documentation storage)
- **Database**: ClickHouse (datawarehouse, default, pg_cdc databases)
- **Embeddings**: OpenAI (text-embedding-3-small)
- **Web Framework**: FastAPI
- **Python Version**: 3.x

## Project Structure

### Core Source Files (`src/`)
1. **main.py** - FastAPI server entry point with health checks and debug endpoints
2. **config.py** - Environment variable management with validation
3. **agent_setup.py** - Vanna Agent initialization and configuration
4. **custom_tools.py** - Custom tools (GenerateSqlTool, ConditionalRunSqlTool)
5. **pinecone_vector_store.py** - Pinecone integration for RAG
6. **clickhouse_runner.py** - ClickHouse database connection and query execution
7. **sql_validator.py** - Read-only SQL validation
8. **training_pipeline.py** - Schema extraction and Pinecone population
9. **system_prompt_builder.py** - Custom system prompt with database info
10. **user_resolver.py** - User authentication/authorization
11. **log_config.py** - Centralized logging configuration
12. **conversation_logger.py** - Complete conversation transcript logging
13. **chat_middleware.py** - Chat handler wrapper for conversation logging
14. **documentation_loader.py** - Enhanced documentation file loading
15. **upload_enhanced_docs.py** - Script for uploading enhanced documentation to Pinecone
16. **anthropic_llm_patch.py** - Debugging patches for Anthropic LLM
17. **anthropic_streaming_patch.py** - Debugging patches for streaming

### Data Files (`data/`)
- `tables_to_extract.txt` - List of tables to extract schema for
- `tables_to_extract.txt.example` - Example template
- `metabase_extracts/` - Metabase query extracts (JSON files)
- Enhanced documentation files (`*_compiled_enhanced.md`)

### Scripts (Root)
- `generate_metabase_descriptions.py` - Generate LLM descriptions for Metabase queries
- `upload_metabase_queries.py` - Upload Metabase queries to Pinecone
- `extract_metabase_queries.py` - Extract queries from Metabase API
- `inspect_pinecone.py` - Inspect Pinecone index contents
- `view_latest_logs.py` - View recent log files

### Test/Debug Files (Root)
- Multiple test scripts for debugging tool execution
- Investigation and debugging markdown files
- Patch files for Anthropic integration

### Logs (`logs/`)
- `debug/` - Debug logging
- `server/` - Server logging
- `test/` - Test logging
- `conversations/` - Conversation transcript JSON files

## Key Features

### 1. RAG-Based SQL Generation
- Uses Pinecone to store DDL statements, enhanced documentation, and Q-SQL pairs
- Retrieves relevant context based on user questions
- Generates SQL using Claude LLM with retrieved context
- Configurable RAG context mode: `ddl`, `documentation`, or `both` (default)

### 2. Metabase Query Matching
- Automatically redirects users to existing Metabase queries when questions match
- Uses LLM-generated descriptions for semantic matching (threshold: 0.85)
- Two-stage matching: primary (LLM descriptions) and fallback (titles)
- Saves descriptions to JSON files for verification before upload

### 3. Read-Only Enforcement
- Validates all SQL queries before execution
- Blocks INSERT, UPDATE, DELETE, ALTER, DROP, CREATE, etc.
- Only allows SELECT queries

### 4. Toggleable Execution Mode
- Can generate SQL without executing
- Can enable/disable execution via API endpoint (`/api/config/execution-mode`)
- Useful for testing and safety

### 5. Multi-Database Support
- Supports ClickHouse databases: datawarehouse, default, pg_cdc
- Training pipeline searches across all databases

### 6. Enhanced Documentation Support
- Loads enhanced documentation files (`*_compiled_enhanced.md`)
- Extracts table names from filenames automatically
- Supports documentation-only RAG mode for schema extraction from docs

### 7. Conversation Logging
- Complete conversation transcript logging (user messages, agent responses, tool calls)
- Logs Pinecone retrievals with similarity scores and vector IDs
- Configurable: preview mode (default) or full content mode
- Saves to JSON files in `logs/conversations/`
- Thread-safe for concurrent conversations
- Automatic saving on server shutdown

### 8. Custom Tools
- **GenerateSqlTool**: Generates SQL from natural language using RAG, checks Metabase matches first
- **ConditionalRunSqlTool**: Executes SQL conditionally based on execution mode

### 9. API Endpoints
- `GET /health` - Health check with configuration status
- `GET /api/config/execution-mode` - Get current execution mode
- `POST /api/config/execution-mode` - Toggle execution mode
- `GET /api/debug/conversations` - Debug active conversations
- `GET /api/debug/metabase-match` - Test Metabase query matching

## Current State

### Working Components
✅ Agent initialization and tool registration
✅ Tool execution and schema retrieval from Pinecone
✅ SQL generation with RAG context (configurable modes)
✅ Metabase query matching and redirection
✅ Read-only SQL validation
✅ FastAPI server with Vanna web UI
✅ Training pipeline for schema extraction
✅ Enhanced documentation loading and upload
✅ Conversation logging (preview and full content modes)
✅ Logging system (debug, server, test, conversations)
✅ Health check and debug API endpoints
✅ Execution mode toggle via API

### Known Issues (Resolved)
- ✅ Group name mismatch fixed (user vs users)
- ✅ Tool execution working correctly
- ✅ Schema retrieval from Pinecone functioning
- ✅ Metabase matching implemented and working
- ✅ Conversation logging implemented and tested

### Configuration Requirements
- `.env` file with API keys and credentials:
  - `ANTHROPIC_API_KEY` - Required
  - `PINECONE_API_KEY`, `PINECONE_INDEX_NAME` - Required
  - `OPENAI_API_KEY` - Required (for embeddings)
  - `CLICKHOUSE_HOST`, `CLICKHOUSE_USER`, `CLICKHOUSE_PASSWORD`, `CLICKHOUSE_DATABASE` - Required
  - `EXECUTION_MODE` - Optional (default: false)
  - `RAG_CONTEXT_MODE` - Optional (default: both, options: ddl/documentation/both)
  - `METABASE_LLM_MATCH_THRESHOLD` - Optional (default: 0.85)
  - `METABASE_TITLE_MATCH_THRESHOLD` - Optional (default: 0.80)
  - `LOG_FULL_CONTENT` - Optional (default: false)
  - `LOG_PREVIEW_LENGTH` - Optional (default: 300)
- `data/tables_to_extract.txt` with table names
- Pinecone index created/accessible
- ClickHouse database accessible

## File Count Summary
- **Source files**: 17 Python modules
- **Scripts**: 4 utility scripts (Metabase, Pinecone inspection)
- **Test/Debug files**: ~20+ test scripts and investigation files
- **Documentation**: Multiple MD files (README, NEXT_STEPS, METABASE_MATCHING_IMPLEMENTATION, CONVERSATION_LOGGING, investigation reports)
- **Configuration**: requirements.txt, setup scripts, .gitignore