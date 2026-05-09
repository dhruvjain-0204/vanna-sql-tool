# Investigation Results: Why Anthropic Isn't Returning tool_use Blocks

## ✅ Key Finding: Anthropic IS Returning tool_use Blocks!

### Evidence from Raw API Response Test

From `logs/test/test_raw_anthropic_response_20260206_154249.log`:

1. **Line 39:** `Stop reason: tool_use` ✅
   - Anthropic API confirms it's using tool calling

2. **Line 41:** `Content blocks: 2`
   - Block 0: TextBlock with text content
   - Block 1: **ToolUseBlock** ✅

3. **Line 54:** `✅ TOOL_USE BLOCK FOUND!`
   - Tool name: `generate_sql`
   - Tool ID: `toolu_01812Yb49EZKUzPhuaMdXtJr`
   - Input: `{"user_question": "What tables do we have?"}` ✅

4. **Line 65:** `Parsed tool calls: 1` ✅
   - The parser correctly identifies the tool call

5. **Line 66:** `Tool call: generate_sql with args: {'user_question': 'What tables do we have?'}` ✅
   - Arguments are correctly parsed

## ❌ The Real Issue: Streaming vs Non-Streaming

### Problem Identified

The agent uses **streaming by default** (`stream_responses: bool = Field(default=True)` in `config.py`).

When streaming:
1. Text content is streamed first (including any XML text the LLM generates)
2. Tool_use blocks are only emitted at the end after streaming completes
3. The agent might be processing/displaying the text content before tool_use blocks are processed

### Evidence

From `logs/test/test_agent_tool_execution_20260206_154403.log`:
- Line 17-21: Shows XML text `<function_calls><invoke name="generate_sql">`
- This is the text content being streamed
- But tool_use blocks should be in the final message

### Why Tools Aren't Executing

Even though tool_use blocks are being parsed correctly, the agent's streaming handler might not be:
1. Waiting for the final message with tool_use blocks
2. Properly extracting tool_use blocks from the stream
3. Executing tools after streaming completes

## Next Steps

1. **Check streaming handler** - Verify `_handle_streaming_response` properly extracts tool_use blocks
2. **Test with streaming disabled** - Set `stream_responses=False` to see if tools execute
3. **Fix streaming handler** - Ensure tool_use blocks trigger tool execution

## Conclusion

**Anthropic IS working correctly** - it's returning tool_use blocks as expected. The issue is in how the agent handles streaming responses with tool calls.
