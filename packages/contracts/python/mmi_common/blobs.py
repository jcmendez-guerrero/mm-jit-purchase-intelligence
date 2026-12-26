"""Event payload storage shared by every service (feature 022, FR-026, ADR-026).

Events carry the address of their payload. Locally all services share one folder (``MMI_BLOB_ROOT``); in Azure they read
and write Blob Storage with their managed identity (``MMI_BLOB_ACCOUNT_URL``): service events go to ``MMI_EVENT_CONTAINER``
and the connector's raw payloads are read from ``MMI_BLOB_CONTAINER``. An address outside the store, or a blob that does
not exist, raises ``BlobNotFoundError`` (the message is poison); any other storage error passes through so it is retried.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

EVENT_CONTAINER = "event-payloads"
RAW_CONTAINER = "raw-payloads"


class BlobNotFoundError(LookupError):
    """The payload is missing or its address is not one of this store's: retrying cannot help."""


class FileBlobs:
    def __init__(self, root: Path | str) -> None:
        self.root = Path(root).resolve()

    def put(self, name: str, data: bytes) -> str:
        full = os.path.normpath(os.path.join(self.root, name))
        if not full.startswith(f"{self.root}{os.sep}"):
            raise ValueError("blob name escapes the store")
        path = Path(full).resolve()                             # again, for a link inside the store that leads out of it
        if self.root not in path.parents:
            raise ValueError("blob name escapes the store")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path.as_uri()

    def get(self, uri: str) -> bytes:
        if not uri.startswith("file://"):
            raise BlobNotFoundError("not a local address")
        path = Path(unquote(urlsplit(uri).path)).resolve()
        if self.root not in path.parents:
            raise BlobNotFoundError("address outside the store")
        try:
            return path.read_bytes()
        except FileNotFoundError as exc:
            raise BlobNotFoundError("missing payload") from exc


class AzureBlobs:
    """``service`` is a BlobServiceClient. Writes go to ``container``; reads accept it and the ``readable`` containers only."""

    def __init__(self, service: Any, container: str, readable: tuple[str, ...] = ()) -> None:
        own = urlsplit(service.url)
        self._service = service
        self._container = container
        self._readable = {container, *readable}
        self._origin = (own.scheme, own.netloc)
        self._account_path = own.path.strip("/")      # Azurite puts the account name in the path

    def put(self, name: str, data: bytes) -> str:
        blob = self._service.get_blob_client(self._container, name)
        blob.upload_blob(data, overwrite=True)
        return str(blob.url)

    def get(self, uri: str) -> bytes:
        from azure.core.exceptions import ResourceNotFoundError  # type: ignore[import-not-found]

        parts = urlsplit(uri)
        path = unquote(parts.path).strip("/")
        if (parts.scheme, parts.netloc) != self._origin:
            raise BlobNotFoundError("foreign account")
        if self._account_path:
            if not path.startswith(self._account_path + "/"):
                raise BlobNotFoundError("foreign account")
            path = path[len(self._account_path) + 1:]
        container, _, name = path.partition("/")
        if container not in self._readable or not name:
            raise BlobNotFoundError("foreign container")
        try:
            return bytes(self._service.get_blob_client(container, name).download_blob().readall())
        except ResourceNotFoundError as exc:
            raise BlobNotFoundError("missing payload") from exc


def blobs_from_env(default_root: Path | str | None = None) -> FileBlobs | AzureBlobs:
    """``default_root`` is used only in ``dev`` when neither setting is present (a service's local default folder)."""
    if root := os.environ.get("MMI_BLOB_ROOT"):
        return FileBlobs(root)
    if url := os.environ.get("MMI_BLOB_ACCOUNT_URL"):
        from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]
        from azure.storage.blob import BlobServiceClient  # type: ignore[import-not-found]

        service = BlobServiceClient(url, credential=DefaultAzureCredential())
        return AzureBlobs(service, os.environ.get("MMI_EVENT_CONTAINER", EVENT_CONTAINER), readable=(os.environ.get("MMI_BLOB_CONTAINER", RAW_CONTAINER),))
    if (conn := os.environ.get("MMI_BLOB_CONNECTION")) and os.environ.get("MMI_ENV", "dev") == "dev":
        # Azurite only (local stack and the blob end-to-end test); deployed services always use the managed identity above
        from azure.storage.blob import BlobServiceClient  # type: ignore[import-not-found]

        service = BlobServiceClient.from_connection_string(conn)
        container = os.environ.get("MMI_EVENT_CONTAINER", EVENT_CONTAINER)
        for name in (container, os.environ.get("MMI_BLOB_CONTAINER", RAW_CONTAINER)):
            try:
                service.create_container(name)
            except Exception:  # noqa: S110 - already exists
                pass
        return AzureBlobs(service, container, readable=(os.environ.get("MMI_BLOB_CONTAINER", RAW_CONTAINER),))
    if os.environ.get("MMI_ENV", "dev") == "dev" and default_root is not None:
        return FileBlobs(default_root)
    raise RuntimeError("payload storage not configured: set MMI_BLOB_ROOT (files) or MMI_BLOB_ACCOUNT_URL (Azure Blob Storage)")
