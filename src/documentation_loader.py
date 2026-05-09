"""Documentation loader for enhanced schema documentation files."""

import os
from pathlib import Path
from typing import List, Dict, Optional
import logging

logger = logging.getLogger(__name__)


def extract_table_name_from_filename(filename: str) -> str:
    """
    Extract table name from enhanced documentation filename.
    
    Examples:
        accounts_compiled_enhanced.md -> accounts
        conversation_analytics_compiled_enhanced.md -> conversation_analytics
        dim_agent_overview_compiled.md -> dim_agent_overview
    
    Args:
        filename: Filename (with or without path)
        
    Returns:
        Extracted table name
    """
    # Get just the filename without path
    basename = os.path.basename(filename)
    
    # Remove extension
    name_without_ext = os.path.splitext(basename)[0]
    
    # Remove _compiled_enhanced suffix
    if name_without_ext.endswith("_compiled_enhanced"):
        table_name = name_without_ext[:-len("_compiled_enhanced")]
    # Remove _compiled suffix (for files like dim_agent_overview_compiled.md)
    elif name_without_ext.endswith("_compiled"):
        table_name = name_without_ext[:-len("_compiled")]
    else:
        # Fallback: just use the name without extension
        table_name = name_without_ext
    
    return table_name


def load_enhanced_documentation_files(directory_path: str) -> List[Dict[str, str]]:
    """
    Load all enhanced documentation markdown files from directory.
    
    Scans directory for files matching pattern *_compiled_enhanced.md,
    extracts table name from filename, and loads file content.
    
    Args:
        directory_path: Path to directory containing enhanced documentation files
        
    Returns:
        List of dictionaries with keys:
            - table_name: Extracted table name from filename
            - file_name: Original filename
            - content: File content as string
            
    Raises:
        FileNotFoundError: If directory doesn't exist
        IOError: If file reading fails (logged but doesn't stop processing)
    """
    if not os.path.exists(directory_path):
        raise FileNotFoundError(f"Directory not found: {directory_path}")
    
    if not os.path.isdir(directory_path):
        raise ValueError(f"Path is not a directory: {directory_path}")
    
    documentation_files = []
    directory = Path(directory_path)
    
    # Find all files matching pattern
    pattern = "*_compiled_enhanced.md"
    matching_files = list(directory.glob(pattern))
    
    logger.info(f"Found {len(matching_files)} enhanced documentation files in {directory_path}")
    
    for file_path in matching_files:
        try:
            # Extract table name from filename
            table_name = extract_table_name_from_filename(file_path.name)
            
            # Read file content
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            documentation_files.append({
                "table_name": table_name,
                "file_name": file_path.name,
                "content": content
            })
            
            logger.debug(f"Loaded documentation for table '{table_name}' from {file_path.name}")
            
        except Exception as e:
            logger.error(f"Failed to load file {file_path}: {str(e)}", exc_info=True)
            # Continue processing other files even if one fails
            continue
    
    logger.info(f"Successfully loaded {len(documentation_files)} documentation files")
    return documentation_files


def load_specific_documentation_files(file_paths: List[str]) -> List[Dict[str, str]]:
    """
    Load specific documentation markdown files from provided file paths.
    
    Args:
        file_paths: List of file paths to load
        
    Returns:
        List of dictionaries with keys:
            - table_name: Extracted table name from filename
            - file_name: Original filename
            - content: File content as string
            
    Raises:
        FileNotFoundError: If any file doesn't exist
        IOError: If file reading fails (logged but doesn't stop processing)
    """
    documentation_files = []
    
    for file_path in file_paths:
        if not os.path.exists(file_path):
            logger.warning(f"File not found: {file_path}, skipping...")
            continue
        
        if not os.path.isfile(file_path):
            logger.warning(f"Path is not a file: {file_path}, skipping...")
            continue
        
        try:
            # Extract table name from filename
            table_name = extract_table_name_from_filename(file_path)
            
            # Read file content
            with open(file_path, 'r', encoding='utf-8') as f:
                content = f.read()
            
            documentation_files.append({
                "table_name": table_name,
                "file_name": os.path.basename(file_path),
                "content": content
            })
            
            logger.debug(f"Loaded documentation for table '{table_name}' from {file_path}")
            
        except Exception as e:
            logger.error(f"Failed to load file {file_path}: {str(e)}", exc_info=True)
            # Continue processing other files even if one fails
            continue
    
    logger.info(f"Successfully loaded {len(documentation_files)} documentation files")
    return documentation_files


def validate_documentation_file(file_info: Dict[str, str]) -> bool:
    """
    Validate that a documentation file has required fields and non-empty content.
    
    Args:
        file_info: Dictionary with table_name, file_name, content
        
    Returns:
        True if valid, False otherwise
    """
    required_keys = ["table_name", "file_name", "content"]
    
    for key in required_keys:
        if key not in file_info:
            logger.warning(f"Missing required key '{key}' in file info")
            return False
    
    if not file_info["table_name"]:
        logger.warning(f"Empty table_name in file {file_info.get('file_name', 'unknown')}")
        return False
    
    if not file_info["content"] or not file_info["content"].strip():
        logger.warning(f"Empty content in file {file_info['file_name']}")
        return False
    
    return True
