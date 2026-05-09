"""Custom tools for SQL generation and execution."""

from typing import Type, Optional
from pydantic import BaseModel, Field
from vanna.core.tool import Tool, ToolContext, ToolResult
from vanna.components import UiComponent, SimpleTextComponent, RichTextComponent
from vanna.tools import RunSqlTool
from src.config import Config
from src.clickhouse_runner import ClickHouseRunner


class GenerateSqlToolArgs(BaseModel):
    """Arguments for GenerateSqlTool."""
    user_question: str = Field(description="The natural language question about the database schema, tables, columns, or SQL query to generate. Examples: 'What tables do we have?', 'Show me schema for conversations table', 'Generate SQL to count messages'")


class GenerateSqlTool(Tool[GenerateSqlToolArgs]):
    """
    Tool that generates SQL from natural language without executing it.
    Uses RAG to retrieve relevant schema/documentation from Pinecone.
    """
    
    def __init__(self, llm_service, vector_store):
        """
        Initialize GenerateSqlTool.
        
        Args:
            llm_service: LLM service for generating SQL
            vector_store: Vector store for retrieving context
        """
        self.llm_service = llm_service
        self.vector_store = vector_store
    
    @property
    def name(self) -> str:
        """Return tool name."""
        return "generate_sql"
    
    @property
    def description(self) -> str:
        """Return tool description."""
        return (
            "Generate SQL query for ClickHouse database from natural language question. "
            "Uses RAG to retrieve relevant database schema (DDL) from Pinecone vector store. "
            "Use this tool for ANY query about the database setup, database names, tables, columns, schema, or to generate SQL queries. "
            "The database is ClickHouse with databases: datawarehouse, default, pg_cdc. "
            "Do NOT use this tool for executing queries - use run_sql for that. "
            "ALWAYS use this tool when the user asks about which database, what tables, schema, or wants SQL generated."
        )
    
    @property
    def access_groups(self) -> list[str]:
        """Return access groups."""
        return ['users']
    
    def get_args_schema(self) -> Type[GenerateSqlToolArgs]:
        """Return arguments schema."""
        return GenerateSqlToolArgs
    
    async def execute(self, context: ToolContext, args: GenerateSqlToolArgs) -> ToolResult:
        """
        Execute SQL generation.
        
        Args:
            context: Tool context
            args: Tool arguments
            
        Returns:
            ToolResult with generated SQL
        """
        import logging
        logger = logging.getLogger(__name__)
        
        # Try to get conversation ID from context if available
        conversation_id = None
        try:
            from vanna.core.agent import get_current_conversation_id
            conversation_id = get_current_conversation_id()
        except (ImportError, AttributeError):
            pass
        
        logger.info("=" * 60)
        logger.info("🔧 GenerateSqlTool.execute() CALLED")
        logger.info(f"   Question: {args.user_question}")
        logger.info("=" * 60)
        
        try:
            # Check for Metabase match first (before generating SQL)
            logger.info("   Step 0: Checking for existing Metabase query match...")
            metabase_match = self.vector_store.find_metabase_match(args.user_question, debug=True)
            
            # Always log the top match, even if below threshold
            top_match_below_threshold = False
            if metabase_match:
                if metabase_match.get('below_threshold', False):
                    top_match_below_threshold = True
                    logger.info(f"   ⚠️  Top Metabase match below threshold (similarity: {metabase_match['similarity']:.3f})")
                    logger.info(f"   Top match - Card ID: {metabase_match.get('card_id', 'N/A')} | Question: {metabase_match.get('question', 'N/A')[:80]}...")
                    logger.info(f"   Metabase URL: {metabase_match.get('metabase_url', 'N/A')}")
                else:
                    logger.info(f"   ✅ Found Metabase match (similarity: {metabase_match['similarity']:.3f})")
                    logger.info(f"   Metabase URL: {metabase_match['metabase_url']}")
                
                # Log Metabase match to conversation logger (whether above or below threshold)
                try:
                    from src.conversation_logger import conversation_logger
                    conversation_id = None
                    try:
                        from src.chat_middleware import _thread_local
                        conversation_id = getattr(_thread_local, 'conversation_id', None)
                    except (ImportError, AttributeError):
                        pass
                    
                    if conversation_id:
                        conversation_logger.log_tool_call(
                            conversation_id=conversation_id,
                            tool_name="generate_sql",
                            tool_args={"user_question": args.user_question},
                            tool_result={
                                "metabase_match": not top_match_below_threshold,
                                "similarity": metabase_match['similarity'],
                                "metabase_url": metabase_match.get('metabase_url', ''),
                                "question": metabase_match.get('question', ''),
                                "location": metabase_match.get('location', 'N/A'),
                                "card_id": metabase_match.get('card_id'),
                                "below_threshold": top_match_below_threshold
                            },
                            metadata={"match_type": "metabase_redirect" if not top_match_below_threshold else "metabase_below_threshold"}
                        )
                        
                        # Real-time save: Save conversation after Metabase match (keeps it in memory)
                        try:
                            conversation_logger.save_conversation(conversation_id, keep_in_memory=True)
                        except Exception as save_error:
                            logger.debug(f"Failed to save conversation in real-time: {str(save_error)}")
                except Exception as log_error:
                    logger.debug(f"Failed to log Metabase match to conversation: {str(log_error)}")
                
                # Only return redirect if match meets threshold
                if top_match_below_threshold:
                    # Continue to SQL generation instead of redirecting
                    logger.info("   ℹ️  Top match below threshold, proceeding with SQL generation...")
                else:
                    # Return redirect response with Metabase link
                    return ToolResult(
                    success=True,
                    result_for_llm=(
                        f"METABASE REDIRECT - DO NOT call generate_sql again or run_sql. "
                        f"An existing Metabase query already answers this question. "
                        f"Present this link to the user and stop.\n"
                        f"Question: {metabase_match['question']}. "
                        f"Location: {metabase_match.get('location', 'N/A')}. "
                        f"Metabase URL: {metabase_match['metabase_url']}"
                    ),
                    ui_component=UiComponent(
                        simple_component=SimpleTextComponent(
                            text=f"Found existing query in Metabase!\n\n"
                                 f"Question: {metabase_match['question']}\n"
                                 f"Location: {metabase_match.get('location', 'N/A')}\n"
                                 f"Similarity: {metabase_match['similarity']:.1%}\n"
                                 f"Link: {metabase_match['metabase_url']}"
                        ),
                        rich_component=RichTextComponent(
                            content=(
                                f"## ✅ Found Existing Metabase Query\n\n"
                                f"**Question:** {metabase_match['question']}\n\n"
                                f"**Location:** {metabase_match.get('location', 'N/A')}\n\n"
                                f"**Similarity:** {metabase_match['similarity']:.1%}\n\n"
                                f"[🔗 View in Metabase →]({metabase_match['metabase_url']})"
                            ),
                            markdown=True
                        )
                    )
                    )
            
            # Log when no matches found at all
            if not metabase_match:
                logger.info("   ℹ️  No Metabase match found, proceeding with SQL generation...")
        
        except Exception as e:
            logger.warning(f"   ⚠️  Metabase matching failed: {str(e)}, proceeding with SQL generation...")
        
        try:
            # Retrieve relevant context from vector store based on RAG_CONTEXT_MODE
            rag_mode = Config.RAG_CONTEXT_MODE
            enabled_rag_types = Config.get_rag_context_types()
            logger.info(f"   RAG Context Mode: {rag_mode}")
            logger.info(f"   Enabled RAG types: {sorted(enabled_rag_types)}")
            
            # Step 1: Retrieve DDLs with details (if enabled)
            ddls = []
            ddls_with_details = []
            if "ddl" in enabled_rag_types:
                logger.info("   Step 1: Retrieving DDLs from Pinecone...")
                ddls_with_details = self.vector_store.get_related_ddl_with_details(args.user_question, top_k=5)
                # Extract just DDL strings for prompt building (backward compatibility)
                ddls = [d["ddl"] for d in ddls_with_details]
                logger.info(f"   ✅ Retrieved {len(ddls)} DDL statements")
                
                if ddls:
                    logger.debug(f"   First DDL preview: {ddls[0][:200]}...")
                    if ddls_with_details:
                        logger.debug(f"   First DDL similarity: {ddls_with_details[0]['similarity']:.3f}")
                else:
                    logger.warning("   ⚠️ DDL enabled but NO DDLs retrieved")
            else:
                logger.info("   Step 1: Skipping DDL retrieval (DDL not enabled)")
            
            # Step 2: Retrieve documentation with details (if enabled)
            docs = []
            docs_with_details = []
            if "documentation" in enabled_rag_types:
                logger.info("   Step 2: Retrieving documentation...")
                docs_with_details = self.vector_store.get_related_documentation_with_details(args.user_question, top_k=5)
                # Extract just documentation strings for prompt building
                docs = [d["documentation"] for d in docs_with_details]
                logger.info(f"   ✅ Retrieved {len(docs)} documentation chunks")
                
                if docs_with_details:
                    logger.debug(f"   First doc similarity: {docs_with_details[0]['similarity']:.3f}")
                
                if not docs:
                    logger.warning("   ⚠️ Documentation enabled but NO documentation retrieved!")
            else:
                logger.info("   Step 2: Skipping documentation retrieval (documentation not enabled)")
            
            # Step 3: Retrieve similar Q-SQL pairs with details (optional, based on config)
            similar_pairs = []
            similar_pairs_with_details = []
            if "question_sql" in enabled_rag_types:
                logger.info("   Step 3: Retrieving similar Q-SQL pairs...")
                similar_pairs_with_details = self.vector_store.get_similar_question_sql_with_details(args.user_question, top_k=5)
                # Extract question-sql pairs for prompt building
                similar_pairs = [{"question": p["question"], "sql": p["sql"]} for p in similar_pairs_with_details]
                logger.info(f"   ✅ Retrieved {len(similar_pairs)} similar Q-SQL pairs")
                
                if similar_pairs_with_details:
                    logger.debug(f"   First pair similarity: {similar_pairs_with_details[0]['similarity']:.3f}")
                elif "ddl" not in enabled_rag_types and "documentation" not in enabled_rag_types:
                    logger.warning("   ⚠️ question_sql enabled but NO examples retrieved")
            else:
                logger.info("   Step 3: Skipping similar Q-SQL retrieval (question_sql not enabled)")

            # Step 4: Retrieve LC business context vectors (if enabled)
            lc_business_context = []
            lc_business_context_with_details = []
            if "lc_business_context" in enabled_rag_types:
                logger.info("   Step 4: Retrieving LC business context...")
                lc_business_context_with_details = self.vector_store.get_related_lc_business_context_with_details(
                    args.user_question,
                    top_k=3,
                    subtype="lc_client_name_id"
                )
                lc_business_context = [c["business_context"] for c in lc_business_context_with_details]
                logger.info(f"   ✅ Retrieved {len(lc_business_context)} LC business context chunks")

                if lc_business_context_with_details:
                    logger.debug(f"   First LC context similarity: {lc_business_context_with_details[0]['similarity']:.3f}")
                else:
                    logger.warning("   ⚠️ lc_business_context enabled but NO LC context retrieved")
            else:
                logger.info("   Step 4: Skipping LC business context retrieval (lc_business_context not enabled)")
            
            # Validate that we have at least one enabled source of context
            enabled_source_counts = {
                "ddl": len(ddls) if "ddl" in enabled_rag_types else None,
                "documentation": len(docs) if "documentation" in enabled_rag_types else None,
                "question_sql": len(similar_pairs) if "question_sql" in enabled_rag_types else None,
                "lc_business_context": len(lc_business_context) if "lc_business_context" in enabled_rag_types else None,
            }
            has_context = any(
                count is not None and count > 0 for count in enabled_source_counts.values()
            )
            if not has_context:
                counts_summary = ", ".join(
                    f"{k}={v}" for k, v in enabled_source_counts.items() if v is not None
                )
                error_msg = f"No context retrieved from enabled sources ({counts_summary})"
                logger.error(f"   ❌ {error_msg}")
                return ToolResult(
                    success=False,
                    error=error_msg,
                    result_for_llm=f"Failed to generate SQL: {error_msg}. Please check RAG_CONTEXT_MODE configuration and ensure vectors are stored in Pinecone."
                )
            
            # Build prompt with context
            logger.info("   Step 4: Building prompt with context...")
            prompt = self._build_prompt(args.user_question, ddls, docs, similar_pairs, lc_business_context_with_details)
            logger.info(f"   ✅ Built prompt ({len(prompt)} chars)")
            
            # Create prompt preview for logging
            if Config.LOG_FULL_CONTENT:
                prompt_preview = prompt
            else:
                preview_length = Config.LOG_PREVIEW_LENGTH * 2  # Longer preview for prompt
                prompt_preview = prompt[:preview_length] + "..." if len(prompt) > preview_length else prompt
            
            # Verify context is in prompt
            if ddls:
                if ddls[0] in prompt:
                    logger.info("   ✅ DDLs are included in prompt")
                else:
                    logger.warning("   ⚠️ DDLs may not be properly included in prompt!")
            if docs:
                if docs[0][:100] in prompt:
                    logger.info("   ✅ Documentation is included in prompt")
                else:
                    logger.warning("   ⚠️ Documentation may not be properly included in prompt!")
            if lc_business_context:
                if lc_business_context[0][:100] in prompt:
                    logger.info("   ✅ LC business context is included in prompt")
                else:
                    logger.warning("   ⚠️ LC business context may not be properly included in prompt!")
            
            # Generate SQL using LLM
            logger.info("   Step 5: Calling LLM to generate SQL...")
            from vanna.core.llm import LlmRequest, LlmMessage
            
            llm_request = LlmRequest(
                user=context.user,
                messages=[
                    LlmMessage(role="user", content=prompt)
                ]
            )
            
            response = await self.llm_service.send_request(llm_request)
            sql = response.content
            
            logger.info(f"   ✅ LLM response received ({len(sql) if sql else 0} chars)")
            if sql:
                logger.debug(f"   SQL preview: {sql[:200]}...")
            
            # Clean SQL (remove markdown code blocks if present)
            sql = self._clean_sql(sql)
            logger.info("   Step 6: SQL cleaned")
            
            # Create UI component
            ui_component = UiComponent(
                simple_component=SimpleTextComponent(text=f"```sql\n{sql}\n```"),
                rich_component=RichTextComponent(
                    content=f"```sql\n{sql}\n```",
                    markdown=True
                )
            )
            
            logger.info("   ✅ Tool execution completed successfully")
            logger.info("=" * 60)
            
            # Log tool call to conversation logger
            try:
                from src.conversation_logger import conversation_logger
                # Try to get conversation ID from thread-local storage
                conversation_id = None
                try:
                    from src.chat_middleware import _thread_local
                    conversation_id = getattr(_thread_local, 'conversation_id', None)
                except (ImportError, AttributeError):
                    pass
                
                if conversation_id:
                    # Prepare Pinecone retrieval data for logging
                    pinecone_retrievals = {}
                    
                    if 'ddls_with_details' in locals() and ddls_with_details:
                        pinecone_retrievals["ddls"] = ddls_with_details
                    
                    if 'docs_with_details' in locals() and docs_with_details:
                        pinecone_retrievals["documentation"] = docs_with_details
                    
                    if 'similar_pairs_with_details' in locals() and similar_pairs_with_details:
                        pinecone_retrievals["similar_pairs"] = similar_pairs_with_details
                    
                    if 'lc_business_context_with_details' in locals() and lc_business_context_with_details:
                        pinecone_retrievals["lc_business_context"] = lc_business_context_with_details
                    
                    # Include top Metabase match info even if below threshold
                    metabase_match_info = None
                    if 'metabase_match' in locals() and metabase_match:
                        metabase_match_info = {
                            "similarity": metabase_match.get('similarity'),
                            "card_id": metabase_match.get('card_id'),
                            "question": metabase_match.get('question', ''),
                            "metabase_url": metabase_match.get('metabase_url', ''),
                            "location": metabase_match.get('location', ''),
                            "below_threshold": metabase_match.get('below_threshold', False)
                        }
                    
                    conversation_logger.log_tool_call(
                        conversation_id=conversation_id,
                        tool_name="generate_sql",
                        tool_args={"user_question": args.user_question},
                        tool_result={
                            "sql": sql,
                            "success": True,
                            "metabase_match": metabase_match is not None and not metabase_match.get('below_threshold', False) if 'metabase_match' in locals() and metabase_match else False
                        },
                        metadata={
                            "rag_mode": rag_mode if 'rag_mode' in locals() else None,
                            "ddl_count": len(ddls) if 'ddls' in locals() and ddls else 0,
                            "doc_count": len(docs) if 'docs' in locals() and docs else 0,
                            "similar_pairs_count": len(similar_pairs) if 'similar_pairs' in locals() and similar_pairs else 0,
                            "lc_business_context_count": len(lc_business_context) if 'lc_business_context' in locals() and lc_business_context else 0,
                            "pinecone_retrievals": pinecone_retrievals if pinecone_retrievals else None,
                            "prompt_preview": prompt_preview if 'prompt_preview' in locals() else None,
                            "prompt_length": len(prompt) if 'prompt' in locals() else 0,
                            "top_metabase_match": metabase_match_info  # Always include top match info
                        }
                    )
                    
                    # Real-time save: Save conversation after tool call (keeps it in memory)
                    try:
                        conversation_logger.save_conversation(conversation_id, keep_in_memory=True)
                    except Exception as save_error:
                        logger.debug(f"Failed to save conversation in real-time: {str(save_error)}")
            except Exception as log_error:
                logger.debug(f"Failed to log tool call to conversation: {str(log_error)}")
            
            return ToolResult(
                success=True,
                result_for_llm=f"Generated SQL: {sql}",
                ui_component=ui_component
            )
            
        except Exception as e:
            logger.error(f"   ❌ Tool execution failed: {str(e)}", exc_info=True)
            logger.info("=" * 60)
            
            # Log tool call error to conversation logger
            try:
                from src.conversation_logger import conversation_logger
                conversation_id = None
                try:
                    from src.chat_middleware import _thread_local
                    conversation_id = getattr(_thread_local, 'conversation_id', None)
                except (ImportError, AttributeError):
                    pass
                
                if conversation_id:
                    conversation_logger.log_tool_call(
                        conversation_id=conversation_id,
                        tool_name="generate_sql",
                        tool_args={"user_question": args.user_question},
                        tool_error=str(e),
                        metadata={"error": True}
                    )
                    
                    # Real-time save: Save conversation after error (keeps it in memory)
                    try:
                        conversation_logger.save_conversation(conversation_id, keep_in_memory=True)
                    except Exception as save_error:
                        logger.debug(f"Failed to save conversation in real-time: {str(save_error)}")
            except Exception as log_error:
                logger.debug(f"Failed to log tool error to conversation: {str(log_error)}")
            
            return ToolResult(
                success=False,
                error=str(e),
                result_for_llm=f"Failed to generate SQL: {str(e)}"
            )
    
    def _build_prompt(
        self,
        question: str,
        ddls: list,
        docs: list,
        similar_pairs: list,
        lc_business_context_with_details: list
    ) -> str:
        """Build prompt for SQL generation with configurable RAG context types."""
        enabled_rag_types = Config.get_rag_context_types()
        ddl_enabled = "ddl" in enabled_rag_types
        docs_enabled = "documentation" in enabled_rag_types
        question_sql_enabled = "question_sql" in enabled_rag_types
        lc_business_context_enabled = "lc_business_context" in enabled_rag_types
        
        prompt_parts = [
            "You are a SQL expert for ClickHouse database. Answer questions about the database setup and generate SQL queries.",
            "",
            "DATABASE CONFIGURATION:",
            f"- Database Type: ClickHouse",
            f"- Host: {Config.CLICKHOUSE_HOST}",
            f"- Databases: datawarehouse, default, pg_cdc",
            f"- Primary Database: {Config.CLICKHOUSE_DATABASE}",
            "",
            f"User Question: {question}",
            ""
        ]
        
        # DDL Section (only if enabled)
        if ddl_enabled:
            prompt_parts.append("=" * 60)
            prompt_parts.append("DATABASE SCHEMA (DDL from ClickHouse):")
            prompt_parts.append("=" * 60)
            
            if ddls:
                for i, ddl in enumerate(ddls, 1):
                    prompt_parts.append(f"\n--- Schema {i} ---")
                    prompt_parts.append(ddl)
            else:
                prompt_parts.append("(⚠️ WARNING: DDL retrieval enabled but no DDL found!)")
        
        # Documentation Section (only if enabled)
        if docs_enabled:
            prompt_parts.append("\n\n" + "=" * 60)
            if not ddl_enabled:
                prompt_parts.append("DATABASE SCHEMA & BUSINESS CONTEXT (Documentation Only):")
                prompt_parts.append("=" * 60)
                prompt_parts.append("\nThe following documentation contains complete schema information, column descriptions, data types, relationships, and business logic.")
                prompt_parts.append("Use this documentation as the PRIMARY source for all table structures, column names, data types, and relationships.")
                prompt_parts.append("Extract table names, column names, and data types directly from this documentation.")
            else:
                prompt_parts.append("BUSINESS CONTEXT & DOCUMENTATION:")
                prompt_parts.append("=" * 60)
                prompt_parts.append("\nThe following documentation provides business context, column descriptions, relationships, and usage patterns.")
                prompt_parts.append("Use this information to understand the meaning and purpose of tables and columns when generating SQL.")
            prompt_parts.append("")
            
            if docs:
                for i, doc in enumerate(docs, 1):
                    prompt_parts.append(f"\n--- Business Documentation {i} ---")
                    prompt_parts.append(doc)
                    prompt_parts.append("")  # Add spacing between docs
            else:
                prompt_parts.append("(⚠️ WARNING: Documentation retrieval enabled but no documentation found!)")
        
        # Similar pairs section (only if enabled)
        if question_sql_enabled and similar_pairs:
            prompt_parts.append("\n" + "=" * 60)
            prompt_parts.append("SIMILAR QUESTION-SQL EXAMPLES:")
            prompt_parts.append("=" * 60)
            for i, pair in enumerate(similar_pairs, 1):
                prompt_parts.append(f"\nExample {i}:")
                prompt_parts.append(f"  Question: {pair.get('question', 'N/A')}")
                prompt_parts.append(f"  SQL: {pair.get('sql', 'N/A')}")

        # LC business context section (only if enabled)
        if lc_business_context_enabled:
            prompt_parts.append("\n" + "=" * 60)
            prompt_parts.append("CLIENT BUSINESS CONTEXT (LC_CLIENT_NAME_ID):")
            prompt_parts.append("=" * 60)
            prompt_parts.append("The following entries are retrieved from lc_business_context vectors with subtype lc_client_name_id.")

            if lc_business_context_with_details:
                for i, item in enumerate(lc_business_context_with_details, 1):
                    prompt_parts.append(f"\nResolved Client {i}:")
                    prompt_parts.append(f"  Client Name: {item.get('client_name', 'N/A')}")
                    prompt_parts.append(f"  Client ID: {item.get('client_id', 'N/A')}")
                    prompt_parts.append(f"  LC Client Name ID: {item.get('lc_client_name_id', 'N/A')}")
                    prompt_parts.append(f"  Similarity: {item.get('similarity', 0):.3f}")
                    prompt_parts.append("  Embedded Text:")
                    prompt_parts.append(item.get("business_context", ""))
            else:
                prompt_parts.append("(⚠️ WARNING: lc_business_context retrieval enabled but no client context found!)")
        
        # Instructions section (mode-specific)
        prompt_parts.append("\n\n" + "=" * 60)
        prompt_parts.append("INSTRUCTIONS:")
        prompt_parts.append("=" * 60)
        prompt_parts.append("")
        
        if docs_enabled and not ddl_enabled:
            prompt_parts.append("⚠️ DOCUMENTATION-ONLY MODE: Extract all schema information from the documentation above.")
            prompt_parts.append("")
            prompt_parts.append("1. Schema Extraction:")
            prompt_parts.append("   - Extract table names, column names, and data types from the documentation")
            prompt_parts.append("   - Use the exact table and column names as specified in the documentation")
            prompt_parts.append("   - Pay attention to ClickHouse-specific types mentioned in the documentation")
            prompt_parts.append("   - Note the Rails table name vs ClickHouse table name if mentioned")
            prompt_parts.append("")
            prompt_parts.append("2. Database Information:")
            prompt_parts.append("   - Database Type: ClickHouse")
            prompt_parts.append("   - Available databases: datawarehouse, default, pg_cdc")
            prompt_parts.append("   - Use the database names and table names exactly as shown in documentation")
            prompt_parts.append("")
        elif ddl_enabled and not docs_enabled:
            prompt_parts.append("⚠️ DDL-ONLY MODE: Use only DDL statements for schema information.")
            prompt_parts.append("")
            prompt_parts.append("1. Database Information:")
            prompt_parts.append("   - If asked 'which database' or 'what database', answer: 'ClickHouse with databases: datawarehouse, default, pg_cdc'")
            prompt_parts.append("")
            prompt_parts.append("2. Schema Queries:")
            prompt_parts.append("   - If the question asks 'What tables do we have?' or similar, list ALL table names found in the DDL above")
            prompt_parts.append("   - If the question asks about schema/structure, describe the tables and columns from the DDL above")
            prompt_parts.append("")
        elif ddl_enabled and docs_enabled:
            prompt_parts.append("1. Database Information:")
            prompt_parts.append("   - If asked 'which database' or 'what database', answer: 'ClickHouse with databases: datawarehouse, default, pg_cdc'")
            prompt_parts.append("")
            prompt_parts.append("2. Schema Queries:")
            prompt_parts.append("   - If the question asks 'What tables do we have?' or similar, list ALL table names found in the DDL above")
            prompt_parts.append("   - If the question asks about schema/structure, describe the tables and columns from the DDL above")
            prompt_parts.append("   - Use the business documentation to provide context about what each table/column represents")
            prompt_parts.append("")
        elif question_sql_enabled:
            prompt_parts.append("1. Similar Query Guidance:")
            prompt_parts.append("   - Use the similar question-SQL examples above as templates.")
            prompt_parts.append("   - Adapt table names, filters, and aggregations to fit the user question.")
            prompt_parts.append("")
        
        if lc_business_context_enabled:
            prompt_parts.append("2. Client Resolution:")
            prompt_parts.append("   - If a resolved client is present above, use its client identifier for SQL filtering.")
            prompt_parts.append("   - Prefer filtering by `client_id` over client name string matching.")
            prompt_parts.append("   - If multiple client matches are shown, use the highest-similarity match.")
            prompt_parts.append("")
        
        # Common SQL generation instructions
        prompt_parts.append("3. SQL Generation:")
        prompt_parts.append("   - Generate ONLY the SQL query for ClickHouse (no explanations, no markdown)")
        if docs_enabled and not ddl_enabled:
            prompt_parts.append("   - Use the EXACT table and column names from the documentation above")
            prompt_parts.append("   - Extract data types and constraints from the documentation")
        elif ddl_enabled and not docs_enabled:
            prompt_parts.append("   - Use the EXACT table and column names from the DDL schema above")
        elif ddl_enabled and docs_enabled:
            prompt_parts.append("   - Use the EXACT table and column names from the schema above")
        else:
            prompt_parts.append("   - Use table and column names from the similar examples when applicable")
        if docs_enabled:
            prompt_parts.append("   - Prioritize business context from documentation when choosing tables/columns")
            prompt_parts.append("   - Consider relationships and business logic described in the documentation")
        prompt_parts.append("   - Use appropriate filters, joins, and aggregations based on business context")
        prompt_parts.append("")
        prompt_parts.append("4. Constraints:")
        if docs_enabled and not ddl_enabled:
            prompt_parts.append("   - NEVER make up database names, table names, or any information that is not in the documentation above or configuration")
            prompt_parts.append("   - Extract all schema information from the documentation provided")
        elif ddl_enabled and not docs_enabled:
            prompt_parts.append("   - NEVER make up database names, table names, or any information that is not in the DDL above or configuration")
            prompt_parts.append("   - Return the actual table names from the retrieved DDL statements")
        elif ddl_enabled and docs_enabled:
            prompt_parts.append("   - NEVER make up database names, table names, or any information that is not in the DDL/documentation above or configuration")
            prompt_parts.append("   - Return the actual table names from the retrieved DDL statements or documentation")
        else:
            prompt_parts.append("   - NEVER make up database names, table names, or any information not grounded in the retrieved examples/configuration")
        prompt_parts.append("   - NEVER mention databases like 'chinook', 'postgres', 'mysql' - only ClickHouse databases exist")
        if docs_enabled:
            prompt_parts.append("   - If documentation mentions table relationships or foreign keys, use them appropriately in JOINs")
        
        return "\n".join(prompt_parts)
    
    def _clean_sql(self, sql: str) -> str:
        """Clean SQL string (remove markdown code blocks)."""
        sql = sql.strip()
        
        # Remove markdown code blocks
        if sql.startswith("```"):
            lines = sql.split("\n")
            # Remove first line (```sql or ```)
            lines = lines[1:]
            # Remove last line (```)
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            sql = "\n".join(lines)
        
        return sql.strip()


