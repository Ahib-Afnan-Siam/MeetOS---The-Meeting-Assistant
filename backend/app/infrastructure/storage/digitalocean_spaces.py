"""DigitalOcean Spaces Object Storage Provider."""
from __future__ import annotations

import boto3
from botocore.exceptions import ClientError
from pathlib import Path
from typing import Optional

from app.infrastructure.config import get_settings
from app.infrastructure.storage.object_storage import ObjectStorageProvider
from app.infrastructure.utils.helpers import run_blocking


class DigitalOceanSpacesProvider(ObjectStorageProvider):
    """DigitalOcean Spaces implementation of ObjectStorageProvider."""

    def __init__(self):
        self.settings = get_settings()
        missing = []
        if not self.settings.spaces_access_key:
            missing.append("SPACES_ACCESS_KEY")
        if not self.settings.spaces_secret_key:
            missing.append("SPACES_SECRET_KEY")
        if not self.settings.spaces_bucket:
            missing.append("SPACES_BUCKET")
        if not self.settings.spaces_endpoint:
            missing.append("SPACES_ENDPOINT")
        if missing:
            raise RuntimeError(
                "Object storage is not configured. Missing: " + ", ".join(missing)
            )
        self._client = None

    @property
    def client(self):
        """Lazy-initialized boto3 client for DigitalOcean Spaces."""
        if not self._client:
            endpoint = self.settings.spaces_endpoint.strip()
            if endpoint.endswith("/"):
                endpoint = endpoint[:-1]
            self._client = boto3.client(
                "s3",
                endpoint_url=endpoint,
                aws_access_key_id=self.settings.spaces_access_key,
                aws_secret_access_key=self.settings.spaces_secret_key,
            )
        return self._client

    async def upload_file(
        self,
        local_path: Path,
        object_key: str
    ) -> None:
        """Upload a local file to DigitalOcean Spaces."""
        def _sync_upload():
            self.client.upload_file(
                Filename=str(local_path),
                Bucket=self.settings.spaces_bucket,
                Key=object_key,
            )

        await run_blocking(_sync_upload)

    async def delete_file(
        self,
        object_key: str
    ) -> None:
        """Delete a file from DigitalOcean Spaces."""
        def _sync_delete():
            self.client.delete_object(
                Bucket=self.settings.spaces_bucket,
                Key=object_key,
            )

        await run_blocking(_sync_delete)

    async def generate_download_url(
        self,
        object_key: str,
        expires_in: int = 3600  # 1 hour default
    ) -> str:
        """Generate a pre-signed URL for downloading a file from Spaces."""
        def _sync_generate():
            return self.client.generate_presigned_url(
                ClientMethod="get_object",
                Params={
                    "Bucket": self.settings.spaces_bucket,
                    "Key": object_key,
                },
                ExpiresIn=expires_in,
            )

        return await run_blocking(_sync_generate)
