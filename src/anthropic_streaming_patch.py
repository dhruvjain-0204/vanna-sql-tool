"""Patch Anthropic streaming to log final message details."""

import logging

logger = logging.getLogger('vanna.integrations.anthropic')

def patch_anthropic_streaming():
    """Patch Anthropic streaming to log final message."""
    from vanna.integrations.anthropic import AnthropicLlmService
    
    original_stream = AnthropicLlmService.stream_request
    
    async def debug_stream_request(self, request):
        """Debug streaming with final message logging."""
        payload = self._build_payload(request)
        
        logger.info("=" * 60)
        logger.info("ANTHROPIC STREAMING - DEBUG")
        logger.info("=" * 60)
        logger.info(f"Payload has tools: {'tools' in payload}")
        logger.info(f"Tool count: {len(payload.get('tools', []))}")
        logger.info(f"tool_choice: {payload.get('tool_choice')}")
        
        with self._client.messages.stream(**payload) as stream:
            chunk_count = 0
            for text in stream.text_stream:
                chunk_count += 1
                if text:
                    yield await self._create_stream_chunk(content=text)
            
            final = stream.get_final_message()
            
            logger.info("\n" + "=" * 60)
            logger.info("FINAL MESSAGE FROM ANTHROPIC")
            logger.info("=" * 60)
            logger.info(f"Stop reason: {getattr(final, 'stop_reason', None)}")
            logger.info(f"Content blocks: {len(getattr(final, 'content', []) or [])}")
            
            content_list = getattr(final, "content", []) or []
            for i, block in enumerate(content_list):
                btype = getattr(block, "type", None) or (block.get("type") if isinstance(block, dict) else None)
                logger.info(f"  Block {i}: type={btype}")
                if btype == "tool_use":
                    name = getattr(block, "name", None) or (block.get("name") if isinstance(block, dict) else None)
                    logger.info(f"    ✅ TOOL_USE BLOCK: {name}")
            
            _, tool_calls = self._parse_message_content(final)
            logger.info(f"\nParsed tool_calls: {len(tool_calls) if tool_calls else 0}")
            if tool_calls:
                for tc in tool_calls:
                    logger.info(f"  Tool: {tc.name}, Args: {tc.arguments}")
            logger.info("=" * 60)
            
            # Now yield the final chunks
            if tool_calls:
                yield await self._create_stream_chunk(
                    tool_calls=tool_calls,
                    finish_reason=getattr(final, "stop_reason", None),
                )
            else:
                yield await self._create_stream_chunk(
                    finish_reason=getattr(final, "stop_reason", None) or "stop"
                )
    
    # Helper to create stream chunks (need to import the right method)
    async def _create_stream_chunk(self, **kwargs):
        """Create a stream chunk."""
        from vanna.core.llm import LlmStreamChunk
        return LlmStreamChunk(**kwargs)
    
    AnthropicLlmService.stream_request = debug_stream_request
    AnthropicLlmService._create_stream_chunk = _create_stream_chunk
    
    logger.info("Anthropic streaming patched for debugging")
