"""Training pipeline to populate Pinecone with schema and documentation."""

import os
import asyncio
from pathlib import Path
from typing import Optional, List
from vanna.capabilities.sql_runner import RunSqlToolArgs
from vanna.core.tool import ToolContext
from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore
from src.clickhouse_runner import ClickHouseRunner
from src.documentation_loader import load_enhanced_documentation_files, validate_documentation_file


def load_tables_to_extract(file_path: str) -> List[str]:
    """
    Load list of table names to extract from configuration file.
    
    Args:
        file_path: Path to tables_to_extract.txt file
        
    Returns:
        List of table names to extract
    """
    tables = []
    
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Table configuration file not found: {file_path}")
    
    with open(file_path, 'r') as f:
        for line in f:
            line = line.strip()
            # Skip empty lines and comments
            if line and not line.startswith('#'):
                tables.append(line)
    
    return tables


async def extract_clickhouse_schema(runner: ClickHouseRunner, table_names: List[str], databases: List[str] = None) -> list:
    """
    Extract schema information from ClickHouse for specified tables across multiple databases.
    
    Args:
        runner: ClickHouse runner instance
        table_names: List of table names to extract schema for
        databases: List of database names to search in. If None, uses default databases.
        
    Returns:
        List of schema information dictionaries
    """
    schema_info = []
    
    if not table_names:
        print("Warning: No tables specified for extraction")
        return schema_info
    
    # Default to checking multiple databases: datawarehouse, default, pg_cdc
    if databases is None:
        databases = ["datawarehouse", "default", "pg_cdc"]
    
    # Create a dummy context for running queries
    from vanna.core.user import User
    from vanna.integrations.local.agent_memory import DemoAgentMemory
    
    dummy_user = User(id="system", email="system@example.com", group_memberships=["admin"])
    dummy_memory = DemoAgentMemory(max_items=100)
    context = ToolContext(
        user=dummy_user,
        conversation_id="training",
        request_id="training",
        agent_memory=dummy_memory
    )
    
    try:
        # Escape table names and build IN clause
        escaped_table_names = [name.replace("'", "''") for name in table_names]
        table_names_str = "', '".join(escaped_table_names)
        
        # Track which tables we've found
        found_tables = set()
        requested_tables = set(table_names)
        
        # Search across all specified databases
        for database in databases:
            print(f"Searching for tables in database: {database}")
            
            # Query to get only specified tables in this database
            tables_query = f"""
            SELECT 
                database,
                name as table_name,
                engine
            FROM system.tables
            WHERE database = '{database}'
            AND name IN ('{table_names_str}')
            ORDER BY table_name
            """
            
            try:
                tables_args = RunSqlToolArgs(sql=tables_query)
                tables_df = await runner.run_sql(tables_args, context)
                
                # For each found table, get column information
                for _, table_row in tables_df.iterrows():
                    table_name = table_row['table_name']
                    db_name = table_row['database']
                    
                    if (db_name, table_name) in found_tables:
                        continue  # Skip if already processed
                    
                    found_tables.add((db_name, table_name))
                    
                    columns_query = f"""
                    SELECT 
                        name as column_name,
                        type as column_type,
                        default_kind,
                        default_expression
                    FROM system.columns
                    WHERE database = '{db_name}'
                    AND table = '{table_name}'
                    ORDER BY position
                    """
                    
                    try:
                        columns_args = RunSqlToolArgs(sql=columns_query)
                        columns_df = await runner.run_sql(columns_args, context)
                        
                        # Build DDL-like description
                        columns = []
                        for _, col_row in columns_df.iterrows():
                            col_def = f"{col_row['column_name']} {col_row['column_type']}"
                            columns.append(col_def)
                        
                        table_ddl = f"CREATE TABLE {db_name}.{table_name} (\n  " + ",\n  ".join(columns) + "\n) ENGINE = " + table_row['engine']
                        
                        schema_info.append({
                            'table_name': table_name,
                            'database': db_name,
                            'ddl': table_ddl,
                            'columns': columns_df.to_dict('records')
                        })
                        
                        print(f"  Found: {db_name}.{table_name}")
                        
                    except Exception as e:
                        print(f"Warning: Failed to get columns for table {db_name}.{table_name}: {str(e)}")
                        continue
                        
            except Exception as e:
                print(f"Warning: Failed to query database {database}: {str(e)}")
                continue
        
        # Check for missing tables
        found_table_names = {name for _, name in found_tables}
        missing_tables = requested_tables - found_table_names
        
        if missing_tables:
            print(f"Warning: The following tables were not found in any database: {', '.join(sorted(missing_tables))}")
    
    finally:
        runner.disconnect()
    
    return schema_info


def load_documentation(file_path: str) -> str:
    """
    Load complete documentation from file.
    
    Args:
        file_path: Path to documentation file
        
    Returns:
        Documentation content as string
    """
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Documentation file not found: {file_path}")
    
    with open(file_path, 'r', encoding='utf-8') as f:
        return f.read()


