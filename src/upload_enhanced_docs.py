"""Standalone script to upload enhanced documentation files to Pinecone.

This script uploads only the enhanced documentation files without extracting
or storing DDL statements. Use this when you only need to update documentation.
"""

import os
import sys
import argparse
from pathlib import Path
from typing import Optional, List
import io

# Fix Windows console encoding issues
if sys.platform == 'win32':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

from src.config import Config
from src.pinecone_vector_store import PineconeVectorStore
from src.documentation_loader import (
    load_enhanced_documentation_files, 
    load_specific_documentation_files,
    validate_documentation_file
)


def upload_enhanced_documentation_only(
    enhanced_docs_directory: Optional[str] = None,
    file_paths: Optional[List[str]] = None,
    vector_store: Optional[PineconeVectorStore] = None
) -> None:
    """
    Upload enhanced documentation files to Pinecone without DDL extraction.
    
    Args:
        enhanced_docs_directory: Optional path to directory containing *_compiled_enhanced.md files
        file_paths: Optional list of specific file paths to upload
        vector_store: Optional vector store instance. If None, creates new one.
        
    Note:
        Either enhanced_docs_directory or file_paths must be provided, but not both.
    """
    print("=" * 60)
    print("Enhanced Documentation Upload Script")
    print("=" * 60)
    
    # Validate arguments
    if not enhanced_docs_directory and not file_paths:
        raise ValueError("Either enhanced_docs_directory or file_paths must be provided")
    
    if enhanced_docs_directory and file_paths:
        raise ValueError("Cannot specify both enhanced_docs_directory and file_paths")
    
    # Initialize vector store
    if vector_store is None:
        print("Initializing Pinecone vector store...")
        try:
            vector_store = PineconeVectorStore()
            print("✓ Pinecone vector store initialized")
        except Exception as e:
            print(f"✗ Failed to initialize Pinecone vector store: {str(e)}")
            raise
    
    # Load enhanced documentation files
    if file_paths:
        print(f"\nLoading {len(file_paths)} specific documentation file(s)...")
        try:
            doc_files = load_specific_documentation_files(file_paths)
            print(f"✓ Found {len(doc_files)} documentation files")
        except Exception as e:
            print(f"✗ Failed to load documentation files: {str(e)}")
            raise
    else:
        print(f"\nLoading enhanced documentation files from directory: {enhanced_docs_directory}")
        try:
            doc_files = load_enhanced_documentation_files(enhanced_docs_directory)
            print(f"✓ Found {len(doc_files)} documentation files")
        except Exception as e:
            print(f"✗ Failed to load documentation files: {str(e)}")
            raise
    
    if not doc_files:
        print("⚠ No documentation files found. Exiting.")
        return
    
    # Validate files
    print("\nValidating documentation files...")
    valid_files = []
    for file_info in doc_files:
        if validate_documentation_file(file_info):
            valid_files.append(file_info)
        else:
            print(f"⚠ Skipping invalid file: {file_info.get('file_name', 'unknown')}")
    
    if not valid_files:
        print("✗ No valid documentation files found. Exiting.")
        return
    
    print(f"✓ {len(valid_files)} valid files ready for upload")
    
    # Upload to Pinecone
    print("\nUploading documentation to Pinecone...")
    print("-" * 60)
    
    uploaded_count = 0
    skipped_count = 0
    error_count = 0
    
    for i, file_info in enumerate(valid_files, 1):
        table_name = file_info["table_name"]
        file_name = file_info["file_name"]
        content = file_info["content"]
        
        try:
            # Upload with metadata
            doc_id = vector_store.add_documentation(
                doc=content,
                table_name=table_name,
                file_name=file_name,
                source_type="enhanced_schema_doc"
            )
            
            uploaded_count += 1
            print(f"[{i}/{len(valid_files)}] ✓ Uploaded: {file_name} (table: {table_name})")
            print(f"         ID: {doc_id}")
            
            # Progress indicator every 10 files
            if i % 10 == 0:
                print(f"         Progress: {i}/{len(valid_files)} files processed...")
                
        except Exception as e:
            error_count += 1
            print(f"[{i}/{len(valid_files)}] ✗ Error uploading {file_name}: {str(e)}")
            continue
    
    # Summary
    print("-" * 60)
    print("\nUpload Summary:")
    print(f"  ✓ Successfully uploaded: {uploaded_count}")
    if skipped_count > 0:
        print(f"  ⚠ Skipped: {skipped_count}")
    if error_count > 0:
        print(f"  ✗ Errors: {error_count}")
    print(f"  Total files processed: {len(valid_files)}")
    print("=" * 60)
    
    if uploaded_count > 0:
        print("\n✓ Enhanced documentation upload completed successfully!")
        print(f"  {uploaded_count} documentation chunks are now available in Pinecone.")
    else:
        print("\n✗ No files were uploaded. Please check the errors above.")


