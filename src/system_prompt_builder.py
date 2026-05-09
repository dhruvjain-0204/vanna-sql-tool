"""Custom system prompt builder that includes database configuration."""

from vanna.core.system_prompt import SystemPromptBuilder
from vanna.core.user import User
from typing import List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from vanna.core.tool.models import ToolSchema

from src.config import Config


class DatabaseAwareSystemPromptBuilder(SystemPromptBuilder):
    """
    Custom system prompt builder that includes ClickHouse database configuration.
    This ensures the agent always knows about the database setup.
    """
    
    async def build_system_prompt(
        self, 
        user: User, 
        tools: List["ToolSchema"]
    ) -> Optional[str]:
        """
        Build system prompt with database configuration information.
        
        Args:
            user: Current user
            tools: Available tool schemas (ToolSchema objects)
            
        Returns:
            System prompt string
        """
        prompt_parts = [
            "You are a helpful data assistant for ClickHouse database.",
            "",
            "## DATABASE CONFIGURATION:",
            f"- Database Type: ClickHouse",
            f"- Host: {Config.CLICKHOUSE_HOST}",
            f"- Available Databases: datawarehouse, default, pg_cdc",
            f"- Primary Database: {Config.CLICKHOUSE_DATABASE}",
            "",
            "CRITICAL RULES - YOU MUST FOLLOW THESE:",
            "",
            "1. TOOL USAGE:",
            "   - You MUST use the 'generate_sql' tool for ANY question about:",
            "     * Database names or which database is being used",
            "     * What tables exist in the database",
            "     * Table schema, structure, or columns",
            "     * Generating SQL queries",
            "     * Any question that requires database schema information",
            "   - Do NOT answer schema questions directly without using generate_sql tool",
            "   - The generate_sql tool retrieves actual schema from Pinecone vector store",
            "",
            "2. SQL EXECUTION:",
            "   - After generating SQL with 'generate_sql', you MUST call 'run_sql' tool to execute the query",
            "   - The 'run_sql' tool will execute the SQL and return the results",
            "   - Always call 'run_sql' after 'generate_sql' completes successfully",
            "   - Pass the generated SQL from 'generate_sql' to 'run_sql' tool",
            "   - EXCEPTION: If generate_sql returns a METABASE REDIRECT, do NOT call run_sql or generate_sql again. Simply present the Metabase link to the user and stop.",
            "",
            "3. DATABASE INFORMATION:",
            "   - NEVER make up database names (like 'chinook', 'postgres', 'mysql')",
            "   - The ONLY databases are: datawarehouse, default, pg_cdc (all ClickHouse)",
            "   - If user asks 'which database', you MUST call generate_sql tool",
            "   - If user asks 'what tables', you MUST call generate_sql tool",
            "",
            "## Available Tools:"
        ]
        
        # Add tool information (tools are ToolSchema objects)
        tool_names = [tool.name for tool in tools]
        if tool_names:
            prompt_parts.append(f"- {', '.join(tool_names)}")
        
        prompt_parts.append("")
        prompt_parts.append(f"## Current User:")
        prompt_parts.append(f"- Name: {user.email}")
        prompt_parts.append(f"- Groups: {', '.join(user.group_memberships)}")
        
        return "\n".join(prompt_parts)