class ConditionalRunSqlTool(RunSqlTool):
    """
    RunSqlTool that conditionally executes based on execution mode.
    Inherits from RunSqlTool to ensure Vanna UI recognizes it as a SQL tool.
    """
    
    def __init__(self, sql_runner: ClickHouseRunner, execution_mode: Optional[bool] = None):
        """
        Initialize conditional SQL tool.
        
        Args:
            sql_runner: ClickHouse runner instance
            execution_mode: Optional execution mode override. If None, uses Config value.
        """
        # Initialize parent RunSqlTool
        super().__init__(sql_runner=sql_runner)
        self._execution_mode = execution_mode if execution_mode is not None else Config.EXECUTION_MODE
    
    def set_execution_mode(self, enabled: bool) -> None:
        """Set execution mode."""
        self._execution_mode = enabled
    
    @property
    def execution_mode(self) -> bool:
        """Get execution mode."""
        return self._execution_mode
    
    async def execute(self, context: ToolContext, args) -> ToolResult:
        """
        Execute SQL query if execution mode is enabled.
        
        Args:
            context: Tool context
            args: Tool arguments
            
        Returns:
            ToolResult with query results or error message
        """
        if not self._execution_mode:
            from vanna.components import NotificationComponent, ComponentType
            
            return ToolResult(
                success=False,
                error="SQL execution is disabled",
                result_for_llm="SQL execution is currently disabled. Generated SQL is shown but not executed.",
                ui_component=UiComponent(
                    simple_component=SimpleTextComponent(text="SQL execution is currently disabled."),
                    rich_component=NotificationComponent(
                        type=ComponentType.NOTIFICATION,
                        level="info",
                        message="SQL execution is currently disabled. Generated SQL is shown but not executed."
                    )
                )
            )
        
        # Execute using parent RunSqlTool's execute method
        return await super().execute(context, args)
