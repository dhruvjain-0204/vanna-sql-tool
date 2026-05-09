# Conversation Logging

## Overview

The Vanna SQL Tool now includes enhanced conversation logging that captures complete chat transcripts, including user messages, agent responses, and tool calls. This enables analysis, debugging, and auditing of all interactions with the agent.

## Features

- **Complete Transcripts**: Captures all user messages and agent responses
- **Tool Call Logging**: Records all tool invocations with arguments and results
- **Pinecone Retrieval Logging**: Logs all RAG context retrieved from Pinecone (DDLs, documentation, Q-SQL pairs) with similarity scores and vector IDs
- **Prompt Logging**: Logs the prompt sent to LLM (preview or full content)
- **Metadata Tracking**: Includes timestamps, user information, and conversation context
- **Thread-Safe**: Safe for concurrent conversations
- **Automatic Saving**: Conversations are saved to JSON files automatically
- **Configurable Content**: Choose between previews (default) or full content logging

## Storage Location

Conversations are saved to:
```
logs/conversations/conversation_YYYYMMDD_HHMMSS_<id>.json
```

## Conversation File Format

Each conversation file contains:

```json
{
  "conversation_id": "uuid",
  "user_id": "user123",
  "user_email": "user@example.com",
  "started_at": "2026-03-10T12:00:00",
  "ended_at": "2026-03-10T12:05:00",
  "message_count": 10,
  "tool_call_count": 5,
  "messages": [
    {
      "type": "user",
      "message": "Show me bot CSAT scores",
      "timestamp": "2026-03-10T12:00:01",
      "metadata": {}
    },
    {
      "type": "agent",
      "message": "Here's the SQL query...",
      "timestamp": "2026-03-10T12:00:05",
      "metadata": {}
    }
  ],
  "tool_calls": [
    {
      "tool_name": "generate_sql",
      "tool_args": {
        "user_question": "Show me bot CSAT scores"
      },
      "tool_result": {
        "sql": "SELECT ...",
        "success": true,
        "metabase_match": false
      },
      "timestamp": "2026-03-10T12:00:02",
      "metadata": {
        "rag_mode": "both",
        "ddl_count": 5,
        "doc_count": 5,
        "similar_pairs_count": 5,
        "pinecone_retrievals": {
          "ddls": [
            {
              "vector_id": "ddl_abc123...",
              "similarity": 0.87,
              "table_name": "postgres_hd_csat_survey_responses_raw",
              "database": "datawarehouse",
              "preview": "CREATE TABLE datawarehouse...",
              "full_length": 5234,
              "is_preview": true
            }
          ],
          "documentation": [
            {
              "vector_id": "doc_xyz789...",
              "similarity": 0.82,
              "table_name": "postgres_hd_csat_survey_responses_raw",
              "file_name": "csat_survey_responses.md",
              "preview": "This table stores customer satisfaction...",
              "full_length": 3456,
              "is_preview": true
            }
          ],
          "similar_pairs": [
            {
              "vector_id": "metabase_2395",
              "similarity": 0.85,
              "question": "No Utterance Found",
              "sql_preview": "SELECT gd.account_id...",
              "card_id": 2395,
              "metabase_url": "https://metabase.limechat.ai/question/2395",
              "full_length": 1234,
              "is_preview": true
            }
          ]
        },
        "prompt_preview": "You are a SQL expert for ClickHouse database...",
        "prompt_length": 62068
      }
    }
  ],
  "metadata": {
    "group_memberships": ["users"]
  }
}
```

## Performance Impact

- **Minimal Overhead**: ~3-5ms per message
- **Non-Blocking**: Uses async file I/O
- **Disk Space**: 
  - Preview mode: ~2-10KB per message (1M messages ≈ 2-10GB)
  - Full content mode: ~10-50KB per message (1M messages ≈ 10-50GB)

## Configuration

Conversation logging is enabled by default. Configure via environment variables:

```bash
# Log full content (default: false, uses previews)
LOG_FULL_CONTENT=true

# Preview length in characters (default: 300)
LOG_PREVIEW_LENGTH=500
```

**Preview Mode (Default)**:
- Logs first 300 characters of each Pinecone retrieval
- Includes `vector_id` to fetch full content later
- Smaller log files, faster writes
- Recommended for production

**Full Content Mode**:
- Logs complete DDL/documentation/SQL content
- No need to fetch from Pinecone later
- Larger log files, slower writes
- Useful for deep debugging

## Shutdown Behavior

On server shutdown, all active conversations are automatically saved to ensure no data loss.

## Usage

Conversations are automatically logged when:
1. User sends a message through the chat interface
2. Agent responds with SQL or Metabase links
3. Tools are called (generate_sql, etc.)
4. Errors occur during tool execution

## Viewing Conversations

To view conversation logs:

```bash
# List all conversation files
ls logs/conversations/

# View a specific conversation
cat logs/conversations/conversation_20260310_120000_abc123.json | jq

# Search conversations for specific queries
grep -r "bot CSAT" logs/conversations/
```

## Privacy Considerations

- Conversation logs contain user messages and may include sensitive data
- Consider implementing log rotation and retention policies
- Ensure compliance with data privacy regulations (GDPR, etc.)
- Logs are stored locally by default

## Retrieving Full Content from Pinecone

When previews are logged, you can retrieve full content using the `vector_id`:

```python
from src.pinecone_vector_store import PineconeVectorStore

vector_store = PineconeVectorStore()
full_content = vector_store.get_vector_by_id("ddl_abc123...")

# Returns:
# {
#   "vector_id": "ddl_abc123...",
#   "metadata": {...},
#   "full_content": "CREATE TABLE ...",
#   "type": "ddl"
# }
```

## Future Enhancements

Potential improvements:
- Database storage for better querying
- Log rotation and retention policies
- Conversation search and analytics
- Export functionality
- Privacy filters for sensitive data
- Automatic full content retrieval utility
