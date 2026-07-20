"""File Service Layer for handling object storage operations consistently."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from app.infrastructure.config import get_settings
from app.infrastructure.storage.digitalocean_spaces import DigitalOceanSpacesProvider


class FileService:
    """Centralized file service for managing meeting artifacts in object storage."""
    
    def __init__(self):
        self.settings = get_settings()
        self.storage = DigitalOceanSpacesProvider()

    def _normalized_prefix(self) -> str:
        """Return a clean key prefix without leading/trailing slashes."""
        raw = (self.settings.spaces_key_prefix or "").strip()
        return raw.strip("/")
        
    def _get_object_key(self, session_id: str, file_name: str) -> str:
        """Generate the standard object key format inside the configured prefix."""
        base_key = f"MBOT/{session_id}/{file_name}"
        prefix = self._normalized_prefix()
        return f"{prefix}/{base_key}" if prefix else base_key
        
    async def upload_artifact(
        self,
        session_id: str,
        file_path: Path,
        file_type: Optional[str] = None
    ) -> str:
        """Upload an artifact to object storage and return the object key."""
        object_key = self._get_object_key(session_id, file_path.name)
        await self.storage.upload_file(file_path, object_key)
        return object_key
        
    async def get_download_url(
        self,
        object_key: str,
        expires_in: int = 3600
    ) -> Optional[str]:
        """Generate a pre-signed download URL for an artifact."""
        return await self.storage.generate_download_url(object_key, expires_in)
        
    async def delete_artifact(self, object_key: str) -> None:
        """Delete an artifact from object storage."""
        await self.storage.delete_file(object_key)
        
    async def delete_meeting_artifacts(self, session_id: str, object_keys: list[str]) -> None:
        """Delete all artifacts for a specific meeting session."""
        for object_key in object_keys:
            await self.delete_artifact(object_key)
