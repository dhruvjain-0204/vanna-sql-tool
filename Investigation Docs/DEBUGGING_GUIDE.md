# Debugging Guide: Verifying Pinecone DDL Retrieval

This guide will help you step-by-step verify that the agent is using DDLs from Pinecone.

## Step 1: Test Direct Tool Execution

First, verify that GenerateSqlTool can retrieve DDLs when called directly:

```bash
cd "E:\Cursor Files\vanna_tool_git"
.\venv\Scripts\python.exe debug_direct_tool.py
```

**Logs are saved to:** `logs/debug/debug_direct_tool_YYYYMMDD_HHMMSS.log`

**To view latest log:**
```bash
.\venv\Scripts\python.exe view_latest_logs.py
```

**What to look for in the log file:**
- ✅ Logs showing "Retrieved X DDL statements"
- ✅ DDL preview in logs
- ✅ SQL generated in response
- ❌ If you see "NO DDLs retrieved", Pinecone retrieval is failing

## Step 2: Test Agent Tool Invocation

Test if the agent calls GenerateSqlTool when you ask questions:

```bash
cd "E:\Cursor Files\vanna_tool_git"
.\venv\Scripts\python.exe test_tool_invocation.py
```

**Logs are saved to:** `logs/test/test_tool_invocation_YYYYMMDD_HHMMSS.log`

**To view latest log:**
```bash
.\venv\Scripts\python.exe view_latest_logs.py
```

**What to look for in the log file:**
- ✅ Logs showing "🔧 GenerateSqlTool.execute() CALLED"
- ✅ Logs showing DDL retrieval
- ✅ SQL/schema in the response
- ❌ If you DON'T see "GenerateSqlTool.execute() CALLED", the agent isn't calling the tool

## Step 3: Test with Server Running

1. Start the server:
```bash
cd "E:\Cursor Files\vanna_tool_git"
.\venv\Scripts\python.exe -m src.main
```

**Server logs are saved to:** `logs/server/server_YYYYMMDD_HHMMSS.log`

2. Open browser to `http://localhost:8000`

3. Ask a question like:
   - "what tables do we have?"
   - "show me the schema for conversations table"
   - "i want a sql script to get the total number of conversations for account id 135"

4. Check the log file for:
   - ✅ "🔧 GenerateSqlTool.execute() CALLED"
   - ✅ "Retrieved X DDL statements"
   - ✅ DDL previews

**To view latest server log:**
```bash
.\venv\Scripts\python.exe view_latest_logs.py
```

## Troubleshooting

### Issue: No "GenerateSqlTool.execute() CALLED" logs

**Problem:** The agent is not calling GenerateSqlTool.

**Possible causes:**
1. Tool description not clear enough for LLM
2. System prompt not emphasizing tool usage
3. LLM choosing to answer directly instead of using tool

**Solutions:**
- Check `src/system_prompt_builder.py` - ensure it emphasizes tool usage
- Check `src/custom_tools.py` - ensure tool description is explicit
- Try more explicit questions like "use generate_sql tool to show me tables"

### Issue: "NO DDLs retrieved" logs

**Problem:** Pinecone retrieval is failing.

**Possible causes:**
1. Wrong namespace
2. No DDLs stored in Pinecone
3. Query not matching stored DDLs

**Solutions:**
- Run `test_pinecone_inspect.py` to see what's in Pinecone
- Check namespace matches in `.env` and `PineconeVectorStore`
- Verify training pipeline ran successfully

### Issue: DDLs retrieved but not in response

**Problem:** DDLs are retrieved but LLM isn't using them.

**Possible causes:**
1. Prompt not including DDLs properly
2. LLM ignoring DDL context
3. DDLs not relevant to question

**Solutions:**
- Check `_build_prompt` method in `GenerateSqlTool`
- Verify DDLs are actually in the prompt (check logs)
- Try more specific questions matching table names in DDLs

## Log File Locations

All logs are saved in the `logs/` directory:
- `logs/debug/` - Debug script logs
- `logs/test/` - Test script logs  
- `logs/server/` - Server logs

Use `view_latest_logs.py` to quickly find the latest log files.

## Expected Log Output

When working correctly, you should see in the log file:

```
2024-01-XX XX:XX:XX - src.custom_tools - INFO - ============================================================
2024-01-XX XX:XX:XX - src.custom_tools - INFO - 🔧 GenerateSqlTool.execute() CALLED
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    Question: what tables do we have?
2024-01-XX XX:XX:XX - src.custom_tools - INFO - ============================================================
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    Step 1: Retrieving DDLs from Pinecone...
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    ✅ Retrieved 5 DDL statements
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    Step 2: Retrieving documentation...
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    ✅ Retrieved 0 documentation chunks
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    Step 3: Retrieving similar Q-SQL pairs...
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    ✅ Retrieved 0 similar Q-SQL pairs
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    Step 4: Building prompt with context...
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    ✅ Built prompt (XXXX chars)
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    ✅ DDLs are included in prompt
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    Step 5: Calling LLM to generate SQL...
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    ✅ LLM response received (XXX chars)
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    Step 6: SQL cleaned
2024-01-XX XX:XX:XX - src.custom_tools - INFO -    ✅ Tool execution completed successfully
```

## Next Steps

After running these tests, share the logs and we can identify the exact issue!
