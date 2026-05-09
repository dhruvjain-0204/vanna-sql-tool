"""Centralized logging configuration for the project."""

import logging
import os
from datetime import datetime
from pathlib import Path

# Base logs directory
LOGS_DIR = Path(__file__).parent.parent / "logs"
LOGS_DIR.mkdir(exist_ok=True)

# Subdirectories for different log types
DEBUG_LOGS_DIR = LOGS_DIR / "debug"
SERVER_LOGS_DIR = LOGS_DIR / "server"
TEST_LOGS_DIR = LOGS_DIR / "test"

# Create subdirectories
DEBUG_LOGS_DIR.mkdir(exist_ok=True)
SERVER_LOGS_DIR.mkdir(exist_ok=True)
TEST_LOGS_DIR.mkdir(exist_ok=True)


def setup_file_logging(
    logger_name: str,
    log_dir: Path,
    log_level: int = logging.DEBUG,
    include_console: bool = False
) -> logging.Logger:
    """
    Set up file logging for a logger.
    
    Args:
        logger_name: Name of the logger
        log_dir: Directory to store log files
        log_level: Logging level
        include_console: Whether to also log to console
        
    Returns:
        Configured logger
    """
    logger = logging.getLogger(logger_name)
    logger.setLevel(log_level)
    
    # Remove existing handlers to avoid duplicates
    logger.handlers.clear()
    
    # Create log filename with timestamp
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = log_dir / f"{logger_name}_{timestamp}.log"
    
    # File handler
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setLevel(log_level)
    file_formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        datefmt='%Y-%m-%d %H:%M:%S'
    )
    file_handler.setFormatter(file_formatter)
    logger.addHandler(file_handler)
    
    # Console handler (optional)
    if include_console:
        console_handler = logging.StreamHandler()
        console_handler.setLevel(log_level)
        console_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        )
        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)
    
    logger.info(f"Logging initialized. Log file: {log_file}")
    
    return logger


def setup_debug_logging(logger_name: str = "debug", include_console: bool = False) -> logging.Logger:
    """Set up logging for debug scripts."""
    return setup_file_logging(logger_name, DEBUG_LOGS_DIR, logging.DEBUG, include_console)


def setup_test_logging(logger_name: str = "test", include_console: bool = False) -> logging.Logger:
    """Set up logging for test scripts."""
    return setup_file_logging(logger_name, TEST_LOGS_DIR, logging.DEBUG, include_console)


def setup_server_logging(logger_name: str = "server", include_console: bool = True) -> logging.Logger:
    """Set up logging for server."""
    return setup_file_logging(logger_name, SERVER_LOGS_DIR, logging.INFO, include_console)


def get_latest_log_file(log_dir: Path) -> Path:
    """Get the most recent log file in a directory."""
    log_files = sorted(log_dir.glob("*.log"), key=os.path.getmtime, reverse=True)
    return log_files[0] if log_files else None
