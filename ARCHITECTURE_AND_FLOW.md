# Vanna Tool Architecture and Flow Documentation

## Table of Contents
1. [Architecture Overview](#architecture-overview)
2. [Complete User Query Flow](#complete-user-query-flow)
3. [Component Details](#component-details)
4. [LLM Prompts and RAG](#llm-prompts-and-rag)
5. [Tool Calling Mechanism](#tool-calling-mechanism)
6. [Vanna vs Custom Development](#vanna-vs-custom-development)
7. [Improvements and Recommendations](#improvements-and-recommendations)

---

## Architecture Overview

### High-Level Architecture

```
┌─────────────────┐
│   Web Browser   │
│   (Vanna UI)    │
└────────┬────────┘
         │ HTTP/WebSocket
         │ POST /api/vanna/v2/chat_sse
         ▼
┌─────────────────────────────────────┐
│      FastAPI Server (main.py)       │
│  ┌───────────────────────────────┐  │
│  │  LoggingChatHandler           │  │  ← Custom wrapper
│  │  (chat_middleware.py)         │  │
│  └───────────┬───────────────────┘  │
│              │                       │
│              ▼                       │
│  ┌───────────────────────────────┐  │
│  │  Vanna Agent (agent_setup.py)│  │  ← Vanna framework
│  │  - LLM Service (Anthropic)   │  │
│  │  - Tool Registry              │  │
│  │  - System Prompt Builder      │  │
│  │  - Agent Memory               │  │
│  └───────────┬───────────────────┘  │
└──────────────┼───────────────────────┘
               │
               ▼
    ┌──────────────────────┐
    │  Tool Execution      │
    │  (Custom Tools)      │
    └──────────┬───────────┘
               │
    ┌──────────┴───────────┐
    │                      │
    ▼                      ▼
┌─────────────┐    ┌──────────────┐
│GenerateSql  │    │Conditional   │
│Tool         │    │RunSqlTool    │
└──────┬──────┘    └──────┬───────┘
       │                  │
       ▼                  ▼
┌─────────────┐    ┌──────────────┐
│Pinecone     │    │ClickHouse    │
│Vector Store │    │Runner        │
└─────────────┘    └──────────────┘
```

### Technology Stack

- **Framework**: Vanna 2.0 (Agent-based architecture)
- **LLM**: Anthropic Claude (claude-sonnet-4-5)
- **Vector Database**: Pinecone (for RAG)
- **Embeddings**: OpenAI (text-embedding-3-small)
- **Database**: ClickHouse (datawarehouse, default, pg_cdc)
- **Web Framework**: FastAPI
- **UI**: Vanna's default web interface

---

## Complete User Query Flow

### Step-by-Step Flow Diagram

```
User Input → UI → FastAPI → LoggingChatHandler → Vanna Agent → Tool Selection → Tool Execution → Response
```

### Detailed Flow

#### **Step 1: User Input in UI**
- **Location**: Web browser at `http://localhost:8000`
- **Input**: Natural language question (e.g., "What tables do we have?")
- **Action**: User types question and submits
- **Protocol**: HTTP POST to `/api/vanna/v2/chat_sse` (Server-Sent Events for streaming)

#### **Step 2: FastAPI Server Receives Request**
- **Script**: `src/main.py`
- **Entry Point**: `register_chat_routes()` from Vanna framework
- **Handler**: `LoggingChatHandler` (custom wrapper)
- **Action**: 
  - Request routed to `LoggingChatHandler.send_message()`
  - Conversation ID extracted or created
  - User message logged to `conversation_logger`

#### **Step 3: LoggingChatHandler Intercepts**
- **Script**: `src/chat_middleware.py`
- **Function**: `LoggingChatHandler.send_message()`
- **Process**:
  1. Creates/retrieves conversation ID
  2. Stores conversation ID in thread-local storage (`_thread_local`)
  3. Logs user message to `conversation_logger`
  4. Calls parent `ChatHandler.send_message()` (Vanna framework)
  5. Streams response chunks back to client
  6. Accumulates full response
  7. Logs agent response when complete

#### **Step 4: Vanna Agent Processes Message**
- **Script**: Vanna framework (internal)
- **Component**: `Agent` class from `vanna.core.agent`
- **Process**:
  1. **System Prompt Building**: 
     - Calls `DatabaseAwareSystemPromptBuilder.build_system_prompt()`
     - Includes database configuration, tool descriptions, user info
  2. **Message Context Building**:
     - Retrieves conversation history from `AgentMemory`
     - Builds message context with system prompt + history + user message
  3. **LLM Request Construction**:
     - Creates `LlmRequest` with messages
     - Includes available tool schemas
  4. **LLM Call**:
     - Sends request to Anthropic Claude
     - LLM decides which tool to call (if any)
     - Returns tool call or text response

#### **Step 5: Tool Selection (LLM Decision)**
- **Decision Maker**: Anthropic Claude LLM
- **Input**: 
  - System prompt (from `DatabaseAwareSystemPromptBuilder`)
  - User question
  - Available tool schemas (from `ToolRegistry`)
- **Available Tools**:
  1. `generate_sql` - Custom tool for SQL generation
  2. `run_sql` - Custom tool for SQL execution
- **LLM Decision Logic**:
  - LLM reads tool descriptions
  - `generate_sql` description: "Use this tool for ANY query about database setup, database names, tables, columns, schema, or to generate SQL queries"
  - LLM decides based on user question semantics
- **Output**: Tool call with tool name and arguments

#### **Step 6: Tool Execution**

##### **6A: If `generate_sql` Tool is Called**

**Script**: `src/custom_tools.py` → `GenerateSqlTool.execute()`

**Process**:

1. **Metabase Match Check** (Step 0):
   - **Function**: `vector_store.find_metabase_match(user_question)`
   - **Location**: `src/pinecone_vector_store.py`
   - **Process**:
     - Generates embedding for user question (OpenAI)
     - Queries Pinecone with filter: `type=question_sql, source=metabase`
     - Gets top 5 matches
     - Checks if top match similarity >= threshold (default: 0.85)
   - **Output**: 
     - If match found: Returns Metabase URL redirect (stops here)
     - If no match: Continues to SQL generation

2. **RAG Context Retrieval** (Steps 1-3):
   
   **Step 1: DDL Retrieval** (if `RAG_CONTEXT_MODE` is `ddl` or `both`):
   - **Function**: `vector_store.get_related_ddl_with_details(user_question, top_k=5)`
   - **Process**:
     - Generates embedding for user question
     - Queries Pinecone: `filter={type: "ddl"}`
     - Returns top 5 DDL statements with similarity scores
   - **Output**: List of DDL strings + metadata (similarity, table_name, database, etc.)
   
   **Step 2: Documentation Retrieval** (if `RAG_CONTEXT_MODE` is `documentation` or `both`):
   - **Function**: `vector_store.get_related_documentation_with_details(user_question, top_k=5)`
   - **Process**:
     - Generates embedding for user question
     - Queries Pinecone: `filter={type: "documentation"}`
     - Returns top 5 documentation chunks with similarity scores
   - **Output**: List of documentation strings + metadata
   
   **Step 3: Q-SQL Pairs Retrieval** (always enabled):
   - **Function**: `vector_store.get_similar_question_sql_with_details(user_question, top_k=5)`
   - **Process**:
     - Generates embedding for user question
     - Queries Pinecone: `filter={type: "question_sql"}`
     - Returns top 5 similar question-SQL pairs
   - **Output**: List of {question, sql} pairs + metadata

3. **Prompt Building** (Step 4):
   - **Function**: `GenerateSqlTool._build_prompt(question, ddls, docs, similar_pairs)`
   - **Location**: `src/custom_tools.py` (lines 412-549)
   - **Process**:
     - Builds structured prompt with:
       - Database configuration
       - User question
       - DDL section (if enabled)
       - Documentation section (if enabled)
       - Similar Q-SQL examples
       - Instructions (mode-specific)
   - **Output**: Complete prompt string

4. **LLM SQL Generation** (Step 5):
   - **Function**: `llm_service.send_request(llm_request)`
   - **LLM**: Anthropic Claude (claude-sonnet-4-5)
   - **Input**: 
     - Single user message with full prompt
     - No system prompt (prompt includes everything)
   - **Output**: SQL query string (may include markdown code blocks)

5. **SQL Cleaning** (Step 6):
   - **Function**: `GenerateSqlTool._clean_sql(sql)`
   - **Process**: Removes markdown code blocks (```sql ... ```)
   - **Output**: Clean SQL string

6. **Response Building**:
   - Creates `ToolResult` with:
     - `success=True`
     - `result_for_llm`: "Generated SQL: {sql}"
     - `ui_component`: SQL formatted for display

7. **Conversation Logging**:
   - Logs tool call with:
     - Tool name, arguments, result
     - Pinecone retrieval details (DDLs, docs, similar pairs with similarity scores)
     - Prompt preview/full content
     - Metabase match info (if any)

##### **6B: If `run_sql` Tool is Called**

**Script**: `src/custom_tools.py` → `ConditionalRunSqlTool.execute()`

**Process**:

1. **Execution Mode Check**:
   - Checks `Config.EXECUTION_MODE` or `self._execution_mode`
   - If disabled: Returns error message (no execution)
   - If enabled: Continues

2. **SQL Validation**:
   - **Function**: `sql_validator.raise_if_invalid(sql)`
   - **Location**: `src/sql_validator.py`
   - **Process**:
     - Validates SQL is read-only (SELECT only)
     - Blocks: INSERT, UPDATE, DELETE, ALTER, DROP, CREATE, etc.
     - Raises `ValueError` if invalid

3. **SQL Execution**:
   - **Function**: `ClickHouseRunner.run_sql(args, context)`
   - **Location**: `src/clickhouse_runner.py`
   - **Process**:
     - Connects to ClickHouse (if not connected)
     - Executes SQL query
     - Returns results as pandas DataFrame

4. **Response Building**:
   - Creates `ToolResult` with DataFrame results
   - Vanna framework formats results for UI display

#### **Step 7: Response Streaming**
- **Location**: Vanna framework (internal)
- **Process**:
  - Tool results returned to Agent
  - Agent formats response
  - Response streamed back via Server-Sent Events
  - `LoggingChatHandler` intercepts and logs response

#### **Step 8: UI Display**
- **Location**: Vanna web UI (browser)
- **Display**:
  - SQL query (if `generate_sql` was called)
  - Query results table (if `run_sql` was called)
  - Metabase redirect link (if match found)

---

## Component Details

### 1. FastAPI Server (`src/main.py`)

**Purpose**: Web server entry point

**Key Components**:
- FastAPI app initialization
- CORS middleware
- Agent initialization (`create_agent()`)
- Chat handler setup (`LoggingChatHandler`)
- Health check endpoint (`/health`)
- Execution mode toggle (`/api/config/execution-mode`)
- Debug endpoints (`/api/debug/conversations`, `/api/debug/metabase-match`)

**Vanna Routes** (auto-registered):
- `GET /` - Web UI
- `POST /api/vanna/v2/chat_sse` - Streaming chat
- `POST /api/vanna/v2/chat_poll` - Polling chat
- `WebSocket /api/vanna/v2/chat_websocket` - WebSocket chat

### 2. Agent Setup (`src/agent_setup.py`)

**Purpose**: Configure and initialize Vanna Agent

**Components Created**:
- **LLM Service**: `AnthropicLlmService` (claude-sonnet-4-5)
- **Vector Store**: `PineconeVectorStore` (custom, for RAG)
- **SQL Runner**: `ClickHouseRunner` (custom, for execution)
- **Tool Registry**: `ToolRegistry` (Vanna framework)
- **System Prompt Builder**: `DatabaseAwareSystemPromptBuilder` (custom)
- **User Resolver**: `SimpleUserResolver` (custom)
- **Agent Memory**: `DemoAgentMemory` (Vanna framework, for conversation history)

**Tools Registered**:
1. `GenerateSqlTool` - Access group: `['users']`
2. `ConditionalRunSqlTool` - Access group: `['users']`

### 3. Custom Tools (`src/custom_tools.py`)

#### GenerateSqlTool

**Purpose**: Generate SQL from natural language using RAG

**Key Methods**:
- `execute()`: Main execution logic
- `_build_prompt()`: Constructs LLM prompt with RAG context
- `_clean_sql()`: Removes markdown from SQL

**Input**: `GenerateSqlToolArgs` with `user_question: str`

**Output**: `ToolResult` with generated SQL

**Dependencies**:
- `llm_service`: Anthropic LLM service
- `vector_store`: Pinecone vector store

#### ConditionalRunSqlTool

**Purpose**: Execute SQL queries conditionally based on execution mode

**Inherits**: `RunSqlTool` from Vanna framework

**Key Methods**:
- `execute()`: Checks execution mode, validates SQL, executes
- `set_execution_mode()`: Update execution mode dynamically

**Input**: `RunSqlToolArgs` with `sql: str`

**Output**: `ToolResult` with query results or error

**Dependencies**:
- `sql_runner`: ClickHouse runner
- `execution_mode`: Boolean flag

### 4. Pinecone Vector Store (`src/pinecone_vector_store.py`)

**Purpose**: Store and retrieve RAG context (DDLs, documentation, Q-SQL pairs)

**Key Methods**:
- `add_ddl()`: Store DDL statement
- `add_documentation()`: Store documentation
- `add_question_sql()`: Store Q-SQL pair
- `get_related_ddl_with_details()`: Retrieve DDLs with similarity scores
- `get_related_documentation_with_details()`: Retrieve docs with similarity scores
- `get_similar_question_sql_with_details()`: Retrieve Q-SQL pairs with similarity scores
- `find_metabase_match()`: Find matching Metabase query

**Embedding Model**: OpenAI `text-embedding-3-small` (1536 dimensions)

**Vector Types**:
- `type: "ddl"` - DDL statements
- `type: "documentation"` - Enhanced documentation
- `type: "question_sql"` - Question-SQL pairs (including Metabase queries)

**Metadata Fields**:
- `table_name`: Table name (for DDLs/docs)
- `database`: Database name (for DDLs)
- `file_name`: Source file (for docs)
- `source_type`: Type of documentation
- `card_id`: Metabase card ID (for Metabase queries)
- `metabase_url`: Metabase URL (for Metabase queries)
- `llm_description`: LLM-generated description (for Metabase queries)

### 5. System Prompt Builder (`src/system_prompt_builder.py`)

**Purpose**: Build system prompt with database configuration and tool usage rules

**Key Content**:
- Database configuration (ClickHouse, databases, host)
- Tool usage rules (when to use `generate_sql`, when to use `run_sql`)
- Database information constraints (never make up database names)
- Available tools list
- Current user information

**Custom vs Vanna**: Custom implementation of `SystemPromptBuilder` interface

### 6. Conversation Logger (`src/conversation_logger.py`)

**Purpose**: Log complete conversation transcripts to JSON files

**Key Methods**:
- `start_conversation()`: Create new conversation
- `log_user_message()`: Log user input
- `log_agent_response()`: Log agent output
- `log_tool_call()`: Log tool execution with full details
- `save_conversation()`: Save to JSON file

**Log Structure**:
```json
{
  "conversation_id": "uuid",
  "user_id": "user_id",
  "user_email": "email",
  "started_at": "timestamp",
  "messages": [...],
  "tool_calls": [
    {
      "tool_name": "generate_sql",
      "tool_args": {...},
      "tool_result": {...},
      "metadata": {
        "pinecone_retrievals": {
          "ddls": [...],
          "documentation": [...],
          "similar_pairs": [...]
        },
        "prompt_preview": "...",
        "rag_mode": "both"
      }
    }
  ]
}
```

### 7. Chat Middleware (`src/chat_middleware.py`)

**Purpose**: Intercept chat messages for logging

**Key Features**:
- Wraps Vanna's `ChatHandler`
- Creates/retrieves conversation IDs
- Stores conversation ID in thread-local storage
- Logs user messages and agent responses
- Streams responses to client

### 8. ClickHouse Runner (`src/clickhouse_runner.py`)

**Purpose**: Execute SQL queries against ClickHouse

**Key Features**:
- Implements Vanna's `SqlRunner` interface
- Supports HTTP and native protocols
- Read-only validation before execution
- Returns pandas DataFrame

### 9. SQL Validator (`src/sql_validator.py`)

**Purpose**: Validate SQL queries are read-only

**Validation Rules**:
- Blocks: INSERT, UPDATE, DELETE, ALTER, DROP, CREATE, TRUNCATE, GRANT, REVOKE, etc.
- Allows: SELECT, WITH (CTE) statements
- Pattern matching for dangerous operations

---

## LLM Prompts and RAG

### System Prompt (from `DatabaseAwareSystemPromptBuilder`)

**Location**: `src/system_prompt_builder.py`

**Content**:
```
You are a helpful data assistant for ClickHouse database.

## DATABASE CONFIGURATION:
- Database Type: ClickHouse
- Host: {CLICKHOUSE_HOST}
- Available Databases: datawarehouse, default, pg_cdc
- Primary Database: {CLICKHOUSE_DATABASE}

CRITICAL RULES - YOU MUST FOLLOW THESE:

1. TOOL USAGE:
   - You MUST use the 'generate_sql' tool for ANY question about:
     * Database names or which database is being used
     * What tables exist in the database
     * Table schema, structure, or columns
     * Generating SQL queries
     * Any question that requires database schema information
   - Do NOT answer schema questions directly without using generate_sql tool
   - The generate_sql tool retrieves actual schema from Pinecone vector store

2. SQL EXECUTION:
   - After generating SQL with 'generate_sql', you MUST call 'run_sql' tool to execute the query
   - The 'run_sql' tool will execute the SQL and return the results
   - Always call 'run_sql' after 'generate_sql' completes successfully
   - Pass the generated SQL from 'generate_sql' to 'run_sql' tool

3. DATABASE INFORMATION:
   - NEVER make up database names (like 'chinook', 'postgres', 'mysql')
   - The ONLY databases are: datawarehouse, default, pg_cdc (all ClickHouse)
   - If user asks 'which database', you MUST call generate_sql tool
   - If user asks 'what tables', you MUST call generate_sql tool

## Available Tools:
- generate_sql, run_sql

## Current User:
- Name: {user.email}
- Groups: {user.group_memberships}
```

### SQL Generation Prompt (from `GenerateSqlTool._build_prompt()`)

**Location**: `src/custom_tools.py` (lines 412-549)

**Structure**:

1. **Header**:
   ```
   You are a SQL expert for ClickHouse database. Answer questions about the database setup and generate SQL queries.

   DATABASE CONFIGURATION:
   - Database Type: ClickHouse
   - Host: {CLICKHOUSE_HOST}
   - Databases: datawarehouse, default, pg_cdc
   - Primary Database: {CLICKHOUSE_DATABASE}

   User Question: {user_question}
   ```

2. **DDL Section** (if `RAG_CONTEXT_MODE` is `ddl` or `both`):
   ```
   ============================================================
   DATABASE SCHEMA (DDL from ClickHouse):
   ============================================================

   --- Schema 1 ---
   {ddl_1}

   --- Schema 2 ---
   {ddl_2}
   ...
   ```

3. **Documentation Section** (if `RAG_CONTEXT_MODE` is `documentation` or `both`):
   ```
   ============================================================
   BUSINESS CONTEXT & DOCUMENTATION:
   ============================================================

   The following documentation provides business context, column descriptions, relationships, and usage patterns.
   Use this information to understand the meaning and purpose of tables and columns when generating SQL.

   --- Business Documentation 1 ---
   {doc_1}

   --- Business Documentation 2 ---
   {doc_2}
   ...
   ```

4. **Similar Q-SQL Examples** (always included):
   ```
   ============================================================
   SIMILAR QUESTION-SQL EXAMPLES:
   ============================================================

   Example 1:
     Question: {question_1}
     SQL: {sql_1}

   Example 2:
     Question: {question_2}
     SQL: {sql_2}
   ...
   ```

5. **Instructions** (mode-specific):
   - **Documentation-only mode**: Instructions to extract schema from documentation
   - **DDL-only mode**: Instructions to use DDL statements
   - **Both mode**: Instructions to use both sources

**Mode-Specific Instructions**:

- **Documentation-only**:
  ```
  ⚠️ DOCUMENTATION-ONLY MODE: Extract all schema information from the documentation above.

  1. Schema Extraction:
     - Extract table names, column names, and data types from the documentation
     - Use the exact table and column names as specified in the documentation
     - Pay attention to ClickHouse-specific types mentioned in the documentation
     - Note the Rails table name vs ClickHouse table name if mentioned

  2. Database Information:
     - Database Type: ClickHouse
     - Available databases: datawarehouse, default, pg_cdc
     - Use the database names and table names exactly as shown in documentation
  ```

- **DDL-only**:
  ```
  ⚠️ DDL-ONLY MODE: Use only DDL statements for schema information.

  1. Database Information:
     - If asked 'which database' or 'what database', answer: 'ClickHouse with databases: datawarehouse, default, pg_cdc'

  2. Schema Queries:
     - If the question asks 'What tables do we have?' or similar, list ALL table names found in the DDL above
     - If the question asks about schema/structure, describe the tables and columns from the DDL above
  ```

- **Both**:
  ```
  1. Database Information:
     - If asked 'which database' or 'what database', answer: 'ClickHouse with databases: datawarehouse, default, pg_cdc'

  2. Schema Queries:
     - If the question asks 'What tables do we have?' or similar, list ALL table names found in the DDL above
     - If the question asks about schema/structure, describe the tables and columns from the DDL above
     - Use the business documentation to provide context about what each table/column represents
  ```

**Common SQL Generation Instructions**:
```
3. SQL Generation:
   - Generate ONLY the SQL query for ClickHouse (no explanations, no markdown)
   - Use the EXACT table and column names from the schema above
   - Prioritize business context from documentation when choosing tables/columns
   - Consider relationships and business logic described in the documentation
   - Use appropriate filters, joins, and aggregations based on business context

4. Constraints:
   - NEVER make up database names, table names, or any information that is not in the DDL/documentation above or configuration
   - Return the actual table names from the retrieved DDL statements or documentation
   - NEVER mention databases like 'chinook', 'postgres', 'mysql' - only ClickHouse databases exist
   - If documentation mentions table relationships or foreign keys, use them appropriately in JOINs
```

### RAG Context Sources

1. **DDL Statements**:
   - **Source**: Extracted from ClickHouse via `training_pipeline.py`
   - **Storage**: Pinecone with `type: "ddl"`
   - **Retrieval**: Semantic search using question embedding
   - **Top K**: 5 (configurable)

2. **Enhanced Documentation**:
   - **Source**: `*_compiled_enhanced.md` files in `data/` folder
   - **Storage**: Pinecone with `type: "documentation"`
   - **Retrieval**: Semantic search using question embedding
   - **Top K**: 5 (configurable)

3. **Question-SQL Pairs**:
   - **Source**: 
     - Training data (from conversation history)
     - Metabase queries (uploaded via `upload_metabase_queries.py`)
   - **Storage**: Pinecone with `type: "question_sql"`
   - **Retrieval**: Semantic search using question embedding
   - **Top K**: 5 (configurable)

### RAG Context Mode Configuration

**Environment Variable**: `RAG_CONTEXT_MODE`

**Options**:
- `both` (default): Use both DDL and documentation
- `ddl`: Use only DDL statements
- `documentation`: Use only enhanced documentation

**Impact**: Controls which RAG sources are retrieved and included in prompt

---

## Tool Calling Mechanism

### Who Decides Which Tool to Call?

**Answer**: The LLM (Anthropic Claude) decides which tool to call based on:
1. System prompt instructions
2. Tool descriptions
3. User question semantics
4. Conversation context

### Tool Selection Process

1. **System Prompt** tells LLM:
   - "You MUST use the 'generate_sql' tool for ANY question about database setup, database names, tables, columns, schema, or to generate SQL queries"
   - "After generating SQL with 'generate_sql', you MUST call 'run_sql' tool to execute the query"

2. **Tool Descriptions** (from tool schemas):
   - `generate_sql`: "Generate SQL query for ClickHouse database from natural language question. Uses RAG to retrieve relevant database schema (DDL) from Pinecone vector store. Use this tool for ANY query about the database setup, database names, tables, columns, schema, or to generate SQL queries."
   - `run_sql`: Standard Vanna tool description for SQL execution

3. **LLM Decision**:
   - LLM analyzes user question
   - Matches question intent to tool descriptions
   - Decides to call appropriate tool(s)
   - Returns tool call with arguments

### Tool Call Flow

```
User Question
    ↓
LLM receives:
  - System prompt
  - Tool schemas
  - User question
  - Conversation history
    ↓
LLM decides: "I should call generate_sql"
    ↓
LLM returns: {
  "tool_calls": [{
    "name": "generate_sql",
    "arguments": {"user_question": "..."}
  }]
}
    ↓
Vanna Agent executes tool
    ↓
Tool result returned to LLM
    ↓
LLM decides: "I should call run_sql to execute the SQL"
    ↓
LLM returns: {
  "tool_calls": [{
    "name": "run_sql",
    "arguments": {"sql": "SELECT ..."}
  }]
}
    ↓
Tool result returned to LLM
    ↓
LLM formats final response for user
```

### Tool Registry

**Location**: Vanna framework (`vanna.core.registry.ToolRegistry`)

**Registration**: In `agent_setup.py`:
```python
tools = ToolRegistry()
tools.register_local_tool(generate_sql_tool, access_groups=['users'])
tools.register_local_tool(conditional_run_sql, access_groups=['users'])
```

**Tool Schema Generation**: Vanna framework automatically generates tool schemas from tool definitions (name, description, args schema)

**Access Control**: Tools are registered with access groups. User must be in `['users']` group to access tools.

---

## Vanna vs Custom Development

### Vanna Framework Components (Not Custom)

1. **Agent Core**:
   - `Agent` class
   - `ToolRegistry`
   - `ChatHandler` base class
   - `AgentMemory` (conversation history)
   - Tool execution framework
   - LLM integration framework

2. **Web Server Integration**:
   - `register_chat_routes()` - FastAPI route registration
   - Web UI components
   - Streaming/polling/WebSocket handlers

3. **Base Tools**:
   - `RunSqlTool` (base class, we extend it)

4. **LLM Service**:
   - `AnthropicLlmService` - LLM integration
   - Request/response handling

### Custom Development Components

1. **Custom Tools**:
   - `GenerateSqlTool` - Custom SQL generation with RAG
   - `ConditionalRunSqlTool` - Execution mode control

2. **Vector Store**:
   - `PineconeVectorStore` - Custom Pinecone implementation
   - Not using Vanna's vector store interface
   - Custom embedding generation
   - Custom retrieval methods

3. **System Prompt Builder**:
   - `DatabaseAwareSystemPromptBuilder` - Custom system prompt with database config

4. **SQL Runner**:
   - `ClickHouseRunner` - ClickHouse-specific implementation
   - Extends Vanna's `SqlRunner` interface

5. **SQL Validator**:
   - `ReadOnlySQLValidator` - Custom read-only validation

6. **Conversation Logging**:
   - `ConversationLogger` - Custom logging system
   - `LoggingChatHandler` - Custom chat handler wrapper

7. **Training Pipeline**:
   - `training_pipeline.py` - Custom schema extraction
   - `documentation_loader.py` - Custom documentation loading
   - `upload_enhanced_docs.py` - Custom documentation upload

8. **Metabase Integration**:
   - `find_metabase_match()` - Custom Metabase query matching
   - `generate_metabase_descriptions.py` - Custom LLM description generation
   - `upload_metabase_queries.py` - Custom Metabase query upload

9. **Configuration**:
   - `config.py` - Custom configuration management
   - `.env` file structure

### Integration Points

**Vanna Framework Provides**:
- Agent orchestration
- Tool calling mechanism
- LLM service abstraction
- Web server integration
- UI components

**Custom Code Provides**:
- RAG implementation (Pinecone)
- SQL generation logic
- Database-specific adapters
- Logging and monitoring
- Metabase integration
- Training pipeline

---

## Improvements and Recommendations

### 1. RAG Improvements

#### Current Issues:
- Fixed `top_k=5` for all RAG sources (not configurable per source)
- No hybrid search (semantic + keyword)
- No reranking of retrieved results
- Similarity threshold not configurable per source

#### Recommendations:
- **Configurable Top K**: Allow different `top_k` values for DDLs, docs, and Q-SQL pairs
- **Hybrid Search**: Combine semantic search with keyword matching for better recall
- **Reranking**: Use cross-encoder model to rerank retrieved results
- **Adaptive Retrieval**: Dynamically adjust `top_k` based on question complexity
- **Metadata Filtering**: Allow filtering by database, table name, etc. in retrieval

### 2. Prompt Engineering Improvements

#### Current Issues:
- Long prompts may hit token limits
- No prompt compression or summarization
- Fixed prompt structure regardless of question type

#### Recommendations:
- **Prompt Compression**: Summarize retrieved context if too long
- **Question-Type-Specific Prompts**: Different prompt templates for schema questions vs SQL generation
- **Progressive Prompt Building**: Start with minimal context, expand if needed
- **Context Prioritization**: Rank and prioritize most relevant context first

### 3. Tool Calling Improvements

#### Current Issues:
- LLM may not always call tools correctly
- No tool call validation before execution
- No tool call retry mechanism

#### Recommendations:
- **Tool Call Validation**: Validate tool arguments before execution
- **Tool Call Retry**: Retry with clarification if tool call fails
- **Tool Call Explanation**: Log why LLM chose specific tool
- **Multi-Tool Orchestration**: Better handling of multi-step tool sequences

### 4. Metabase Matching Improvements

#### Current Issues:
- Fixed similarity threshold (0.85)
- Only checks top match
- No fallback to title matching if LLM description matching fails

#### Recommendations:
- **Adaptive Thresholds**: Adjust threshold based on query type
- **Multi-Stage Matching**: 
  1. Try LLM description matching (threshold: 0.85)
  2. If no match, try title matching (threshold: 0.80)
  3. If still no match, try SQL similarity
- **Confidence Scoring**: Return confidence scores for matches
- **Match Explanation**: Explain why a match was found

### 5. SQL Generation Improvements

#### Current Issues:
- No SQL validation before returning to user
- No SQL explanation generation
- No query optimization suggestions

#### Recommendations:
- **SQL Validation**: Validate SQL syntax before returning
- **SQL Explanation**: Generate natural language explanation of SQL
- **Query Optimization**: Suggest optimizations for generated SQL
- **Error Handling**: Better error messages for SQL generation failures

### 6. Conversation Management Improvements

#### Current Issues:
- Conversation history not used in RAG retrieval
- No context window management
- No conversation summarization

#### Recommendations:
- **Conversation-Aware RAG**: Use conversation history to improve RAG retrieval
- **Context Window Management**: Summarize old messages to stay within token limits
- **Conversation Summarization**: Generate summaries of long conversations
- **Multi-Turn SQL Refinement**: Allow users to refine SQL across multiple turns

### 7. Performance Improvements

#### Current Issues:
- Sequential RAG retrievals (DDL, docs, Q-SQL)
- No caching of embeddings
- No caching of retrieval results

#### Recommendations:
- **Parallel Retrieval**: Retrieve DDLs, docs, and Q-SQL pairs in parallel
- **Embedding Cache**: Cache embeddings for common questions
- **Retrieval Cache**: Cache retrieval results for similar questions
- **Async Processing**: Make more operations async for better concurrency

### 8. Monitoring and Observability Improvements

#### Current Issues:
- Limited metrics on tool usage
- No performance tracking
- No error rate monitoring

#### Recommendations:
- **Metrics Collection**: Track tool call frequency, success rates, latency
- **Performance Monitoring**: Monitor RAG retrieval times, LLM response times
- **Error Tracking**: Track and categorize errors
- **Usage Analytics**: Track common questions, tool usage patterns

### 9. Security Improvements

#### Current Issues:
- SQL validation is basic (keyword-based)
- No SQL injection protection beyond read-only validation
- No rate limiting

#### Recommendations:
- **Advanced SQL Validation**: Use SQL parser for validation
- **SQL Injection Protection**: Additional sanitization
- **Rate Limiting**: Prevent abuse
- **Access Control**: Fine-grained access control per tool/user

### 10. Documentation and Training Improvements

#### Current Issues:
- Training pipeline must be run manually
- No automatic schema updates
- No documentation versioning

#### Recommendations:
- **Automatic Schema Updates**: Detect schema changes and update Pinecone
- **Documentation Versioning**: Track documentation versions
- **Incremental Updates**: Only update changed DDLs/docs
- **Training Pipeline Monitoring**: Track training pipeline success/failure

### 11. User Experience Improvements

#### Current Issues:
- No query suggestions
- No query history
- No saved queries

#### Recommendations:
- **Query Suggestions**: Suggest similar queries based on user question
- **Query History**: Show user's query history
- **Saved Queries**: Allow users to save frequently used queries
- **Query Templates**: Provide query templates for common use cases

### 12. Testing Improvements

#### Current Issues:
- Limited test coverage
- No integration tests
- No end-to-end tests

#### Recommendations:
- **Unit Tests**: Test individual components
- **Integration Tests**: Test tool execution flow
- **End-to-End Tests**: Test complete user query flow
- **Performance Tests**: Test under load

---

## Summary

### Key Takeaways

1. **Flow**: User → FastAPI → LoggingChatHandler → Vanna Agent → LLM → Tool Selection → Tool Execution → Response

2. **RAG**: Three sources (DDLs, documentation, Q-SQL pairs) retrieved from Pinecone and included in prompt

3. **Tool Calling**: LLM decides which tool to call based on system prompt and tool descriptions

4. **Custom vs Vanna**: 
   - Vanna provides agent framework, tool calling, web server
   - Custom code provides RAG, SQL generation, ClickHouse integration, logging

5. **Prompts**: 
   - System prompt: Tool usage rules, database config
   - SQL generation prompt: RAG context + instructions

6. **Improvements**: Many opportunities for RAG, prompt engineering, tool calling, performance, security, UX

---

## Appendix: File Reference

### Core Flow Files
- `src/main.py` - FastAPI server entry point
- `src/agent_setup.py` - Agent initialization
- `src/chat_middleware.py` - Chat handler wrapper
- `src/custom_tools.py` - Custom tools (GenerateSqlTool, ConditionalRunSqlTool)

### RAG and Vector Store
- `src/pinecone_vector_store.py` - Pinecone integration
- `src/training_pipeline.py` - Schema extraction and training
- `src/documentation_loader.py` - Documentation loading
- `src/upload_enhanced_docs.py` - Documentation upload

### Database and SQL
- `src/clickhouse_runner.py` - ClickHouse SQL execution
- `src/sql_validator.py` - Read-only SQL validation

### Configuration and Logging
- `src/config.py` - Configuration management
- `src/system_prompt_builder.py` - System prompt builder
- `src/conversation_logger.py` - Conversation logging
- `src/log_config.py` - Logging configuration

### Metabase Integration
- `generate_metabase_descriptions.py` - Generate LLM descriptions
- `upload_metabase_queries.py` - Upload Metabase queries

### Utilities
- `src/user_resolver.py` - User resolution
- `inspect_pinecone.py` - Pinecone inspection tool
