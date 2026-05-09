"""FastAPI server with default Vanna web UI."""

import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from vanna.servers.base import ChatHandler
from vanna.servers.fastapi.routes import register_chat_routes
from src.config import Config
from src.agent_setup import create_agent, update_execution_mode
from src.log_config import setup_server_logging, SERVER_LOGS_DIR
from src.chat_middleware import LoggingChatHandler
from src.conversation_logger import CONVERSATION_LOGS_DIR

# Configure logging to file and console
server_logger = setup_server_logging("server", include_console=True)

# Enable debug logging for tool calls (to file)
logging.getLogger('src.custom_tools').setLevel(logging.DEBUG)
logging.getLogger('vanna.core.agent').setLevel(logging.INFO)
# Enable INFO logging for conversation logger
logging.getLogger('src.conversation_logger').setLevel(logging.INFO)
logging.getLogger('src.chat_middleware').setLevel(logging.INFO)

# Add file handler for custom_tools logger so it logs to server logs
from src.log_config import setup_file_logging
custom_tools_logger = setup_file_logging('src.custom_tools', SERVER_LOGS_DIR, logging.DEBUG, include_console=False)
# Add file handlers for conversation logging
conversation_logger_instance = setup_file_logging('src.conversation_logger', SERVER_LOGS_DIR, logging.INFO, include_console=False)
chat_middleware_logger = setup_file_logging('src.chat_middleware', SERVER_LOGS_DIR, logging.INFO, include_console=False)

# Validate configuration
try:
    Config.validate()
except ValueError as e:
    print(f"Configuration error: {e}")
    print("Please check your .env file and ensure all required variables are set.")
    raise

# Create FastAPI app
app = FastAPI(title="Vanna SQL Tool", version="1.0.0")

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # In production, specify allowed origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Initialize agent
server_logger.info("Initializing Vanna agent...")
agent = create_agent()

# Log registered tools
import asyncio
from vanna.core.user import User
test_user = User(id="init", email="init@example.com", group_memberships=["users"])
tool_schemas = asyncio.run(agent.tool_registry.get_schemas(test_user))
server_logger.info(f"Registered tools: {[t.name for t in tool_schemas]}")
for tool in tool_schemas:
    if tool.name == "generate_sql":
        server_logger.info(f"  - {tool.name}: {tool.description[:100]}...")
server_logger.info(f"Server logs will be saved to: {SERVER_LOGS_DIR}")
server_logger.info(f"Conversation logs will be saved to: {CONVERSATION_LOGS_DIR}")

# Create logging chat handler (wraps ChatHandler to log conversations)
chat_handler = LoggingChatHandler(agent)
register_chat_routes(app, chat_handler, config={
    "dev_mode": False,
    "cdn_url": "https://img.vanna.ai/vanna-components.js"
})


# FastAPI shutdown event handler (works even if started with uvicorn directly)
@app.on_event("shutdown")
async def shutdown_event():
    """Save all conversations on server shutdown."""
    from src.conversation_logger import conversation_logger
    server_logger.info("Server shutting down. Saving all active conversations...")
    try:
        conversation_logger.save_all_conversations()
        server_logger.info("All conversations saved successfully.")
    except Exception as e:
        server_logger.error(f"Error saving conversations on shutdown: {str(e)}", exc_info=True)


# Health check endpoint
@app.get("/health")
async def health_check():
    """Health check endpoint."""
    # Check if training data exists
    from src.pinecone_vector_store import PineconeVectorStore
    try:
        vs = PineconeVectorStore()
        test_results = vs.get_related_ddl("test", top_k=1)
        has_training_data = len(test_results) > 0
    except Exception as e:
        has_training_data = False
    
    return {
        "status": "healthy",
        "execution_mode": Config.EXECUTION_MODE,
        "rag_context_mode": Config.RAG_CONTEXT_MODE,
        "clickhouse_connected": Config.CLICKHOUSE_HOST != "",
        "pinecone_configured": Config.PINECONE_INDEX_NAME != "",
        "has_training_data": has_training_data,
        "agent_ready": True
    }


# Execution mode toggle endpoint
class ExecutionModeRequest(BaseModel):
    """Request model for execution mode toggle."""
    enabled: bool


