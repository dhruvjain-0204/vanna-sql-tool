"""
Chat middleware for intercepting and logging chat messages.

This module wraps the Vanna ChatHandler to capture all chat interactions
for conversation logging.
"""

import logging
import threading
import uuid
from typing import Optional, Dict, Any, AsyncGenerator

from vanna.servers.base import ChatHandler, ChatRequest, ChatStreamChunk

from src.conversation_logger import conversation_logger

logger = logging.getLogger(__name__)

# Thread-local storage for conversation ID
# Note: In async contexts, this may not persist across await points,
# but tools handle missing conversation_id gracefully
_thread_local = threading.local()


class LoggingChatHandler(ChatHandler):
    """
    Wrapper around ChatHandler that logs all conversations.
    
    Intercepts chat messages and responses to capture complete transcripts.
    This overrides handle_stream() which is called by FastAPI routes.
    """
    
    def __init__(self, agent):
        """Initialize logging chat handler."""
        super().__init__(agent)
        logger.info("Initialized LoggingChatHandler for conversation logging")
    
    async def handle_stream(
        self, request: ChatRequest
    ) -> AsyncGenerator[ChatStreamChunk, None]:
        """
        Stream chat responses with conversation logging.
        
        This is the method called by FastAPI routes for streaming chat.
        It intercepts the request, logs it, streams the response, and logs it.
        
        Args:
            request: ChatRequest object containing message and metadata
            
        Yields:
            ChatStreamChunk objects for streaming to client
        """
        logger.info("LoggingChatHandler.handle_stream() called")
        
        # Generate or use existing conversation ID
        conversation_id = request.conversation_id or self._generate_conversation_id()
        request_id = request.request_id or str(uuid.uuid4())
        
        # Store conversation ID in thread-local storage for tool access
        # Note: May not persist in async contexts, but tools handle this gracefully
        try:
            _thread_local.conversation_id = conversation_id
        except Exception as e:
            logger.debug(f"Could not set thread-local conversation_id: {str(e)}")
        
        # Extract user information from request context
        user_id = "unknown"
        user_email = None
        metadata: Dict[str, Any] = {}
        
        if request.request_context:
            try:
                # Try to resolve user from request context
                if hasattr(self.agent, 'user_resolver') and self.agent.user_resolver:
                    user = await self.agent.user_resolver.resolve_user(request.request_context)
                    if user:
                        user_id = user.id
                        user_email = getattr(user, 'email', None)
                        metadata["group_memberships"] = getattr(user, 'group_memberships', [])
            except Exception as e:
                logger.debug(f"Could not resolve user from request context: {str(e)}")
        
        # Merge with request metadata
        if request.metadata:
            metadata.update(request.metadata)
        
        # Ensure conversation exists
        try:
            if conversation_logger.get_conversation(conversation_id) is None:
                conversation_logger.start_conversation(
                    conversation_id=conversation_id,
                    user_id=user_id,
                    user_email=user_email,
                    metadata=metadata
                )
                logger.info(f"Created new conversation {conversation_id} for user {user_id}")
        except Exception as e:
            logger.error(f"Failed to start conversation {conversation_id}: {str(e)}", exc_info=True)
        
        # Log user message
        try:
            logger.info(f"Logging user message to conversation {conversation_id}")
            conversation_logger.log_user_message(
                conversation_id=conversation_id,
                message=request.message,
                metadata=metadata
            )
        except Exception as e:
            logger.error(
                f"Failed to log user message for conversation {conversation_id}: {str(e)}",
                exc_info=True
            )
        
        # Collect full response for logging
        full_response_parts = []  # List to collect text parts
        chunks = []
        chunk_types = []  # Track chunk types for debugging
        
        try:
            # Stream response from parent handler
            # This calls self.agent.send_message() internally and yields ChatStreamChunk objects
            async for chunk in super().handle_stream(request):
                # Extract meaningful text content from chunk
                try:
                    if chunk.rich and isinstance(chunk.rich, dict):
                        # Get chunk type for debugging
                        chunk_type = chunk.rich.get("type") or chunk.rich.get("operation") or "unknown"
                        if chunk_type != "unknown":
                            chunk_types.append(str(chunk_type))
                        
                        # Extract content from data dictionary (where serialized components store their fields)
                        data = chunk.rich.get("data", {})
                        if isinstance(data, dict):
                            # Check for content in data dictionary (RichTextComponent stores content here)
                            content = data.get("content")
                            if content and isinstance(content, str) and content.strip():
                                full_response_parts.append(content.strip())
                        else:
                            # Fallback: check directly in rich dict (for backwards compatibility)
                            content = chunk.rich.get("content")
                            if content and isinstance(content, str) and content.strip():
                                full_response_parts.append(content.strip())
                except Exception as e:
                    # Silently continue if content extraction fails
                    logger.debug(f"Could not extract content from chunk: {str(e)}")
                
                chunks.append(chunk)
                # Yield chunk immediately to maintain streaming behavior
                yield chunk
            
            # Join text parts with double newlines for readability
            full_response = "\n\n".join(full_response_parts)
            
            # Log complete agent response after streaming completes
            try:
                if full_response.strip():
                    logger.info(
                        f"Logging agent response to conversation {conversation_id} "
                        f"(length: {len(full_response)}, chunks: {len(chunks)})"
                    )
                    conversation_logger.log_agent_response(
                        conversation_id=conversation_id,
                        response=full_response,
                        metadata={
                            "response_length": len(full_response),
                            "chunk_count": len(chunks),
                            "chunk_types": chunk_types[:10] if chunk_types else []  # Store first 10 chunk types for debugging
                        }
                    )
                else:
                    # Even if no text content, log that a response was generated
                    logger.info(
                        f"Logging agent response to conversation {conversation_id} "
                        f"(non-text response with {len(chunks)} chunks)"
                    )
                    conversation_logger.log_agent_response(
                        conversation_id=conversation_id,
                        response="<Non-text response>",
                        metadata={
                            "chunk_count": len(chunks),
                            "chunk_types": chunk_types,
                            "chunks_preview": [str(c)[:100] for c in chunks[:3]]
                        }
                    )
                
                # Real-time save: Save conversation after response (keeps it in memory)
                try:
                    conversation_logger.save_conversation(conversation_id, keep_in_memory=True)
                except Exception as save_error:
                    logger.debug(f"Failed to save conversation in real-time: {str(save_error)}")
            except Exception as log_error:
                logger.error(
                    f"Failed to log agent response for conversation {conversation_id}: {str(log_error)}",
                    exc_info=True
                )
        
        except Exception as e:
            logger.error(
                f"Error in handle_stream for conversation {conversation_id}: {str(e)}",
                exc_info=True
            )
            # Log error as agent response
            try:
                conversation_logger.log_agent_response(
                    conversation_id=conversation_id,
                    response=f"<Error: {str(e)}>",
                    metadata={"error": True, "error_message": str(e)}
                )
            except Exception:
                pass  # Don't fail if logging fails
            raise
