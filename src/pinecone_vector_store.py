"""Custom Pinecone vector store implementation for DDL/documentation storage.

This is NOT a Vanna interface - it's a custom class for storing DDL statements,
documentation, and question-SQL pairs for RAG context retrieval.
"""

import pandas as pd
import uuid
import time
import hashlib
import os
import logging
from typing import List, Optional, Dict, Any
from pinecone import Pinecone, ServerlessSpec, Vector
from openai import OpenAI
from src.config import Config


class PineconeVectorStore:
    """
    Custom Pinecone vector store for storing DDL/documentation.
    
    This is separate from Vanna's AgentMemory interface which is for
    tool usage patterns. This store is used by GenerateSqlTool for RAG.
    """
    
    def __init__(self, config: Optional[dict] = None):
        """
        Initialize Pinecone vector store.
        
        Args:
            config: Optional configuration dict. If None, uses Config class values.
        """
        if config is None:
            config = Config.get_pinecone_config()
        
        self.api_key = config["api_key"]
        self.index_name = config["index_name"]
        self.namespace = config.get("namespace", "")
        self.embedding_model = Config.EMBEDDING_MODEL
        self.logger = logging.getLogger(__name__)
        
        # Initialize Pinecone client
        self.pc = Pinecone(api_key=self.api_key)
        
        # Initialize OpenAI client for embeddings
        self.openai_client = OpenAI(api_key=Config.OPENAI_API_KEY)
        
        # Initialize Anthropic client for LLM descriptions (if available)
        self.anthropic_client = None
        if Config.ANTHROPIC_API_KEY:
            try:
                from anthropic import Anthropic
                self.anthropic_client = Anthropic(api_key=Config.ANTHROPIC_API_KEY)
            except ImportError:
                pass
        
        # Get or create index
        self.index = self._get_or_create_index()
    
    def _get_or_create_index(self):
        """Get existing index or create a new one."""
        # Check if index exists
        existing_indexes = [idx.name for idx in self.pc.list_indexes()]
        
        if self.index_name in existing_indexes:
            return self.pc.Index(self.index_name)
        else:
            # Create new index with 1536 dimensions (for text-embedding-3-small)
            dimensions = 1536
            
            # Determine cloud and region from environment
            if "gcp" in Config.PINECONE_ENVIRONMENT.lower():
                cloud = "gcp"
                region = Config.PINECONE_ENVIRONMENT.replace("-gcp", "").replace("_", "-")
            else:
                cloud = "aws"
                region = Config.PINECONE_ENVIRONMENT if Config.PINECONE_ENVIRONMENT else "us-east-1"
            
            self.pc.create_index(
                name=self.index_name,
                dimension=dimensions,
                metric="cosine",
                spec=ServerlessSpec(
                    cloud=cloud,
                    region=region
                )
            )
            return self.pc.Index(self.index_name)
    
    def _generate_embedding(self, text: str) -> List[float]:
        """Generate embedding for text using OpenAI."""
        try:
            response = self.openai_client.embeddings.create(
                model=self.embedding_model,
                input=text
            )
            return response.data[0].embedding
        except Exception as e:
            raise RuntimeError(f"Failed to generate embedding: {str(e)}")

    def _build_retrieval_filter(self, vector_type: str) -> Dict[str, Any]:
        """
        Build Pinecone metadata filter for retrieval.

        Applies type filter always. Applies table allowlist filter when available.
        """
        filter_obj: Dict[str, Any] = {"type": {"$eq": vector_type}}
        allowed_tables = Config.get_rag_table_allowlist()
        if allowed_tables:
            filter_obj["table_name"] = {"$in": allowed_tables}
            self.logger.info(
                "Applying RAG table allowlist filter for '%s' with %d tables",
                vector_type,
                len(allowed_tables),
            )
        else:
            self.logger.warning(
                "RAG table allowlist unavailable/empty. Using type-only filter for '%s'.",
                vector_type,
            )
        return filter_obj
    
    def add_ddl(self, ddl: str, **kwargs) -> str:
        """
        Add DDL statement to vector store with content-based deduplication.
        
        Uses MD5 hash of content as vector ID to prevent duplicates.
        If same DDL is uploaded again, it will update the existing vector.
        
        Args:
            ddl: DDL statement string
            **kwargs: Additional metadata (e.g., table_name, database)
            
        Returns:
            ID of the stored DDL (content-based hash)
        """
        # Generate deterministic ID from content hash
        content_hash = hashlib.md5(ddl.encode()).hexdigest()
        doc_id = f"ddl_{content_hash}"
        
        embedding = self._generate_embedding(ddl)
        
        metadata = {
            "type": "ddl",
            "ddl": ddl,
            "timestamp": time.time(),
            **kwargs
        }
        
        vector = Vector(id=doc_id, values=embedding, metadata=metadata)
        upsert_params = {"vectors": [vector]}
        if self.namespace:
            upsert_params["namespace"] = self.namespace
        self.index.upsert(**upsert_params)
        return doc_id
    
    def add_documentation(self, doc: str, **kwargs) -> str:
        """
        Add documentation to vector store with content-based deduplication.
        
        Uses MD5 hash of content as vector ID to prevent duplicates.
        If same documentation is uploaded again, it will update the existing vector.
        
        Args:
            doc: Documentation string
            **kwargs: Additional metadata (e.g., table_name, file_name, source_type)
                - table_name: Name of the table this documentation describes
                - file_name: Original filename of the documentation
                - source_type: Type of documentation (e.g., "enhanced_schema_doc")
            
        Returns:
            ID of the stored documentation (content-based hash)
        """
        # Generate deterministic ID from content hash
        content_hash = hashlib.md5(doc.encode()).hexdigest()
        doc_id = f"doc_{content_hash}"
        
        embedding = self._generate_embedding(doc)
        
        metadata = {
            "type": "documentation",
            "documentation": doc,
            "timestamp": time.time(),
            **kwargs
        }
        
        vector = Vector(id=doc_id, values=embedding, metadata=metadata)
        upsert_params = {"vectors": [vector]}
        if self.namespace:
            upsert_params["namespace"] = self.namespace
        self.index.upsert(**upsert_params)
        return doc_id

    def add_lc_business_context_client(
        self,
        client_id: str,
        client_name: str,
        business_context: str,
        **kwargs
    ) -> str:
        """
        Add lc_business_context vector for a single client record.

        Args:
            client_id: Stable client identifier from source CSV
            client_name: Canonical client name from source CSV
            business_context: Embedded text (strict format):
                "Client: <client_name>\\nClient_ID: <client_id>"
            **kwargs: Additional metadata (e.g., source_file, row_number)

        Returns:
            Deterministic vector ID for this client record
        """
        normalized_client_id = str(client_id).strip()
        normalized_client_name = str(client_name).strip()
        if not normalized_client_id:
            raise ValueError("client_id is required for lc_business_context vectors")
        if not normalized_client_name:
            raise ValueError("client_name is required for lc_business_context vectors")
        if not business_context or not str(business_context).strip():
            raise ValueError("business_context text is required")

        doc_id = f"lc_bc_client_{normalized_client_id}"
        embedding = self._generate_embedding(business_context)

        metadata = {
            "type": "lc_business_context",
            "subtype": "lc_client_name_id",
            "lc_client_name_id": normalized_client_id,
            "client_id": normalized_client_id,
            "client_name": normalized_client_name,
            "business_context": business_context,
            "timestamp": time.time(),
            **kwargs
        }

        vector = Vector(id=doc_id, values=embedding, metadata=metadata)
        upsert_params = {"vectors": [vector]}
        if self.namespace:
            upsert_params["namespace"] = self.namespace
        self.index.upsert(**upsert_params)
        return doc_id
    
    def get_documentation_by_table(self, table_name: str, top_k: int = 5) -> List[str]:
        """
        Retrieve documentation filtered by table name.
        
        Args:
            table_name: Name of the table to get documentation for
            top_k: Maximum number of results to return
            
        Returns:
            List of documentation strings for the specified table
        """
        # Query with filter for table_name
        query_params = {
            "top_k": top_k,
            "filter": {
                "type": {"$eq": "documentation"},
                "table_name": {"$eq": table_name}
            },
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        
        results = self.index.query(**query_params)
        
        docs = []
        for match in results.matches:
            if "documentation" in match.metadata:
                docs.append(match.metadata["documentation"])
        
        return docs
    
    def add_question_sql(self, question: str, sql: str, **kwargs) -> str:
        """
        Add question-SQL pair to vector store.
        
        Args:
            question: Natural language question
            sql: SQL query string
            **kwargs: Additional metadata
            
        Returns:
            ID of the stored question-SQL pair
        """
        doc_id = str(uuid.uuid4())
        # Use question for embedding as it's what we'll search for
        embedding = self._generate_embedding(question)
        
        metadata = {
            "type": "question_sql",
            "question": question,
            "sql": sql,
            "timestamp": time.time(),
            **kwargs
        }
        
        vector = Vector(id=doc_id, values=embedding, metadata=metadata)
        upsert_params = {"vectors": [vector]}
        if self.namespace:
            upsert_params["namespace"] = self.namespace
        self.index.upsert(**upsert_params)
        return doc_id
    
    def get_related_ddl(self, question: str, top_k: int = 5) -> List[str]:
        """
        Retrieve relevant DDL statements for a question.
        
        Args:
            question: Natural language question
            top_k: Number of results to return
            
        Returns:
            List of DDL strings
        """
        query_embedding = self._generate_embedding(question)
        
        query_params = {
            "vector": query_embedding,
            "top_k": top_k,
            "filter": self._build_retrieval_filter("ddl"),
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        results = self.index.query(**query_params)
        
        ddls = []
        for match in results.matches:
            if "ddl" in match.metadata:
                ddls.append(match.metadata["ddl"])
        
        return ddls
    
    def get_related_documentation(self, question: str, top_k: int = 5) -> List[str]:
        """
        Retrieve relevant documentation for a question.
        
        Args:
            question: Natural language question
            top_k: Number of results to return
            
        Returns:
            List of documentation strings
        """
        query_embedding = self._generate_embedding(question)
        
        query_params = {
            "vector": query_embedding,
            "top_k": top_k,
            "filter": self._build_retrieval_filter("documentation"),
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        results = self.index.query(**query_params)
        
        docs = []
        for match in results.matches:
            if "documentation" in match.metadata:
                docs.append(match.metadata["documentation"])
        
        return docs
    
    def get_similar_question_sql(self, question: str, top_k: int = 5) -> List[Dict[str, str]]:
        """
        Retrieve similar question-SQL pairs.
        
        Args:
            question: Natural language question
            top_k: Number of results to return
            
        Returns:
            List of dictionaries with 'question' and 'sql' keys
        """
        query_embedding = self._generate_embedding(question)
        
        query_params = {
            "vector": query_embedding,
            "top_k": top_k,
            "filter": {"type": {"$eq": "question_sql"}},
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        results = self.index.query(**query_params)
        
        pairs = []
        for match in results.matches:
            if "question" in match.metadata and "sql" in match.metadata:
                pairs.append({
                    "question": match.metadata["question"],
                    "sql": match.metadata["sql"]
                })
        
        return pairs

    def get_related_lc_business_context_with_details(
        self,
        question: str,
        top_k: int = 3,
        subtype: str = "lc_client_name_id"
    ) -> List[Dict]:
        """
        Retrieve relevant lc_business_context vectors with full match details.

        Args:
            question: Natural language question
            top_k: Number of results to return
            subtype: Metadata subtype to isolate context family

        Returns:
            List of dictionaries with business context and match details.
        """
        query_embedding = self._generate_embedding(question)

        query_params = {
            "vector": query_embedding,
            "top_k": top_k,
            "filter": {
                "type": {"$eq": "lc_business_context"},
                "subtype": {"$eq": subtype},
            },
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        results = self.index.query(**query_params)

        from src.config import Config

        contexts = []
        for match in results.matches:
            context_content = match.metadata.get("business_context", "")
            full_length = len(context_content)

            if Config.LOG_FULL_CONTENT:
                preview = context_content
            else:
                preview_length = Config.LOG_PREVIEW_LENGTH
                preview = context_content[:preview_length] + "..." if full_length > preview_length else context_content

            contexts.append({
                "business_context": context_content,
                "vector_id": match.id,
                "similarity": float(match.score),
                "subtype": match.metadata.get("subtype", ""),
                "lc_client_name_id": match.metadata.get("lc_client_name_id", ""),
                "client_id": match.metadata.get("client_id", ""),
                "client_name": match.metadata.get("client_name", ""),
                "source_file": match.metadata.get("source_file", ""),
                "timestamp": match.metadata.get("timestamp", 0),
                "preview": preview,
                "full_length": full_length,
                "is_preview": not Config.LOG_FULL_CONTENT and full_length > Config.LOG_PREVIEW_LENGTH
            })

        return contexts
    
    def get_related_ddl_with_details(self, question: str, top_k: int = 5) -> List[Dict]:
        """
        Retrieve relevant DDL statements with full match details.
        
        Args:
            question: Natural language question
            top_k: Number of results to return
            
        Returns:
            List of dictionaries with DDL content and match details:
            {
                "ddl": str,  # Full DDL content
                "vector_id": str,  # Pinecone vector ID
                "similarity": float,  # Similarity score (0-1)
                "table_name": str,  # Optional table name
                "database": str,  # Optional database name
                "timestamp": float,  # Upload timestamp
                "preview": str,  # Preview of DDL (first N chars)
                "full_length": int  # Full content length
            }
        """
        query_embedding = self._generate_embedding(question)
        
        query_params = {
            "vector": query_embedding,
            "top_k": top_k,
            "filter": self._build_retrieval_filter("ddl"),
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        results = self.index.query(**query_params)
        
        from src.config import Config
        
        ddls_with_details = []
        for match in results.matches:
            if "ddl" in match.metadata:
                ddl_content = match.metadata["ddl"]
                full_length = len(ddl_content)
                
                # Create preview if not logging full content
                if Config.LOG_FULL_CONTENT:
                    preview = ddl_content
                else:
                    preview_length = Config.LOG_PREVIEW_LENGTH
                    preview = ddl_content[:preview_length] + "..." if full_length > preview_length else ddl_content
                
                ddls_with_details.append({
                    "ddl": ddl_content,
                    "vector_id": match.id,
                    "similarity": float(match.score),
                    "table_name": match.metadata.get("table_name", ""),
                    "database": match.metadata.get("database", ""),
                    "timestamp": match.metadata.get("timestamp", 0),
                    "preview": preview,
                    "full_length": full_length,
                    "is_preview": not Config.LOG_FULL_CONTENT and full_length > Config.LOG_PREVIEW_LENGTH
                })
        
        return ddls_with_details
    
    def get_related_documentation_with_details(self, question: str, top_k: int = 5) -> List[Dict]:
        """
        Retrieve relevant documentation with full match details.
        
        Args:
            question: Natural language question
            top_k: Number of results to return
            
        Returns:
            List of dictionaries with documentation content and match details:
            {
                "documentation": str,  # Full documentation content
                "vector_id": str,  # Pinecone vector ID
                "similarity": float,  # Similarity score (0-1)
                "table_name": str,  # Optional table name
                "file_name": str,  # Optional file name
                "source_type": str,  # Optional source type
                "timestamp": float,  # Upload timestamp
                "preview": str,  # Preview of documentation (first N chars)
                "full_length": int  # Full content length
            }
        """
        query_embedding = self._generate_embedding(question)
        
        query_params = {
            "vector": query_embedding,
            "top_k": top_k,
            "filter": self._build_retrieval_filter("documentation"),
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        results = self.index.query(**query_params)
        
        from src.config import Config
        
        docs_with_details = []
        for match in results.matches:
            if "documentation" in match.metadata:
                doc_content = match.metadata["documentation"]
                full_length = len(doc_content)
                
                # Create preview if not logging full content
                if Config.LOG_FULL_CONTENT:
                    preview = doc_content
                else:
                    preview_length = Config.LOG_PREVIEW_LENGTH
                    preview = doc_content[:preview_length] + "..." if full_length > preview_length else doc_content
                
                docs_with_details.append({
                    "documentation": doc_content,
                    "vector_id": match.id,
                    "similarity": float(match.score),
                    "table_name": match.metadata.get("table_name", ""),
                    "file_name": match.metadata.get("file_name", ""),
                    "source_type": match.metadata.get("source_type", ""),
                    "timestamp": match.metadata.get("timestamp", 0),
                    "preview": preview,
                    "full_length": full_length,
                    "is_preview": not Config.LOG_FULL_CONTENT and full_length > preview_length
                })
        
        return docs_with_details
    
    def get_similar_question_sql_with_details(self, question: str, top_k: int = 5) -> List[Dict]:
        """
        Retrieve similar question-SQL pairs with full match details.
        
        Args:
            question: Natural language question
            top_k: Number of results to return
            
        Returns:
            List of dictionaries with question-SQL pairs and match details:
            {
                "question": str,  # Question text
                "sql": str,  # Full SQL query
                "vector_id": str,  # Pinecone vector ID
                "similarity": float,  # Similarity score (0-1)
                "card_id": int,  # Optional Metabase card ID
                "metabase_url": str,  # Optional Metabase URL
                "location": str,  # Optional location
                "source": str,  # Source (e.g., "metabase")
                "timestamp": float,  # Upload timestamp
                "sql_preview": str,  # Preview of SQL (first N chars)
                "full_length": int  # Full SQL length
            }
        """
        query_embedding = self._generate_embedding(question)
        
        query_params = {
            "vector": query_embedding,
            "top_k": top_k,
            "filter": {"type": {"$eq": "question_sql"}},
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        results = self.index.query(**query_params)
        
        from src.config import Config
        
        pairs_with_details = []
        for match in results.matches:
            if "question" in match.metadata and "sql" in match.metadata:
                sql_content = match.metadata["sql"]
                full_length = len(sql_content)
                
                # Create preview if not logging full content
                if Config.LOG_FULL_CONTENT:
                    sql_preview = sql_content
                else:
                    preview_length = Config.LOG_PREVIEW_LENGTH
                    sql_preview = sql_content[:preview_length] + "..." if full_length > preview_length else sql_content
                
                pair_detail = {
                    "question": match.metadata["question"],
                    "sql": sql_content,
                    "vector_id": match.id,
                    "similarity": float(match.score),
                    "timestamp": match.metadata.get("timestamp", 0),
                    "sql_preview": sql_preview,
                    "full_length": full_length,
                    "is_preview": not Config.LOG_FULL_CONTENT and full_length > preview_length
                }
                
                # Add Metabase-specific fields if present
                if "card_id" in match.metadata:
                    pair_detail["card_id"] = match.metadata["card_id"]
                if "metabase_url" in match.metadata:
                    pair_detail["metabase_url"] = match.metadata["metabase_url"]
                if "location" in match.metadata:
                    pair_detail["location"] = match.metadata["location"]
                if "source" in match.metadata:
                    pair_detail["source"] = match.metadata["source"]
                
                pairs_with_details.append(pair_detail)
        
        return pairs_with_details
    
    def get_vector_by_id(self, vector_id: str) -> Optional[Dict]:
        """
        Retrieve full vector content by ID from Pinecone.
        
        Useful for retrieving full content when only preview is logged.
        
        Args:
            vector_id: Pinecone vector ID
            
        Returns:
            Dictionary with vector data or None if not found:
            {
                "vector_id": str,
                "metadata": dict,  # Full metadata
                "full_content": str,  # Full DDL/documentation/SQL content
                "type": str  # Type of vector (ddl/documentation/question_sql)
            }
        """
        fetch_params = {
            "ids": [vector_id],
            "include_metadata": True
        }
        if self.namespace:
            fetch_params["namespace"] = self.namespace
        
        try:
            results = self.index.fetch(**fetch_params)
            if vector_id in results.vectors:
                vector = results.vectors[vector_id]
                metadata = vector.metadata
                
                # Extract full content based on type
                full_content = (
                    metadata.get("ddl") or 
                    metadata.get("documentation") or
                    metadata.get("sql") or
                    metadata.get("business_context") or
                    ""
                )
                
                return {
                    "vector_id": vector_id,
                    "metadata": metadata,
                    "full_content": full_content,
                    "type": metadata.get("type", "unknown")
                }
        except Exception as e:
            logging.getLogger(__name__).error(f"Error fetching vector {vector_id}: {str(e)}")
        
        return None
    
    def _generate_llm_description(self, title: str, sql: str) -> str:
        """
        Generate descriptive text from Metabase query title and SQL using LLM.
        
        Args:
            title: Metabase query title
            sql: SQL query string
            
        Returns:
            LLM-generated descriptive text
        """
        if not self.anthropic_client:
            raise RuntimeError("Anthropic client not available. Please set ANTHROPIC_API_KEY.")
        
        # Truncate SQL if too long (keep first 1000 chars)
        sql_preview = sql[:1000] + "..." if len(sql) > 1000 else sql
        
        prompt = f"""Given this Metabase query title and SQL, generate a descriptive natural language question that explains what this query does.

Title: {title}

SQL:
{sql_preview}

Generate a 2-3 sentence description that explains:
- What data this query retrieves
- What it calculates or shows
- Key filters or groupings

Format: "This query shows [what] by [how], including [details], filtered by [conditions]."

Description:"""
        
        try:
            response = self.anthropic_client.messages.create(
                model="claude-sonnet-4-5",
                max_tokens=200,
                messages=[
                    {"role": "user", "content": prompt}
                ]
            )
            description = response.content[0].text.strip()
            return description
        except Exception as e:
            raise RuntimeError(f"Failed to generate LLM description: {str(e)}")
    
    def add_metabase_query(
        self, 
        title: str, 
        metabase_url: str,
        card_id: int,
        enhanced_description: str,
        location: str = "",
        columns: Optional[str] = None,
        sql_preview: Optional[str] = None,
        **kwargs
    ) -> str:
        """
        Add Metabase query with combined title + enhanced description to vector store.
        Stores ONE vector as type 'metabase_question' for user-question matching.
        
        Args:
            title: Metabase query title
            metabase_url: URL to Metabase query
            card_id: Metabase card ID
            enhanced_description: LLM-generated description of the query
            location: Collection/folder location
            columns: JSON-encoded list of column names
            sql_preview: Truncated SQL for reference
            **kwargs: Additional metadata
            
        Returns:
            Vector ID of the stored query
        """
        combined_text = f"{title}. {enhanced_description}"
        embedding = self._generate_embedding(combined_text)
        doc_id = f"metabase_{card_id}"
        
        metadata = {
            "type": "metabase_question",
            "question": title,
            "enhanced_description": enhanced_description,
            "columns": columns or "",
            "sql_preview": sql_preview or "",
            "metabase_url": metabase_url,
            "card_id": card_id,
            "location": location,
            "timestamp": time.time(),
            **kwargs
        }
        
        vector = Vector(id=doc_id, values=embedding, metadata=metadata)
        upsert_params = {"vectors": [vector]}
        if self.namespace:
            upsert_params["namespace"] = self.namespace
        self.index.upsert(**upsert_params)
        
        return doc_id
    
    def find_metabase_match(
        self, 
        user_question: str, 
        similarity_threshold: Optional[float] = None,
        debug: bool = False
    ) -> Optional[Dict]:
        """
        Find matching Metabase query for user question.
        
        Matches against combined title + description embeddings.
        
        Args:
            user_question: User's natural language question
            similarity_threshold: Similarity threshold for matching (default: Config.METABASE_LLM_MATCH_THRESHOLD)
            debug: If True, logs detailed match information
            
        Returns:
            Dictionary with match details if found, None otherwise
            Format: {
                "question": str,  # Original title
                "enhanced_description": str,
                "columns": str,  # JSON-encoded list
                "sql_preview": str,
                "metabase_url": str,
                "card_id": int,
                "location": str,
                "similarity": float
            }
        """
        import logging
        logger = logging.getLogger(__name__)
        
        if similarity_threshold is None:
            similarity_threshold = Config.METABASE_LLM_MATCH_THRESHOLD
        
        user_embedding = self._generate_embedding(user_question)
        
        query_params = {
            "vector": user_embedding,
            "top_k": 5,
            "filter": {
                "type": {"$eq": "metabase_question"}
            },
            "include_metadata": True
        }
        if self.namespace:
            query_params["namespace"] = self.namespace
        
        results = self.index.query(**query_params)
        
        # Log all matches for debugging
        if results.matches:
            if debug:
                logger.info(f"   Found {len(results.matches)} Metabase query matches:")
                for i, match in enumerate(results.matches, 1):
                    similarity = match.score
                    question = match.metadata.get("question", "")
                    card_id = match.metadata.get("card_id", "")
                    desc = match.metadata.get("enhanced_description", "")[:100] if match.metadata.get("enhanced_description") else "N/A"
                    logger.info(f"      {i}. Similarity: {similarity:.3f} | Card ID: {card_id} | Question: {question[:60]}...")
                    if debug and i == 1:
                        logger.debug(f"         Description: {desc}...")
            
            # Check if top match meets threshold
            match = results.matches[0]
            similarity = match.score
            
            if similarity >= similarity_threshold:
                if debug:
                    logger.info(f"   ✅ Top match meets threshold ({similarity:.3f} >= {similarity_threshold})")
                return {
                    "question": match.metadata.get("question", ""),
                    "enhanced_description": match.metadata.get("enhanced_description", ""),
                    "columns": match.metadata.get("columns", ""),
                    "sql_preview": match.metadata.get("sql_preview", ""),
                    "metabase_url": match.metadata.get("metabase_url", ""),
                    "card_id": match.metadata.get("card_id"),
                    "location": match.metadata.get("location", ""),
                    "similarity": float(similarity)
                }
            else:
                if debug:
                    logger.warning(f"   ⚠️  Top match below threshold ({similarity:.3f} < {similarity_threshold})")
                    logger.info(f"   Threshold: {similarity_threshold}, Top match similarity: {similarity:.3f}")
                return {
                    "question": match.metadata.get("question", ""),
                    "enhanced_description": match.metadata.get("enhanced_description", ""),
                    "columns": match.metadata.get("columns", ""),
                    "sql_preview": match.metadata.get("sql_preview", ""),
                    "metabase_url": match.metadata.get("metabase_url", ""),
                    "card_id": match.metadata.get("card_id"),
                    "location": match.metadata.get("location", ""),
                    "similarity": float(similarity),
                    "below_threshold": True
                }
        else:
            logger.warning(f"   ⚠️  No Metabase queries found in Pinecone (check if queries were uploaded)")
        
        return None