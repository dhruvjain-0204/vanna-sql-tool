"""
Upload Active Clients CSV rows as lc_business_context vectors.

Vector metadata isolation:
- type = "lc_business_context"
- subtype = "lc_client_name_id"

Embedded text format (strict):
Client: <client_name>
Client_ID: <client_id>
"""

import argparse
import csv
import os
from typing import List, Dict

from src.pinecone_vector_store import PineconeVectorStore


def build_embedded_text(client_name: str, client_id: str) -> str:
    """Build strict embedded text payload for each client."""
    return f"Client: {client_name}\nClient_ID: {client_id}"


def load_clients_from_csv(csv_path: str, has_header: bool = True) -> List[Dict[str, str]]:
    """
    Load client rows from CSV.

    Expected layout:
    - Column 1: client_id
    - Column 2: client_name
    """
    records: List[Dict[str, str]] = []
    with open(csv_path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        for row_index, row in enumerate(reader, start=1):
            if not row or len(row) < 2:
                continue

            if has_header and row_index == 1:
                continue

            client_id = str(row[0]).strip()
            client_name = str(row[1]).strip()
            if not client_id or not client_name:
                continue

            records.append({
                "client_id": client_id,
                "client_name": client_name,
                "row_number": row_index,
            })
    return records


def upload_clients(
    csv_path: str,
    has_header: bool = True,
    batch_size: int = 50,
    max_rows: int = 0,
) -> None:
    """Upload CSV client rows to Pinecone as lc_business_context vectors."""
    if not os.path.exists(csv_path):
        raise FileNotFoundError(f"CSV file not found: {csv_path}")

    vector_store = PineconeVectorStore()
    clients = load_clients_from_csv(csv_path=csv_path, has_header=has_header)
    if max_rows > 0:
        clients = clients[:max_rows]

    total = len(clients)
    if total == 0:
        print("No client rows found in CSV.")
        return

    source_file = os.path.basename(csv_path)
    print("=" * 60)
    print("Uploading LC Business Context Client Vectors")
    print("=" * 60)
    print(f"CSV: {csv_path}")
    print(f"Rows to process: {total}")
    print(f"Namespace: {vector_store.namespace or '<default>'}")
    print("")

    uploaded = 0
    failed = 0

    for index, client in enumerate(clients, start=1):
        client_id = client["client_id"]
        client_name = client["client_name"]
        row_number = client["row_number"]
        context_text = build_embedded_text(client_name=client_name, client_id=client_id)

        try:
            vector_store.add_lc_business_context_client(
                client_id=client_id,
                client_name=client_name,
                business_context=context_text,
                source_file=source_file,
                source_kind="csv",
                row_number=row_number,
            )
            uploaded += 1
        except Exception as exc:
            failed += 1
            print(f"[{index}/{total}] Failed for client_id={client_id}: {exc}")

        if index % batch_size == 0 or index == total:
            print(f"Processed {index}/{total} rows (uploaded={uploaded}, failed={failed})")

    print("")
    print("=" * 60)
    print("Upload Complete")
    print("=" * 60)
    print(f"Total rows: {total}")
    print(f"Uploaded: {uploaded}")
    print(f"Failed: {failed}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Upload lc_business_context client vectors from CSV"
    )
    parser.add_argument(
        "--csv-path",
        type=str,
        default=r"C:\Users\DJ\Downloads\Copy of Active Clients List  - Feb 2026 - Vanna Upload.csv",
        help="Path to CSV file (col1=client_id, col2=client_name)",
    )
    parser.add_argument(
        "--no-header",
        action="store_true",
        help="Set if the CSV does not contain a header row",
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=50,
        help="Progress print interval (rows)",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=0,
        help="Optional limit for test uploads (0 = all rows)",
    )
    args = parser.parse_args()

    upload_clients(
        csv_path=args.csv_path,
        has_header=not args.no_header,
        batch_size=args.batch_size,
        max_rows=args.max_rows,
    )


if __name__ == "__main__":
    main()
