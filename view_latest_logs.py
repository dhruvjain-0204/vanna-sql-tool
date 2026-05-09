"""Utility script to view the latest log files."""

import sys
from pathlib import Path
from src.log_config import DEBUG_LOGS_DIR, TEST_LOGS_DIR, SERVER_LOGS_DIR, get_latest_log_file

# Fix encoding for Windows console
if sys.platform == 'win32':
    sys.stdout.reconfigure(encoding='utf-8')

def view_latest_logs():
    """Display paths to latest log files."""
    print("=" * 60)
    print("Latest Log Files")
    print("=" * 60)
    
    debug_log = get_latest_log_file(DEBUG_LOGS_DIR)
    test_log = get_latest_log_file(TEST_LOGS_DIR)
    server_log = get_latest_log_file(SERVER_LOGS_DIR)
    
    print("\n[Debug Logs]")
    if debug_log:
        print(f"   Latest: {debug_log}")
        print(f"   Size: {debug_log.stat().st_size / 1024:.2f} KB")
    else:
        print("   No debug logs found")
    
    print("\n[Test Logs]")
    if test_log:
        print(f"   Latest: {test_log}")
        print(f"   Size: {test_log.stat().st_size / 1024:.2f} KB")
    else:
        print("   No test logs found")
    
    print("\n[Server Logs]")
    if server_log:
        print(f"   Latest: {server_log}")
        print(f"   Size: {server_log.stat().st_size / 1024:.2f} KB")
    else:
        print("   No server logs found")
    
    print("\n" + "=" * 60)
    print("To view a log file, open it in a text editor or use:")
    print("  PowerShell: Get-Content <log_file_path>")
    print("=" * 60)

if __name__ == "__main__":
    view_latest_logs()
