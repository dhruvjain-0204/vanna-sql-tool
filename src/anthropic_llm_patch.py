"""Patch Anthropic LLM service to add detailed logging."""

import logging
import json
from vanna.integrations.anthropic import AnthropicLlmService

# Use the same logger as the Anthropic integration
logger = logging.getLogger('vanna.integrations.anthropic')

# Store original methods
_original_build_payload = None
_original_send_request = None

def patch_anthropic_llm():
    """Patch Anthropic LLM service to log payloads."""
    global _original_build_payload, _original_send_request
    
    if _original_build_payload is None:
        _original_build_payload = AnthropicLlmService._build_payload
        _original_send_request = AnthropicLlmService.send_request
    
    def logged_build_payload(self, request):
        """Log the payload being built."""
        payload = _original_build_payload(self, request)
        
        logger.info("=" * 60)
        logger.info("ANTHROPIC API PAYLOAD")
        logger.info("=" * 60)
        logger.info(json.dumps(payload, indent=2, default=str))
        logger.info("=" * 60)
        
        # Check tools
        if "tools" in payload:
            logger.info(f"\n✅ Tools included: {len(payload['tools'])} tools")
            for tool in payload["tools"]:
                logger.info(f"   Tool: {tool['name']}")
                logger.info(f"   Description: {tool.get('description', '')[:100]}...")
                schema = tool.get('input_schema', {})
                logger.info(f"   Schema properties: {list(schema.get('properties', {}).keys())}")
        else:
            logger.warning("\n❌ NO TOOLS in payload!")
        
        if "tool_choice" in payload:
            logger.info(f"\n✅ tool_choice: {payload['tool_choice']}")
        else:
            logger.warning("\n❌ NO tool_choice in payload!")
        
        return payload
    
    async def logged_send_request(self, request):
        """Log the response."""
        logger.info("\nSending request to Anthropic API...")
        
        # Get the raw response by calling the API directly
        payload = self._build_payload(request)
        resp = self._client.messages.create(**payload)
        
        # Log raw response
        logger.info("=" * 60)
        logger.info("RAW ANTHROPIC API RESPONSE")
        logger.info("=" * 60)
        logger.info(f"Response type: {type(resp)}")
        logger.info(f"Response content type: {type(getattr(resp, 'content', None))}")
        
        # Log content blocks
        content_list = getattr(resp, "content", []) or []
        logger.info(f"Content blocks: {len(content_list)}")
        for i, block in enumerate(content_list):
            btype = getattr(block, "type", None) or (block.get("type") if isinstance(block, dict) else None)
            logger.info(f"  Block {i}: type={btype}")
            if btype == "text":
                text = getattr(block, "text", None) or (block.get("text") if isinstance(block, dict) else None)
                logger.info(f"    Text preview: {str(text)[:200] if text else 'None'}...")
            elif btype == "tool_use":
                name = getattr(block, "name", None) or (block.get("name") if isinstance(block, dict) else None)
                logger.info(f"    Tool use: {name}")
        
        logger.info("=" * 60)
        
        # Now call original to get parsed response
        response = await _original_send_request(self, request)
        
        logger.info("=" * 60)
        logger.info("PARSED RESPONSE")
        logger.info("=" * 60)
        logger.info(f"Content: {response.content[:200] if response.content else 'None'}...")
        logger.info(f"Tool calls: {len(response.tool_calls) if response.tool_calls else 0}")
        if response.tool_calls:
            for tc in response.tool_calls:
                logger.info(f"   Tool call: {tc.name} with args: {tc.arguments}")
        logger.info("=" * 60)
        
        return response
    
    # Apply patches
    AnthropicLlmService._build_payload = logged_build_payload
    AnthropicLlmService.send_request = logged_send_request
    
    logger.info("Anthropic LLM service patched for logging")
