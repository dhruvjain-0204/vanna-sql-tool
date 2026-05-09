"""Agent setup and configuration for Vanna 2.0."""

from typing import Optional
from vanna import Agent, AgentConfig
from vanna.core.registry import ToolRegistry
from vanna.integrations.anthropic import AnthropicLlmService
from vanna.integrations.local.agent_memory import DemoAgentMemory
from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore
from src.clickhouse_runner import ClickHouseRunner
from src.custom_tools import GenerateSqlTool, ConditionalRunSqlTool
from src.system_prompt_builder import DatabaseAwareSystemPromptBuilder
from src.user_resolver import SimpleUserResolver


def create_agent(
    llm_service: Optional[AnthropicLlmService] = None,
    vector_store: Optional[PineconeVectorStore] = None,
    sql_runner: Optional[ClickHouseRunner] = None,
    execution_mode: Optional[bool] = None
) -> Agent:
    """
    Create and configure Vanna Agent with all components.
    
    Args:
        llm_service: Optional LLM service. If None, creates new one.
        vector_store: Optional vector store. If None, creates new one.
        sql_runner: Optional SQL runner. If None, creates new one.
        execution_mode: Optional execution mode override.
        
    Returns:
        Configured Agent instance
    """
    # Initialize components if not provided
    if llm_service is None:
        llm_service = AnthropicLlmService(
            model="claude-sonnet-4-5",
            api_key=Config.ANTHROPIC_API_KEY
        )
    
    if vector_store is None:
        vector_store = PineconeVectorStore()
    
    if sql_runner is None:
        sql_runner = ClickHouseRunner()
    
    if execution_mode is None:
        execution_mode = Config.EXECUTION_MODE
    
    # Create tool registry
    tools = ToolRegistry()
    
    # Register GenerateSqlTool (always available)
    generate_sql_tool = GenerateSqlTool(
        llm_service=llm_service,
        vector_store=vector_store
    )
    tools.register_local_tool(generate_sql_tool, access_groups=['users'])
    
    # Always register ConditionalRunSqlTool (tool handles execution mode internally)
    conditional_run_sql = ConditionalRunSqlTool(
        sql_runner=sql_runner,
        execution_mode=execution_mode
    )
    tools.register_local_tool(conditional_run_sql, access_groups=['users'])
    
    # Create user resolver
    user_resolver = SimpleUserResolver()
    
    # Create agent memory (REQUIRED by Agent)
    agent_memory = DemoAgentMemory(max_items=1000)
    
    # Create custom system prompt builder with database configuration
    system_prompt_builder = DatabaseAwareSystemPromptBuilder()
    
    # Create agent configuration
    agent_config = AgentConfig()
    
    # Create and return agent
    agent = Agent(
        llm_service=llm_service,
        tool_registry=tools,
        user_resolver=user_resolver,
        agent_memory=agent_memory,
        system_prompt_builder=system_prompt_builder,
        config=agent_config
    )
    
    return agent


def update_execution_mode(agent: Agent, enabled: bool) -> None:
    """
    Update execution mode for the agent.
    
    Args:
        agent: Agent instance
        enabled: Whether to enable execution mode
    """
    # Update config
    Config.EXECUTION_MODE = enabled
    
    # Update the ConditionalRunSqlTool's execution mode
    from src.custom_tools import ConditionalRunSqlTool
    tools = agent.tool_registry
    for tool in tools.get_all_tools():
        if tool.name == "run_sql" and isinstance(tool, ConditionalRunSqlTool):
            tool.set_execution_mode(enabled)
            break
