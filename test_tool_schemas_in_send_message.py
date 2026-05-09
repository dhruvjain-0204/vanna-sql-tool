"""Test if tool_schemas are being retrieved correctly in send_message."""

import asyncio
import logging
from src.agent_setup import create_agent
from vanna.core.user.request_context import RequestContext
from src.log_config import setup_test_logging, TEST_LOGS_DIR, setup_file_logging

# Configure logging
logger = setup_test_logging("test_tool_schemas_in_send_message", include_console=False)
logging.getLogger('vanna.core.agent').setLevel(logging.DEBUG)
logging.getLogger('vanna.integrations.anthropic').setLevel(logging.DEBUG)
setup_file_logging('vanna.core.agent', TEST_LOGS_DIR, logging.DEBUG, include_console=False)
setup_file_logging('vanna.integrations.anthropic', TEST_LOGS_DIR, logging.DEBUG, include_console=False)

async def test_tool_schemas():
    """Test tool schemas in send_message."""
    logger.info("=" * 60)
    logger.info("DEBUG: Tool Schemas in send_message Test")
    logger.info("=" * 60)
    
    # Create agent
    agent = create_agent()
    
    # Patch _build_llm_request to log tool_schemas
    original_build = agent._build_llm_request
    
    async def logged_build(conversation, tool_schemas, user, system_prompt=None):
        """Log tool schemas."""
        logger.info("\n" + "=" * 60)
        logger.info("_build_llm_request CALLED")
        logger.info("=" * 60)
        logger.info(f"tool_schemas count: {len(tool_schemas) if tool_schemas else 0}")
        if tool_schemas:
            for ts in tool_schemas:
                logger.info(f"  Tool: {ts.name}")
        else:
            logger.warning("  ⚠️ NO TOOL_SCHEMAS!")
        
        request = await original_build(conversation, tool_schemas, user, system_prompt)
        
        logger.info(f"\nLlmRequest:")
        logger.info(f"  Tools: {len(request.tools) if request.tools else 0}")
        if request.tools:
            for tool in request.tools:
                logger.info(f"    Tool: {tool.name}")
        logger.info("=" * 60)
        
        return request
    
    agent._build_llm_request = logged_build
    
    # Patch _build_payload to log
    original_build_payload = agent.llm_service._build_payload
    
    def logged_build_payload(request):
        """Log payload."""
        payload = original_build_payload(request)
        
        logger.info("\n" + "=" * 60)
        logger.info("_build_payload RESULT")
        logger.info("=" * 60)
        logger.info(f"Has tools: {'tools' in payload}")
        logger.info(f"Tool count: {len(payload.get('tools', []))}")
        logger.info(f"tool_choice: {payload.get('tool_choice')}")
        logger.info("=" * 60)
        
        return payload
    
    agent.llm_service._build_payload = logged_build_payload
    
    # Create request context
    request_context = RequestContext(
        cookies={"vanna_email": "test@example.com"},
        headers={},
        remote_addr="127.0.0.1",
        metadata={}
    )
    
    logger.info("\n1. Calling send_message...")
    
    components = []
    async for component in agent.send_message(
        request_context=request_context,
        message="what tables do we have?",
        conversation_id="test-tool-schemas"
    ):
        components.append(component)
        if len(components) >= 3:
            break
    
    logger.info(f"\n2. Results:")
    logger.info(f"   Total components: {len(components)}")
    logger.info("=" * 60)

if __name__ == "__main__":
    asyncio.run(test_tool_schemas())