def get_default_directory() -> str:
    """Get default directory path from environment or use hardcoded default."""
    env_path = os.getenv("ENHANCED_DOCS_DIRECTORY")
    if env_path:
        return env_path
    
    # Default path
    return r"E:\Cursor Files\Database Schema\Rails_CH_schema\combined_schemas\markdown"


def main():
    """Main entry point for command-line execution."""
    parser = argparse.ArgumentParser(
        description="Upload enhanced documentation files to Pinecone vector store",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Use default directory
  python -m src.upload_enhanced_docs
  
  # Specify directory
  python -m src.upload_enhanced_docs --directory "path/to/markdown/files"
  
  # Upload specific files
  python -m src.upload_enhanced_docs --files file1.md file2.md file3.md
  
  # Use environment variable for directory
  export ENHANCED_DOCS_DIRECTORY="path/to/markdown/files"
  python -m src.upload_enhanced_docs
        """
    )
    
    default_dir = get_default_directory()
    parser.add_argument(
        "--directory",
        "-d",
        type=str,
        default=None,
        help=f"Directory containing *_compiled_enhanced.md files (default: {default_dir} if --files not specified)"
    )
    
    parser.add_argument(
        "--files",
        "-f",
        nargs="+",
        type=str,
        default=None,
        help="Specific markdown files to upload (can specify multiple files)"
    )
    
    args = parser.parse_args()
    
    # Determine which mode to use
    if args.files:
        # File list mode
        file_paths = [os.path.abspath(f) for f in args.files]
        
        # Validate files exist
        for file_path in file_paths:
            if not os.path.exists(file_path):
                print(f"✗ Error: File not found: {file_path}")
                sys.exit(1)
            if not os.path.isfile(file_path):
                print(f"✗ Error: Path is not a file: {file_path}")
                sys.exit(1)
        
        # Run upload with file list
        try:
            upload_enhanced_documentation_only(file_paths=file_paths)
        except KeyboardInterrupt:
            print("\n\n⚠ Upload interrupted by user")
            sys.exit(1)
        except Exception as e:
            print(f"\n✗ Fatal error: {str(e)}")
            import traceback
            traceback.print_exc()
            sys.exit(1)
    else:
        # Directory mode
        directory = args.directory if args.directory else default_dir
        
        # Validate directory exists
        if not os.path.exists(directory):
            print(f"✗ Error: Directory not found: {directory}")
            sys.exit(1)
        
        if not os.path.isdir(directory):
            print(f"✗ Error: Path is not a directory: {directory}")
            sys.exit(1)
        
        # Run upload with directory
        try:
            upload_enhanced_documentation_only(enhanced_docs_directory=directory)
        except KeyboardInterrupt:
            print("\n\n⚠ Upload interrupted by user")
            sys.exit(1)
        except Exception as e:
            print(f"\n✗ Fatal error: {str(e)}")
            import traceback
            traceback.print_exc()
            sys.exit(1)


if __name__ == "__main__":
    main()
