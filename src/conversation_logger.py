"""
Conversation logger for capturing complete chat transcripts.

This module logs all user messages, agent responses, tool calls, and conversation context
to JSON files for analysis and debugging.
"""

import json
import logging
import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from src.log_config import LOGS_DIR

# IST timezone (UTC+5:30)
IST = ZoneInfo("Asia/Kolkata")

# Conversation logs directory
CONVERSATION_LOGS_DIR = LOGS_DIR / "conversations"
CONVERSATION_LOGS_DIR.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger(__name__)
# Ensure conversation logger logs at INFO level
logger.setLevel(logging.INFO)


class ConversationLogger:
    """
    Logger for capturing complete conversation transcripts.
    
    Thread-safe logging of conversations to JSON files.
    """
    
    def __init__(self):
        """Initialize conversation logger."""
        self._lock = threading.Lock()
        self._conversations: Dict[str, Dict] = {}
        # Track file paths for each conversation to update same file
        self._conversation_file_paths: Dict[str, Path] = {}
    
    @staticmethod
    def _get_ist_now() -> datetime:
        """Get current time in IST timezone."""
        return datetime.now(IST)
    
    @staticmethod
    def _get_ist_isoformat() -> str:
        """Get current time in IST as ISO format string."""
        return ConversationLogger._get_ist_now().isoformat()
        
    def start_conversation(
        self,
        conversation_id: Optional[str] = None,
        user_id: Optional[str] = None,
        user_email: Optional[str] = None,
        metadata: Optional[Dict] = None
    ) -> str:
        """
        Start a new conversation.
        
        Args:
            conversation_id: Optional conversation ID. If None, generates UUID.
            user_id: Optional user ID
            user_email: Optional user email
            metadata: Optional metadata dictionary
            
        Returns:
            Conversation ID
        """
        if conversation_id is None:
            conversation_id = str(uuid4())
        
        with self._lock:
            started_at = self._get_ist_isoformat()
            self._conversations[conversation_id] = {
                "conversation_id": conversation_id,
                "user_id": user_id,
                "user_email": user_email,
                "started_at": started_at,
                "messages": [],
                "tool_calls": [],
                "metadata": metadata or {}
            }
            # Store the file path for this conversation (based on started_at timestamp)
            # Format: 20260315_093303 (replace T with underscore, remove colons/dashes, remove microseconds)
            timestamp_str = started_at.replace(":", "").replace("-", "").replace("T", "_").split(".")[0]
            conv_id_short = conversation_id[:8]
            filename = f"conversation_{timestamp_str}_{conv_id_short}.json"
            self._conversation_file_paths[conversation_id] = CONVERSATION_LOGS_DIR / filename
        
        logger.info(f"Started conversation: {conversation_id}")
        logger.info(f"Active conversations count: {len(self._conversations)}")
        return conversation_id
    
    def log_user_message(
        self,
        conversation_id: str,
        message: str,
        metadata: Optional[Dict] = None
    ):
        """
        Log a user message.
        
        Args:
            conversation_id: Conversation ID
            message: User message text
            metadata: Optional metadata
        """
        with self._lock:
            if conversation_id not in self._conversations:
                # Auto-start conversation if not started
                self.start_conversation(conversation_id)
            
            message_entry = {
                "type": "user",
                "message": message,
                "timestamp": self._get_ist_isoformat(),
                "metadata": metadata or {}
            }
            
            self._conversations[conversation_id]["messages"].append(message_entry)
        
        logger.debug(f"Logged user message in conversation {conversation_id} (total messages: {len(self._conversations[conversation_id]['messages'])})")
    
    def log_agent_response(
        self,
        conversation_id: str,
        response: str,
        metadata: Optional[Dict] = None
    ):
        """
        Log an agent response.
        
        Args:
            conversation_id: Conversation ID
            response: Agent response text
            metadata: Optional metadata
        """
        with self._lock:
            if conversation_id not in self._conversations:
                logger.warning(f"Conversation {conversation_id} not found, creating new one")
                self.start_conversation(conversation_id)
            
            message_entry = {
                "type": "agent",
                "message": response,
                "timestamp": self._get_ist_isoformat(),
                "metadata": metadata or {}
            }
            
            self._conversations[conversation_id]["messages"].append(message_entry)
        
        logger.debug(f"Logged agent response in conversation {conversation_id} (total messages: {len(self._conversations[conversation_id]['messages'])})")
    
    def log_tool_call(
        self,
        conversation_id: str,
        tool_name: str,
        tool_args: Dict,
        tool_result: Optional[Any] = None,
        tool_error: Optional[str] = None,
        metadata: Optional[Dict] = None
    ):
        """
        Log a tool call.
        
        Args:
            conversation_id: Conversation ID
            tool_name: Name of the tool called
            tool_args: Tool arguments
            tool_result: Tool result (will be serialized)
            tool_error: Error message if tool failed
            metadata: Optional metadata
        """
        with self._lock:
            if conversation_id not in self._conversations:
                logger.warning(f"Conversation {conversation_id} not found, creating new one")
                self.start_conversation(conversation_id)
            
            # Serialize tool result (handle non-serializable objects)
            serialized_result = None
            if tool_result is not None:
                try:
                    if hasattr(tool_result, 'dict'):
                        serialized_result = tool_result.dict()
                    elif hasattr(tool_result, '__dict__'):
                        serialized_result = str(tool_result)
                    else:
                        serialized_result = tool_result
                except Exception as e:
                    serialized_result = f"<Error serializing result: {str(e)}>"
            
            tool_entry = {
                "tool_name": tool_name,
                "tool_args": tool_args,
                "tool_result": serialized_result,
                "tool_error": tool_error,
                "timestamp": self._get_ist_isoformat(),
                "metadata": metadata or {}
            }
            
            self._conversations[conversation_id]["tool_calls"].append(tool_entry)
        
        logger.debug(f"Logged tool call {tool_name} in conversation {conversation_id} (total tool calls: {len(self._conversations[conversation_id]['tool_calls'])})")
    
    def end_conversation(
        self,
        conversation_id: str,
        save: bool = True
    ) -> Optional[Dict]:
        """
        End a conversation and optionally save it to file.
        
        Args:
            conversation_id: Conversation ID
            save: Whether to save conversation to file
            
        Returns:
            Conversation data dictionary if saved, None otherwise
        """
        with self._lock:
            if conversation_id not in self._conversations:
                logger.warning(f"Conversation {conversation_id} not found")
                return None
            
            conversation = self._conversations[conversation_id]
            conversation["ended_at"] = self._get_ist_isoformat()
            conversation["message_count"] = len(conversation["messages"])
            conversation["tool_call_count"] = len(conversation["tool_calls"])
            
            if save:
                # Use the stored filepath for this conversation
                filepath = self._conversation_file_paths.get(conversation_id)
                saved_path = self._save_conversation(conversation, filepath)
                logger.info(f"Saved conversation {conversation_id} to {saved_path}")
            
            # Remove from memory and file path tracking after saving
            del self._conversations[conversation_id]
            if conversation_id in self._conversation_file_paths:
                del self._conversation_file_paths[conversation_id]
            
            return conversation
    
    def _save_conversation(self, conversation: Dict, filepath: Optional[Path] = None) -> Path:
        """
        Save conversation to JSON file.
        
        Args:
            conversation: Conversation data dictionary
            filepath: Optional filepath. If None, uses the stored path for this conversation.
            
        Returns:
            Path to saved file
        """
        try:
            conversation_id = conversation["conversation_id"]
            
            # Use provided filepath or get the stored one for this conversation
            if filepath is None:
                with self._lock:
                    filepath = self._conversation_file_paths.get(conversation_id)
                    if filepath is None:
                        # Fallback: create filename from started_at timestamp
                        started_at = conversation.get("started_at", self._get_ist_isoformat())
                        # Format: 20260315_093303 (replace T with underscore, remove colons/dashes, remove microseconds)
                        timestamp_str = started_at.replace(":", "").replace("-", "").replace("T", "_").split(".")[0]
                        conv_id_short = conversation_id[:8]
                        filename = f"conversation_{timestamp_str}_{conv_id_short}.json"
                        filepath = CONVERSATION_LOGS_DIR / filename
                        self._conversation_file_paths[conversation_id] = filepath
            
            # Save to file (overwrite existing file)
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(conversation, f, indent=2, ensure_ascii=False, default=str)
            
            logger.info(f"Saved conversation {conversation_id} to {filepath}")
            return filepath
        except Exception as e:
            logger.error(f"Error saving conversation {conversation.get('conversation_id', 'unknown')}: {str(e)}", exc_info=True)
            raise
    
    def get_conversation(self, conversation_id: str) -> Optional[Dict]:
        """
        Get conversation data (without removing it).
        
        Args:
            conversation_id: Conversation ID
            
        Returns:
            Conversation data dictionary or None
        """
        with self._lock:
            return self._conversations.get(conversation_id)
    
    def save_conversation(self, conversation_id: str, keep_in_memory: bool = True) -> Optional[Path]:
        """
        Save a conversation to file without ending it.
        
        Useful for real-time logging during active conversations.
        
        Args:
            conversation_id: Conversation ID to save
            keep_in_memory: If True, keeps conversation in memory after saving
            
        Returns:
            Path to saved file, or None if conversation not found
        """
        with self._lock:
            if conversation_id not in self._conversations:
                logger.warning(f"Conversation {conversation_id} not found for saving")
                return None
            
            # Create a copy for saving (don't modify original)
            conversation = self._conversations[conversation_id].copy()
            conversation["message_count"] = len(conversation["messages"])
            conversation["tool_call_count"] = len(conversation["tool_calls"])
            # Don't set ended_at since conversation is still active
        
        try:
            # Use the stored filepath for this conversation to update the same file
            with self._lock:
                filepath = self._conversation_file_paths.get(conversation_id)
            saved_path = self._save_conversation(conversation, filepath)
            logger.info(f"Saved active conversation {conversation_id} to {saved_path} (keep_in_memory={keep_in_memory}, messages={conversation.get('message_count', 0)}, tool_calls={conversation.get('tool_call_count', 0)})")
            return saved_path
        except Exception as e:
            logger.error(f"Error saving conversation {conversation_id}: {str(e)}", exc_info=True)
            return None
    
    def save_all_conversations(self):
        """Save all active conversations to files."""
        with self._lock:
            conversation_ids = list(self._conversations.keys())
            count = len(conversation_ids)
        
        if count == 0:
            logger.info("No active conversations to save")
            return
        
        logger.info(f"Saving {count} active conversation(s)...")
        saved_count = 0
        for conv_id in conversation_ids:
            try:
                self.end_conversation(conv_id, save=True)
                saved_count += 1
            except Exception as e:
                logger.error(f"Error saving conversation {conv_id}: {str(e)}", exc_info=True)
        
        logger.info(f"Successfully saved {saved_count}/{count} conversation(s)")


# Global conversation logger instance
conversation_logger = ConversationLogger()
