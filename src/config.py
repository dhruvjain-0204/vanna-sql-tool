"""Configuration management for environment variables."""

import os
import logging
from pathlib import Path
from typing import List, Optional
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Config:
    """Configuration class for loading and validating environment variables."""
    
    # Anthropic Configuration
    ANTHROPIC_API_KEY: str = os.getenv("ANTHROPIC_API_KEY", "")
    
    # Pinecone Configuration
    PINECONE_API_KEY: str = os.getenv("PINECONE_API_KEY", "")
    PINECONE_INDEX_NAME: str = os.getenv("PINECONE_INDEX_NAME", "")
    PINECONE_ENVIRONMENT: str = os.getenv("PINECONE_ENVIRONMENT", "us-east1-gcp")
    PINECONE_NAMESPACE: str = os.getenv("PINECONE_NAMESPACE", "")
    
    # OpenAI Configuration (for embeddings)
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    EMBEDDING_MODEL: str = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    
    # ClickHouse Configuration
    CLICKHOUSE_HOST: str = os.getenv("CLICKHOUSE_HOST", "")
    CLICKHOUSE_PORT: int = int(os.getenv("CLICKHOUSE_PORT", "8123"))
    CLICKHOUSE_USER: str = os.getenv("CLICKHOUSE_USER", "")
    CLICKHOUSE_PASSWORD: str = os.getenv("CLICKHOUSE_PASSWORD", "")
    CLICKHOUSE_DATABASE: str = os.getenv("CLICKHOUSE_DATABASE", "")
    
    # Application Configuration
    EXECUTION_MODE: bool = os.getenv("EXECUTION_MODE", "false").lower() == "true"
    SERVER_HOST: str = os.getenv("SERVER_HOST", "0.0.0.0")
    SERVER_PORT: int = int(os.getenv("SERVER_PORT", "8000"))
    
    # RAG Context Configuration
    # Comma-separated vector types. Supported values:
    # - "ddl"
    # - "documentation"
    # - "question_sql"
    # - "lc_business_context"
    # Example: "ddl,documentation" or "ddl,documentation,question_sql,lc_business_context"
    # Legacy alias "both" is supported and maps to "ddl,documentation".
    RAG_CONTEXT_MODE: str = os.getenv("RAG_CONTEXT_MODE", "ddl,documentation").lower()
    
    # Metabase Matching Configuration
    # Similarity threshold for matching user queries to Metabase queries
    # - LLM description matching threshold (primary): default 0.85
    # - Title matching threshold (fallback): default 0.80
    METABASE_LLM_MATCH_THRESHOLD: float = float(os.getenv("METABASE_LLM_MATCH_THRESHOLD", "0.85"))
    METABASE_TITLE_MATCH_THRESHOLD: float = float(os.getenv("METABASE_TITLE_MATCH_THRESHOLD", "0.80"))
    
    # Conversation Logging Configuration
    # Whether to log full content (True) or previews only (False) in conversation logs
    # Previews are 200-500 characters, full content can be large (1-20KB per chunk)
    LOG_FULL_CONTENT: bool = os.getenv("LOG_FULL_CONTENT", "false").lower() == "true"
    LOG_PREVIEW_LENGTH: int = int(os.getenv("LOG_PREVIEW_LENGTH", "300"))  # Characters for previews

    # RAG retrieval table filtering
    # Path is resolved relative to project root when not absolute.
    RAG_TABLE_ALLOWLIST_PATH: str = os.getenv(
        "RAG_TABLE_ALLOWLIST_PATH", "data/rag_table_allowlist.txt"
    )
    # If true and allowlist is missing/empty, fail fast.
    # If false, fall back to type-only retrieval with warning logs.
    RAG_TABLE_FILTER_STRICT: bool = os.getenv(
        "RAG_TABLE_FILTER_STRICT", "false"
    ).lower() == "true"

    _rag_table_allowlist_cache: Optional[List[str]] = None
    
    @classmethod
    def validate_rag_context_mode(cls) -> None:
        """Validate RAG_CONTEXT_MODE contains only allowed vector types."""
        # Normalize legacy alias
        mode = cls.RAG_CONTEXT_MODE.strip().lower()
        if mode == "both":
            mode = "ddl,documentation"

        valid_types = {"ddl", "documentation", "question_sql", "lc_business_context"}
        mode_types = {part.strip() for part in mode.split(",") if part.strip()}

        if not mode_types:
            raise ValueError(
                "Invalid RAG_CONTEXT_MODE: empty value. "
                "Use a comma-separated list like 'ddl,documentation'."
            )

        invalid = sorted(mode_types - valid_types)
        if invalid:
            raise ValueError(
                f"Invalid RAG_CONTEXT_MODE values: {', '.join(invalid)}. "
                f"Allowed values: {', '.join(sorted(valid_types))}"
            )

    @classmethod
    def get_rag_context_types(cls) -> set[str]:
        """
        Return normalized RAG vector types from RAG_CONTEXT_MODE.

        Returns:
            Set of enabled vector types, e.g. {"ddl", "documentation"}.
        """
        mode = cls.RAG_CONTEXT_MODE.strip().lower()
        if mode == "both":
            mode = "ddl,documentation"
        return {part.strip() for part in mode.split(",") if part.strip()}

    @classmethod
    def _resolve_allowlist_path(cls) -> Path:
        path = Path(cls.RAG_TABLE_ALLOWLIST_PATH)
        if path.is_absolute():
            return path
        project_root = Path(__file__).resolve().parent.parent
        return project_root / path

    @classmethod
    def get_rag_table_allowlist(cls) -> List[str]:
        """
        Load and normalize allowed table names for retrieval-time filtering.

        Returns:
            Ordered list of unique table names. If strict mode is disabled and the
            file is missing/empty, returns an empty list (caller should fallback).
        """
        if cls._rag_table_allowlist_cache is not None:
            return cls._rag_table_allowlist_cache

        logger = logging.getLogger(__name__)
        allowlist_path = cls._resolve_allowlist_path()

        if not allowlist_path.exists():
            msg = f"RAG table allowlist file not found: {allowlist_path}"
            if cls.RAG_TABLE_FILTER_STRICT:
                raise ValueError(msg)
            logger.warning("%s. Falling back to type-only retrieval.", msg)
            cls._rag_table_allowlist_cache = []
            return cls._rag_table_allowlist_cache

        tables: List[str] = []
        seen = set()
        with allowlist_path.open("r", encoding="utf-8") as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line not in seen:
                    seen.add(line)
                    tables.append(line)

        if not tables:
            msg = f"RAG table allowlist is empty: {allowlist_path}"
            if cls.RAG_TABLE_FILTER_STRICT:
                raise ValueError(msg)
            logger.warning("%s. Falling back to type-only retrieval.", msg)

        cls._rag_table_allowlist_cache = tables
        return cls._rag_table_allowlist_cache
    
    @classmethod
    def validate(cls) -> None:
        """Validate that all required configuration is present."""
        required_vars = {
            "ANTHROPIC_API_KEY": cls.ANTHROPIC_API_KEY,
            "PINECONE_API_KEY": cls.PINECONE_API_KEY,
            "PINECONE_INDEX_NAME": cls.PINECONE_INDEX_NAME,
            "OPENAI_API_KEY": cls.OPENAI_API_KEY,
            "CLICKHOUSE_HOST": cls.CLICKHOUSE_HOST,
            "CLICKHOUSE_USER": cls.CLICKHOUSE_USER,
            "CLICKHOUSE_PASSWORD": cls.CLICKHOUSE_PASSWORD,
            "CLICKHOUSE_DATABASE": cls.CLICKHOUSE_DATABASE,
        }
        
        missing = [var for var, value in required_vars.items() if not value]
        
        if missing:
            raise ValueError(
                f"Missing required environment variables: {', '.join(missing)}\n"
                "Please check your .env file or set these environment variables."
            )
        
        # Validate RAG_CONTEXT_MODE
        cls.validate_rag_context_mode()
    
    @classmethod
    def get_clickhouse_config(cls) -> dict:
        """Get ClickHouse configuration as a dictionary."""
        return {
            "host": cls.CLICKHOUSE_HOST,
            "port": cls.CLICKHOUSE_PORT,
            "user": cls.CLICKHOUSE_USER,
            "password": cls.CLICKHOUSE_PASSWORD,
            "database": cls.CLICKHOUSE_DATABASE,
        }
    
    @classmethod
    def get_pinecone_config(cls) -> dict:
        """Get Pinecone configuration as a dictionary."""
        return {
            "api_key": cls.PINECONE_API_KEY,
            "index_name": cls.PINECONE_INDEX_NAME,
            "environment": cls.PINECONE_ENVIRONMENT,
            "namespace": cls.PINECONE_NAMESPACE,
        }
