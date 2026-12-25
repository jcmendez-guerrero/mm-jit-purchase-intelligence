"""T153 / feature 022: inventory-service reads the connector's raw payloads from blob storage (Azurite). Needs Docker and RUN_AZURITE=1."""

import pytest
from azurite_fixture import available, azurite
from mmi_common.blobs import AzureBlobs

pytestmark = pytest.mark.skipif(not available(), reason="needs Docker and RUN_AZURITE=1")


def test_reader_fetches_the_payload_by_the_uri_the_connector_published():
    from azure.storage.blob import BlobServiceClient

    with azurite() as conn:
        service = BlobServiceClient.from_connection_string(conn)
        service.create_container("raw-payloads")
        blob = service.get_blob_client("raw-payloads", "raw/movements/2026/11/05/run-1.json")
        blob.upload_blob(b'{"kind":"movements"}')
        assert AzureBlobs(service, "event-payloads", readable=("raw-payloads",)).get(blob.url) == b'{"kind":"movements"}'
