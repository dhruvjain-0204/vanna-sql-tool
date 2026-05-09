"""SQL validation for read-only queries."""

import re
from typing import Tuple, Optional


# SQL keywords that should be blocked (write operations)
BLOCKED_KEYWORDS = [
    'INSERT', 'UPDATE', 'DELETE', 'ALTER', 'DROP', 'CREATE', 'TRUNCATE',
    'GRANT', 'REVOKE', 'REPLACE', 'MERGE', 'EXEC', 'EXECUTE', 'CALL'
]


def is_sql_valid(sql: str) -> Tuple[bool, Optional[str]]:
    """
    Validate SQL query to ensure it's read-only.
    
    Args:
        sql: SQL query string to validate
        
    Returns:
        Tuple of (is_valid, error_message)
        - is_valid: True if SQL is valid and read-only, False otherwise
        - error_message: Error message if invalid, None if valid
    """
    if not sql or not sql.strip():
        return False, "Empty SQL query"
    
    # Normalize SQL: remove comments and extra whitespace
    normalized_sql = _normalize_sql(sql)
    
    # Check for blocked keywords
    first_word = _extract_first_keyword(normalized_sql)
    
    if first_word and first_word.upper() in BLOCKED_KEYWORDS:
        return False, f"Blocked operation: {first_word.upper()} statements are not allowed. Only SELECT queries are permitted."
    
    # Ensure it's a SELECT statement
    if first_word and first_word.upper() != 'SELECT':
        # Allow WITH (CTE) statements that start with SELECT
        if first_word.upper() == 'WITH':
            # Check if WITH clause contains SELECT
            if 'SELECT' not in normalized_sql.upper():
                return False, "WITH statements must contain SELECT queries. Only SELECT queries are permitted."
        else:
            return False, f"Only SELECT queries are allowed. Found: {first_word.upper()}"
    
    # Additional checks for dangerous patterns
    dangerous_patterns = [
        r'(?i)\bDROP\b',
        r'(?i)\bDELETE\b',
        r'(?i)\bTRUNCATE\b',
        r'(?i)\bALTER\b',
        r'(?i)\bINSERT\b',
        r'(?i)\bUPDATE\b',
    ]
    
    for pattern in dangerous_patterns:
        if re.search(pattern, normalized_sql):
            matched = re.search(pattern, normalized_sql)
            if matched:
                keyword = matched.group(0).upper()
                return False, f"Dangerous operation detected: {keyword}. Only SELECT queries are permitted."
    
    return True, None


def _normalize_sql(sql: str) -> str:
    """Normalize SQL by removing comments and extra whitespace."""
    # Remove single-line comments (--)
    sql = re.sub(r'--.*?$', '', sql, flags=re.MULTILINE)
    
    # Remove multi-line comments (/* */)
    sql = re.sub(r'/\*.*?\*/', '', sql, flags=re.DOTALL)
    
    # Normalize whitespace
    sql = ' '.join(sql.split())
    
    return sql.strip()


def _extract_first_keyword(sql: str) -> Optional[str]:
    """Extract the first SQL keyword from the query."""
    if not sql:
        return None
    
    # Match first word that looks like a SQL keyword
    match = re.match(r'^\s*([A-Za-z_][A-Za-z0-9_]*)', sql, re.IGNORECASE)
    if match:
        return match.group(1)
    
    return None


class ReadOnlySQLValidator:
    """Validator class for enforcing read-only SQL queries."""
    
    @staticmethod
    def validate(sql: str) -> Tuple[bool, Optional[str]]:
        """
        Validate SQL query for read-only operations.
        
        Args:
            sql: SQL query string to validate
            
        Returns:
            Tuple of (is_valid, error_message)
        """
        return is_sql_valid(sql)
    
    @staticmethod
    def raise_if_invalid(sql: str) -> None:
        """
        Validate SQL and raise exception if invalid.
        
        Args:
            sql: SQL query string to validate
            
        Raises:
            ValueError: If SQL is not valid or not read-only
        """
        is_valid, error_message = is_sql_valid(sql)
        if not is_valid:
            raise ValueError(error_message or "Invalid SQL query")