async def load_and_store_enhanced_documentation(
    enhanced_docs_directory: str,
    vector_store: Optional[PineconeVectorStore] = None
) -> int:
    """
    Load and store enhanced documentation files from directory.
    
    This function can be used by both the training pipeline and the upload script.
    It loads all *_compiled_enhanced.md files from the specified directory and
    stores them in Pinecone with appropriate metadata.
    
    Args:
        enhanced_docs_directory: Path to directory containing *_compiled_enhanced.md files
        vector_store: Optional vector store instance. If None, creates new one.
        
    Returns:
        Number of documentation files successfully uploaded
    """
    if vector_store is None:
        vector_store = PineconeVectorStore()
    
    # Load enhanced documentation files
    doc_files = load_enhanced_documentation_files(enhanced_docs_directory)
    
    if not doc_files:
        print("No enhanced documentation files found")
        return 0
    
    # Validate and upload
    uploaded_count = 0
    for file_info in doc_files:
        if not validate_documentation_file(file_info):
            print(f"⚠ Skipping invalid file: {file_info.get('file_name', 'unknown')}")
            continue
        
        try:
            vector_store.add_documentation(
                doc=file_info["content"],
                table_name=file_info["table_name"],
                file_name=file_info["file_name"],
                source_type="enhanced_schema_doc"
            )
            uploaded_count += 1
        except Exception as e:
            print(f"⚠ Error uploading {file_info['file_name']}: {str(e)}")
            continue
    
    return uploaded_count


async def run_training_pipeline_async(
    tables_file_path: Optional[str] = None,
    documentation_file_path: Optional[str] = None,
    enhanced_docs_directory: Optional[str] = None,
    vector_store: Optional[PineconeVectorStore] = None,
    sql_runner: Optional[ClickHouseRunner] = None
) -> None:
    """
    Run the complete training pipeline (async version).
    
    Args:
        tables_file_path: Optional path to tables_to_extract.txt. If None, uses default.
        documentation_file_path: Optional path to single documentation file. If None, skips single-file documentation loading.
        enhanced_docs_directory: Optional path to directory containing *_compiled_enhanced.md files. If None, skips enhanced docs loading.
        vector_store: Optional vector store instance. If None, creates new one.
        sql_runner: Optional SQL runner instance. If None, creates new one.
    """
    print("Starting training pipeline...")
    
    # Initialize components
    if vector_store is None:
        print("Initializing Pinecone vector store...")
        vector_store = PineconeVectorStore()
    
    if sql_runner is None:
        print("Initializing ClickHouse runner...")
        sql_runner = ClickHouseRunner()
    
    # Load table configuration
    if tables_file_path is None:
        tables_file_path = os.path.join(
            Path(__file__).parent.parent,
            "data",
            "tables_to_extract.txt"
        )
    
    print(f"Loading table configuration from: {tables_file_path}")
    table_names = load_tables_to_extract(tables_file_path)
    print(f"Found {len(table_names)} tables to extract")
    
    if not table_names:
        print("Error: No tables specified in tables_to_extract.txt")
        return
    
    # Extract ClickHouse schema (only for specified tables, checking multiple databases)
    print("Extracting ClickHouse schema for specified tables...")
    print("Checking databases: datawarehouse, default, pg_cdc")
    schema_info = await extract_clickhouse_schema(sql_runner, table_names, databases=["datawarehouse", "default", "pg_cdc"])
    print(f"Extracted schema for {len(schema_info)} tables")
    
    # Store DDL in Pinecone
    print("Storing DDL in Pinecone...")
    ddl_count = 0
    for schema in schema_info:
        ddl_id = vector_store.add_ddl(schema['ddl'], table_name=schema['table_name'])
        ddl_count += 1
        if ddl_count % 10 == 0:
            print(f"  Stored {ddl_count} DDL statements...")
    print(f"Stored {ddl_count} DDL statements")
    
    # Load and store single-file documentation (if provided)
    if documentation_file_path:
        print(f"Loading documentation from: {documentation_file_path}")
        documentation = load_documentation(documentation_file_path)
        print("Storing documentation in Pinecone...")
        doc_id = vector_store.add_documentation(documentation)
        print("Documentation stored successfully")
    
    # Load and store enhanced documentation files (if provided)
    if enhanced_docs_directory:
        print(f"\nLoading enhanced documentation from: {enhanced_docs_directory}")
        uploaded_count = await load_and_store_enhanced_documentation(
            enhanced_docs_directory,
            vector_store
        )
        print(f"Stored {uploaded_count} enhanced documentation files")
    else:
        print("\nNo enhanced documentation directory specified. Skipping enhanced docs loading.")
        print("To add enhanced documentation, provide enhanced_docs_directory parameter")
    
    print("\nTraining pipeline completed successfully!")


def run_training_pipeline(
    tables_file_path: Optional[str] = None,
    documentation_file_path: Optional[str] = None,
    enhanced_docs_directory: Optional[str] = None,
    vector_store: Optional[PineconeVectorStore] = None,
    sql_runner: Optional[ClickHouseRunner] = None
) -> None:
    """
    Run the complete training pipeline (synchronous wrapper).
    
    Args:
        tables_file_path: Optional path to tables_to_extract.txt. If None, uses default.
        documentation_file_path: Optional path to single documentation file. If None, skips single-file documentation loading.
        enhanced_docs_directory: Optional path to directory containing *_compiled_enhanced.md files. If None, skips enhanced docs loading.
        vector_store: Optional vector store instance. If None, creates new one.
        sql_runner: Optional SQL runner instance. If None, creates new one.
    """
    asyncio.run(run_training_pipeline_async(
        tables_file_path=tables_file_path,
        documentation_file_path=documentation_file_path,
        enhanced_docs_directory=enhanced_docs_directory,
        vector_store=vector_store,
        sql_runner=sql_runner
    ))


if __name__ == "__main__":
    # Run training pipeline
    run_training_pipeline()
