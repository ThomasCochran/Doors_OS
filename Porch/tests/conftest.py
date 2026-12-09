# SPDX-License-Identifier: GPL-3.0-or-later
import json
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parent / "fixtures"
APP_IDS = sorted(p.stem for p in (FIXTURES / "flatpakref").glob("*.flatpakref"))


@pytest.fixture(autouse=True)
def isolated_xdg(tmp_path, monkeypatch):
    """Never let a test touch the real home folder's config, cache or data."""
    for var, sub in (
        ("XDG_CACHE_HOME", "cache"),
        ("XDG_DATA_HOME", "data"),
        ("XDG_CONFIG_HOME", "config"),
        ("XDG_STATE_HOME", "state"),
    ):
        monkeypatch.setenv(var, str(tmp_path / sub))
    monkeypatch.delenv("PORCH_PEEK_DIR", raising=False)
    monkeypatch.setenv("PORCH_DESKTOP_DIR", str(tmp_path / "Desktop"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    return tmp_path


@pytest.fixture
def fixtures():
    return FIXTURES


def flathub_api_fixture(app_id: str, kind: str) -> dict:
    return json.loads((FIXTURES / "flathub_api" / f"{app_id}.{kind}.json").read_text())


class FakeFlathub:
    """Serves the recorded Flathub API responses in tests/fixtures/flathub_api."""

    def __call__(self, url: str) -> bytes:
        tail = url.rsplit("/v2/", 1)[1]
        kind, app_id = tail.split("/", 1)
        path = FIXTURES / "flathub_api" / f"{app_id}.{kind}.json"
        if not path.exists():
            from porch.core.errors import MetadataUnavailableError

            raise MetadataUnavailableError("This app wasn't found on Flathub.", url)
        return path.read_bytes()


class FakePeek:
    """Stands in for PeekInstallation using recorded metadata files."""

    def __init__(self, fail: bool = False):
        self.fail = fail

    def fetch_metadata(self, ref):
        from porch.core.errors import MetadataUnavailableError

        if self.fail:
            raise MetadataUnavailableError("no internet", "fake")
        return (FIXTURES / "metadata" / f"{ref.name}.metadata").read_bytes()

    def fetch_ref_info(self, ref):
        from porch.core.flatpak_backend import RemoteRefInfo

        data = flathub_api_fixture(ref.name, "summary")
        return RemoteRefInfo(
            download_size=data["download_size"], installed_size=data["installed_size"]
        )

    def fetch_runtime_info(self, ref, runtime):
        from porch.core.flatpak_backend import RemoteRefInfo

        meta = flathub_api_fixture(ref.name, "summary")["metadata"]
        return RemoteRefInfo(eol="runtime is EOL" if meta.get("runtimeIsEol") else "")

    def appstream_file(self, ref):
        return None
