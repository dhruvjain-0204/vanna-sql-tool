"""Run ad-hoc SQL against ClickHouse using project .env credentials."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from typing import Optional

import clickhouse_connect

from src.config import Config
from src.sql_validator import ReadOnlySQLValidator

try:
    from clickhouse_driver import Client as NativeClient

    NATIVE_DRIVER_AVAILABLE = True
except ImportError:
    NativeClient = None
    NATIVE_DRIVER_AVAILABLE = False


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Execute SQL on ClickHouse using credentials from .env"
    )
    parser.add_argument(
        "--sql",
        type=str,
        help="SQL query string to execute",
    )
    parser.add_argument(
        "--file",
        type=str,
        help="Path to a .sql file to execute",
    )
    parser.add_argument(
        "--allow-write",
        action="store_true",
        help="Skip read-only validation (use carefully)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=200,
        help="Max rows to print to console (default: 200)",
    )
    return parser.parse_args()


def read_sql_from_prompt() -> str:
    print("Paste SQL, then type a line containing only GO and press Enter.")
    print("Example:")
    print("  SELECT * FROM my_table LIMIT 10")
    print("  GO")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() == "GO":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def resolve_sql(sql_arg: Optional[str], file_arg: Optional[str]) -> str:
    if sql_arg and file_arg:
        raise ValueError("Use either --sql or --file, not both.")
    if sql_arg:
        return sql_arg.strip()
    if file_arg:
        file_path = Path(file_arg)
        if not file_path.exists():
            raise FileNotFoundError(f"SQL file not found: {file_path}")
        return file_path.read_text(encoding="utf-8").strip()
    return read_sql_from_prompt()


def print_results(column_names: list[str], rows: list[tuple], max_rows: int) -> None:
    print(f"\nColumns ({len(column_names)}): {', '.join(column_names)}")
    print(f"Returned rows: {len(rows)}")

    if not rows:
        return

    display_rows = rows[:max_rows]
    for i, row in enumerate(display_rows, start=1):
        print(f"{i:>4}: {row}")

    if len(rows) > max_rows:
        print(f"... truncated output, showing first {max_rows} rows ...")


def connect_with_fallback(cfg: dict):
    """
    Connect to ClickHouse using native protocol for port 9000 when available,
    with HTTP/HTTPS fallback.
    """
    host = cfg["host"]
    port = cfg["port"]
    user = cfg["user"]
    password = cfg["password"]
    database = cfg["database"]
    max_retries = 3
    retry_delay = 2

    if port == 9000 and NATIVE_DRIVER_AVAILABLE:
        for secure_setting in (False, True):
            for attempt in range(max_retries):
                try:
                    native_client = NativeClient(
                        host=host,
                        port=port,
                        user=user,
                        password=password,
                        database=database,
                        secure=secure_setting,
                        verify=False,
                    )
                    native_client.execute("SELECT 1")
                    mode = "native-tls" if secure_setting else "native"
                    return native_client, mode
                except Exception:
                    if attempt < max_retries - 1:
                        time.sleep(retry_delay)

    ports_to_try = [8123] if port == 9000 else [port]
    interfaces_to_try = ["http", "https"]
    last_error = None

    for interface in interfaces_to_try:
        for http_port in ports_to_try:
            for attempt in range(max_retries):
                try:
                    client = clickhouse_connect.get_client(
                        host=host,
                        port=http_port,
                        username=user,
                        password=password,
                        database=database,
                        interface=interface,
                    )
                    client.command("SELECT 1")
                    return client, f"{interface}:{http_port}"
                except Exception as exc:
                    last_error = exc
                    if attempt < max_retries - 1:
                        time.sleep(retry_delay)

    raise ConnectionError(
        f"Failed to connect to ClickHouse with native and HTTP(S) fallbacks. Last error: {last_error}"
    )


def main() -> int:
    args = parse_args()

    try:
        sql = resolve_sql(args.sql, args.file)
        if not sql:
            raise ValueError("No SQL provided.")

        if not args.allow_write:
            ReadOnlySQLValidator.raise_if_invalid(sql)

        cfg = Config.get_clickhouse_config()
        missing = [k for k, v in cfg.items() if not v]
        if missing:
            raise ValueError(
                f"Missing ClickHouse config values in .env: {', '.join(missing)}"
            )

        client, mode = connect_with_fallback(cfg)
        print(f"Connected using: {mode}")

        if hasattr(client, "query"):
            result = client.query(sql)
            print_results(result.column_names, result.result_rows, args.limit)
            client.close()
        else:
            result = client.execute(sql, with_column_types=True)
            rows = result[0]
            column_types = result[1]
            column_names = [col[0] for col in column_types]
            print_results(column_names, rows, args.limit)
            client.disconnect()
        return 0

    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
