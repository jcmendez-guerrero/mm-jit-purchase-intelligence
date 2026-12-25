"""Feature 022 (FR-026, ADR-026): one payload store for every service, files locally and Blob Storage in Azure. Synthetic data only."""

import pytest
from azurite_fixture import available, azurite
from mmi_common.blobs import AzureBlobs, BlobNotFoundError, FileBlobs, blobs_from_env


def test_file_round_trip(tmp_path):
    store = FileBlobs(tmp_path)
    uri = store.put("events/demand/2026-12-20-abc.json", b"{}")
    assert uri.startswith("file://") and store.get(uri) == b"{}"


@pytest.mark.parametrize("name", ["../escape.json", "/etc/passwd", "a/../../escape.json"])
def test_put_rejects_a_name_that_escapes_the_store(tmp_path, name):
    with pytest.raises(ValueError):
        FileBlobs(tmp_path / "store").put(name, b"x")


def test_get_outside_the_store_or_missing_is_not_found(tmp_path):
    (tmp_path / "other.json").write_bytes(b"x")
    store = FileBlobs(tmp_path / "store")
    with pytest.raises(BlobNotFoundError):
        store.get((tmp_path / "other.json").as_uri())
    with pytest.raises(BlobNotFoundError):
        store.get((tmp_path / "store" / "missing.json").as_uri())
    with pytest.raises(BlobNotFoundError):
        store.get("https://acct.blob.core.windows.net/event-payloads/x.json")


def test_factory_uses_the_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("MMI_BLOB_ROOT", str(tmp_path))
    monkeypatch.delenv("MMI_BLOB_ACCOUNT_URL", raising=False)
    assert isinstance(blobs_from_env(), FileBlobs)


def test_factory_outside_dev_without_settings_names_them(monkeypatch):
    for var in ("MMI_BLOB_ROOT", "MMI_BLOB_ACCOUNT_URL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("MMI_ENV", "prod")
    with pytest.raises(RuntimeError, match=r"MMI_BLOB_ROOT.*MMI_BLOB_ACCOUNT_URL"):
        blobs_from_env()


def test_factory_in_dev_without_settings_uses_the_default_folder(monkeypatch, tmp_path):
    for var in ("MMI_BLOB_ROOT", "MMI_BLOB_ACCOUNT_URL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("MMI_ENV", "dev")
    store = blobs_from_env(default_root=tmp_path)
    assert isinstance(store, FileBlobs) and store.root == tmp_path.resolve()


@pytest.mark.skipif(not available(), reason="needs Docker and RUN_AZURITE=1")
def test_blob_round_trip_and_foreign_addresses():
    from azure.storage.blob import BlobServiceClient

    with azurite() as conn:
        service = BlobServiceClient.from_connection_string(conn)
        for c in ("event-payloads", "raw-payloads", "other"):
            service.create_container(c)
        service.get_blob_client("raw-payloads", "raw/lots/r.json").upload_blob(b"raw")
        service.get_blob_client("other", "x.json").upload_blob(b"x")
        store = AzureBlobs(service, "event-payloads", readable=("raw-payloads",))
        uri = store.put("events/demand/d.json", b"{}")
        assert store.get(uri) == b"{}"
        assert store.get(uri.replace("event-payloads/events/demand/d.json", "raw-payloads/raw/lots/r.json")) == b"raw"
        with pytest.raises(BlobNotFoundError):
            store.get(uri.replace("event-payloads/events/demand/d.json", "other/x.json"))
        with pytest.raises(BlobNotFoundError):
            store.get(uri.replace("127.0.0.1", "evil.example"))
        with pytest.raises(BlobNotFoundError):
            store.get(uri.replace("d.json", "missing.json"))


def test_an_azurite_connection_string_is_refused_outside_dev(monkeypatch):
    """Feature 022 (T050): the connection string is for the local Azurite stack only; deployed services use their identity."""
    for var in ("MMI_BLOB_ROOT", "MMI_BLOB_ACCOUNT_URL"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("MMI_BLOB_CONNECTION", "UseDevelopmentStorage=true")
    monkeypatch.setenv("MMI_ENV", "prod")
    with pytest.raises(RuntimeError):
        blobs_from_env()


@pytest.mark.skipif(not available(), reason="needs Docker and RUN_AZURITE=1")
def test_the_factory_reaches_azurite_with_a_connection_string_in_dev(monkeypatch):
    with azurite() as conn:
        for var in ("MMI_BLOB_ROOT", "MMI_BLOB_ACCOUNT_URL"):
            monkeypatch.delenv(var, raising=False)
        monkeypatch.setenv("MMI_BLOB_CONNECTION", conn)
        monkeypatch.setenv("MMI_ENV", "dev")
        store = blobs_from_env()
        uri = store.put("events/x.json", b"{}")
        assert store.get(uri) == b"{}"
