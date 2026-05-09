# Root Cause Analysis: Why Tools Aren't Executing

## ✅ Confirmed Working

1. **Anthropic API**: Returns `tool_use` blocks correctly ✅
2. **Tool Schemas**: Properly formatted ✅
3. **Direct Streaming**: When calling `_handle_streaming_response` directly, tool_calls are accumulated ✅
4. **Payload Building**: When tools are in the request, they're included in the payload ✅

## ❌ The Problem

When `send_message` is called, the Anthropic payload is **missing `tools` and `tool_choice`** fields.

### Evidence

From `logs/test/vanna.integrations.anthropic_20260206_161032.log`:
- Line 2: Payload shows NO `tools` or `tool_choice` fields
- Line 3: Response contains XML text (`<function_calls>`) instead of `tool_use` blocks
- Line 3: `stop_reason='end_turn'` instead of `tool_use`

But when calling `_handle_streaming_response` directly:
- Payload includes `tools` and `tool_choice` ✅
- Response contains `tool_use` blocks ✅
- `stop_reason='tool_use'` ✅

## 🔍 Root Cause

The issue is that when `send_message` builds the LLM request, **`tool_schemas` is empty or None**, causing the payload to be built without tools.

### Why This Happens

Looking at `agent.py`:
1. Line 571: `tool_schemas = await self.tool_registry.get_schemas(user)`
2. Line 639-640: Passes `tool_schemas` to `_build_llm_request`
3. Line 1233: `tools=tool_schemas if tool_schemas else None`

If `tool_schemas` is empty, the request won't have tools, and Anthropic won't return `tool_use` blocks.

## 🔧 Solution

Need to verify why `tool_registry.get_schemas(user)` returns empty when called through `send_message` but returns tools when called directly.

Possible causes:
1. User object differs between direct call and `send_message`
2. Tool registry state differs
3. Access control filtering out all tools
4. Timing issue with tool registration

## Next Steps

1. Add logging to `tool_registry.get_schemas()` to see what it returns
2. Compare user objects between direct call and `send_message`
3. Check if tools are registered before `send_message` is called
4. Verify tool access control isn't filtering out all tools
