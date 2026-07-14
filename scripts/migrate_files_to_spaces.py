"""One-time migration script to move existing meeting files to DigitalOcean Spaces."""
from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Optional

import oracledb

from app.infrastructure.config import get_settings
from app.services.file_service import FileService


def get_sync_connection(settings):
    """Get a synchronous Oracle connection."""
    return oracledb.connect(
        user=settings.oracle_user,
        password=settings.oracle_password,
        dsn=settings.oracle_dsn,
    )


def get_meeting_files_without_object_key():
    """Get all meeting files that don't have an object_key set yet."""
    settings = get_settings()
    conn = get_sync_connection(settings)
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT file_id, session_id, file_name, file_type, storage_path 
            FROM meeting_files 
            WHERE object_key IS NULL 
            ORDER BY session_id, created_at
            """
        )
        rows = cursor.fetchall()
        return [
            {
                "file_id": row[0],
                "session_id": row[1],
                "file_name": row[2],
                "file_type": row[3],
                "storage_path": row[4]
            }
            for row in rows
        ]
    finally:
        conn.close()


def update_meeting_file(file_id: int, object_key: str, storage_provider: str):
    """Update a meeting file record with object_key and storage_provider."""
    settings = get_settings()
    conn = get_sync_connection(settings)
    try:
        cursor = conn.cursor()
        cursor.execute(
            """
            UPDATE meeting_files 
            SET object_key = :1, storage_provider = :2
            WHERE file_id = :3
            """,
            [object_key, storage_provider, file_id]
        )
        conn.commit()
    finally:
        conn.close()


async def migrate_file(file_info: dict, file_service: FileService):
    """Migrate a single file to Spaces."""
    file_id = file_info["file_id"]
    session_id = file_info["session_id"]
    file_name = file_info["file_name"]
    storage_path = file_info["storage_path"]
    
    file_path = Path(storage_path) if storage_path else None
    
    if not file_path or not file_path.exists():
        # Try to find the file in the standard meeting directory
        settings = get_settings()
        standard_path = settings.session_dir(session_id) / file_name
        if standard_path.exists():
            file_path = standard_path
        else:
            print(f"Warning: File not found for file_id={file_id}, session_id={session_id}, file_name={file_name}")
            return False
    
    try:
        # Upload to Spaces
        object_key = await file_service.upload_artifact(session_id, file_path, file_info["file_type"])
        
        # Update Oracle record
        update_meeting_file(file_id, object_key, "digitalocean_spaces")
        
        print(f"Successfully migrated: session_id={session_id}, file_name={file_name}")
        return True
    except Exception as e:
        print(f"Error migrating file_id={file_id}: {str(e)}")
        return False


async def main():
    """Main migration function."""
    settings = get_settings()
    file_service = FileService()
    
    print("Starting file migration to DigitalOcean Spaces...")
    
    files_to_migrate = get_meeting_files_without_object_key()
    
    if not files_to_migrate:
        print("No files to migrate. All meeting files already have object_key set.")
        return
    
    print(f"Found {len(files_to_migrate)} files to migrate.")
    
    success_count = 0
    failure_count = 0
    
    for file_info in files_to_migrate:
        success = await migrate_file(file_info, file_service)
        if success:
            success_count += 1
        else:
            failure_count += 1
    
    print(f"\nMigration complete!")
    print(f"Successfully migrated: {success_count} files")
    print(f"Failed to migrate: {failure_count} files")


if __name__ == "__main__":
    asyncio.run(main())
