from __future__ import annotations

from django.core.files.base import ContentFile
from django.core.files.storage import storages
from django.test import override_settings

from neuromancers_network.core.bootstrap_page import SNAPSHOT_NAME

SNAPSHOT = (
    b"<!DOCTYPE html><html><head><style>body{}</style></head><body>ok</body></html>"
)


def test_bootstrap_storage_round_trip(tmp_path) -> None:
    storage_config = {
        "bootstrap": {
            "BACKEND": "django.core.files.storage.FileSystemStorage",
            "OPTIONS": {"location": str(tmp_path)},
        },
    }

    with override_settings(STORAGES=storage_config):
        storage = storages["bootstrap"]
        stored_name = storage.save(SNAPSHOT_NAME, ContentFile(SNAPSHOT))

        assert stored_name == SNAPSHOT_NAME
        with storage.open(SNAPSHOT_NAME, "rb") as handle:
            assert handle.read() == SNAPSHOT
        assert (tmp_path / SNAPSHOT_NAME).is_file()