@app.post("/api/config/execution-mode")
async def toggle_execution_mode(request: ExecutionModeRequest):
    """
    Toggle SQL execution mode.
    
    Args:
        request: Execution mode request
        
    Returns:
        Updated execution mode status
    """
    try:
        update_execution_mode(agent, request.enabled)
        Config.EXECUTION_MODE = request.enabled
        
        return {
            "success": True,
            "execution_mode": Config.EXECUTION_MODE,
            "message": f"Execution mode set to {'enabled' if request.enabled else 'disabled'}"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/config/execution-mode")
async def get_execution_mode():
    """Get current execution mode."""
    return {
        "execution_mode": Config.EXECUTION_MODE
    }


# Debug endpoint to check active conversations
@app.get("/api/debug/conversations")
async def debug_conversations():
    """
    Debug endpoint to check active conversations.
    
    Useful for troubleshooting conversation logging.
    """
    from src.conversation_logger import conversation_logger
    
    with conversation_logger._lock:
        conv_ids = list(conversation_logger._conversations.keys())
        convs = {}
        for cid, conv in conversation_logger._conversations.items():
            convs[cid] = {
                "message_count": len(conv["messages"]),
                "tool_call_count": len(conv["tool_calls"]),
                "started_at": conv.get("started_at"),
                "user_id": conv.get("user_id"),
                "user_email": conv.get("user_email")
            }
    
    return {
        "active_conversations": len(conv_ids),
        "conversation_ids": conv_ids,
        "conversations": convs
    }


@app.get("/api/debug/metabase-match")
async def debug_metabase_match(question: str):
    """
    Debug endpoint to test Metabase query matching.
    
    Args:
        question: User question to match
        
    Returns:
        Matching results with similarity scores
    """
    from src.pinecone_vector_store import PineconeVectorStore
    from src.config import Config
    
    try:
        vector_store = PineconeVectorStore()
        
        # Get top 10 matches for debugging
        user_embedding = vector_store._generate_embedding(question)
        
        query_params = {
            "vector": user_embedding,
            "top_k": 10,
            "filter": {
                "type": {"$eq": "question_sql"},
                "source": {"$eq": "metabase"}
            },
            "include_metadata": True
        }
        if vector_store.namespace:
            query_params["namespace"] = vector_store.namespace
        
        results = vector_store.index.query(**query_params)
        
        matches = []
        for match in results.matches:
            matches.append({
                "similarity": float(match.score),
                "card_id": match.metadata.get("card_id"),
                "question": match.metadata.get("question", ""),
                "llm_description": (match.metadata.get("llm_description", "")[:200] + "...") if match.metadata.get("llm_description") else "N/A",
                "metabase_url": match.metadata.get("metabase_url", ""),
                "location": match.metadata.get("location", ""),
                "meets_threshold": match.score >= Config.METABASE_LLM_MATCH_THRESHOLD
            })
        
        return {
            "user_question": question,
            "threshold": Config.METABASE_LLM_MATCH_THRESHOLD,
            "total_matches": len(matches),
            "matches": matches
        }
    except Exception as e:
        server_logger.error(f"Error in metabase-match debug endpoint: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# Vanna routes are now registered via register_chat_routes above
# This automatically sets up:
# - GET / (web UI)
# - POST /api/vanna/v2/chat_sse (streaming chat endpoint)
# - POST /api/vanna/v2/chat_poll (polling endpoint)
# - WebSocket /api/vanna/v2/chat_websocket


if __name__ == "__main__":
    import uvicorn
    import atexit
    
    # Save conversations on shutdown
    def save_conversations_on_exit():
        from src.conversation_logger import conversation_logger
        conversation_logger.save_all_conversations()
        server_logger.info("Saved all active conversations on shutdown")
    
    atexit.register(save_conversations_on_exit)
    
    print(f"Starting Vanna SQL Tool server on {Config.SERVER_HOST}:{Config.SERVER_PORT}")
    print(f"Execution mode: {'ENABLED' if Config.EXECUTION_MODE else 'DISABLED'}")
    print(f"RAG Context Mode: {Config.RAG_CONTEXT_MODE.upper()}")
    print(f"Access web UI at: http://localhost:{Config.SERVER_PORT}")
    
    uvicorn.run(
        app,
        host=Config.SERVER_HOST,
        port=Config.SERVER_PORT,
        log_level="info"
    )
