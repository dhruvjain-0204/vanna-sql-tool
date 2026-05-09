"""ClickHouse SQL runner implementing Vanna's SqlRunner interface with read-only enforcement."""

import pandas as pd
import clickhouse_connect
from typing import Optional
from vanna.capabilities.sql_runner import SqlRunner, RunSqlToolArgs
from vanna.core.tool import ToolContext
from src.config import Config
from src.sql_validator import ReadOnlySQLValidator

# Try to import clickhouse-driver for native protocol support
try:
    from clickhouse_driver import Client as NativeClient
    NATIVE_DRIVER_AVAILABLE = True
except ImportError:
    NATIVE_DRIVER_AVAILABLE = False
    NativeClient = None


class ClickHouseRunner(SqlRunner):
    """
    ClickHouse SQL runner implementing Vanna's SqlRunner interface.
    Adds read-only validation before execution.
    """
    
    def __init__(
        self,
        host: Optional[str] = None,
        database: Optional[str] = None,
        user: Optional[str] = None,
        password: Optional[str] = None,
        port: Optional[int] = None,
        config: Optional[dict] = None,
        **kwargs,
    ):
        """
        Initialize ClickHouse runner.
        
        Args:
            host: Database host (or from config)
            database: Database name (or from config)
            user: Database user (or from config)
            password: Database password (or from config)
            port: Database port (or from config)
            config: Optional configuration dict. If None, uses Config class values.
            **kwargs: Additional clickhouse_connect connection parameters
        """
        try:
            import clickhouse_connect
            self.clickhouse_connect = clickhouse_connect
        except ImportError as e:
            raise ImportError(
                "clickhouse-connect package is required. "
                "Install with: pip install clickhouse-connect"
            ) from e
        
        # Use provided values or fall back to config
        if config is None:
            config = Config.get_clickhouse_config()
        
        self.host = host or config["host"]
        self.port = port or config["port"]
        self.user = user or config["user"]
        self.password = password or config["password"]
        self.database = database or config["database"]
        self.kwargs = kwargs
        
        # SQL validator for read-only enforcement
        self.validator = ReadOnlySQLValidator()
        
        # Connection state
        self.client = None
        self.native_client = None
        self.use_native = (self.port == 9000 and NATIVE_DRIVER_AVAILABLE)
    
    def _connect(self):
        """Establish connection to ClickHouse."""
        import time
        max_retries = 3
        retry_delay = 2
        
        # Use native protocol for port 9000 if available
        # Try secure=False first, then secure=True
        if self.use_native:
            for secure_setting in [False, True]:
                for attempt in range(max_retries):
                    try:
                        self.native_client = NativeClient(
                            host=self.host,
                            port=self.port,
                            user=self.user,
                            password=self.password,
                            database=self.database,
                            secure=secure_setting,
                            verify=False
                        )
                        # Test connection
                        self.native_client.execute('SELECT 1')
                        return
                    except Exception as e:
                        if attempt < max_retries - 1:
                            time.sleep(retry_delay)
                        elif secure_setting == False:
                            # Try secure=True next
                            break
                        else:
                            # Fall back to HTTP
                            break
        
        # Use HTTP protocol
        # Port 9000 is native protocol, HTTP should use 8123
        # Try both HTTP and HTTPS
        if self.port == 9000:
            ports_to_try = [8123]
            interfaces_to_try = ['http', 'https']
        else:
            ports_to_try = [self.port]
            interfaces_to_try = ['http', 'https']
        
        last_error = None
        for interface in interfaces_to_try:
            for port in ports_to_try:
                for attempt in range(max_retries):
                    try:
                        self.client = self.clickhouse_connect.get_client(
                            host=self.host,
                            port=port,
                            username=self.user,
                            password=self.password,
                            database=self.database,
                            interface=interface,
                            **self.kwargs
                        )
                        # Test connection
                        self.client.command('SELECT 1')
                        return
                    except Exception as e:
                        last_error = e
                        if attempt < max_retries - 1:
                            time.sleep(retry_delay)
                        # Continue to next port/interface combination
        
        # If we get here, all connection attempts failed
        raise ConnectionError(f"Failed to connect to ClickHouse after trying all methods. Last error: {str(last_error)}")
    
    async def run_sql(self, args: RunSqlToolArgs, context: ToolContext) -> pd.DataFrame:
        """
        Execute SQL query against ClickHouse database and return results as DataFrame.
        
        Args:
            args: SQL query arguments
            context: Tool execution context
            
        Returns:
            DataFrame with query results
            
        Raises:
            ValueError: If SQL is not read-only
            Exception: If query execution fails
        """
        # Validate SQL is read-only (first layer of security)
        self.validator.raise_if_invalid(args.sql)
        
        # Ensure connection is established
        if self.native_client is None and self.client is None:
            self._connect()
        
        try:
            # Execute query using appropriate client
            if self.native_client is not None:
                # Use native protocol client
                result = self.native_client.execute(args.sql, with_column_types=True)
                rows = result[0]
                column_types = result[1]
                column_names = [col[0] for col in column_types]
                df = pd.DataFrame(rows, columns=column_names)
            else:
                # Use HTTP client
                result = self.client.query(args.sql)
                df = pd.DataFrame(result.result_rows, columns=result.column_names)
            
            return df
            
        except Exception as e:
            raise RuntimeError(f"Failed to execute SQL query: {str(e)}")
    
    def disconnect(self) -> None:
        """Close connection to ClickHouse."""
        if self.native_client is not None:
            self.native_client.disconnect()
            self.native_client = None
        if self.client is not None:
            self.client.close()
            self.client = None
