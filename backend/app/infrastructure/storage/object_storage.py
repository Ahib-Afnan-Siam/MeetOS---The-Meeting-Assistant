"""Object Storage Provider Interface."""
from __future__ import annotations

import abc
from pathlib import Path


class ObjectStorageProvider(abc.ABC):
    """Abstract base class for object storage providers (e.g., DigitalOcean Spaces, S3)."""

    @abc.abstractmethod
    async def upload_file(
        self,
        local_path: Path,
        object_key: str
    ) -> None:
        """Upload a local file to object storage.

        Args:
            local_path: Path to the local file to upload.
            object_key: Key to store the file under in object storage.
        """
        pass

    @abc.abstractmethod
    async def delete_file(
        self,
        object_key: str
    ) -> None:
        """Delete a file from object storage.

        Args:
            object_key: Key of the file to delete.
        """
        pass

    @abc.abstractmethod
    async def generate_download_url(
        self,
        object_key: str,
        expires_in: int = 3600  # 1 hour default
    ) -> str:
        """Generate a pre-signed URL for downloading a file.

        Args:
            object_key: Key of the file to generate a download URL for.
            expires_in: Number of seconds the URL should be valid for.

        Returns:
            Pre-signed download URL.
        """
        pass
