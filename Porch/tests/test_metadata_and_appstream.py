# SPDX-License-Identifier: GPL-3.0-or-later
import gzip

import pytest

from conftest import APP_IDS, FIXTURES, FakeFlathub, flathub_api_fixture
from porch.core.appstream import (
    FlathubClient,
    details_from_appstream_xml,
    details_from_flathub,
    html_to_text,
)
from porch.core.errors import MetadataUnavailableError
from porch.core.metadata import parse_metadata, split_list
from porch.core.units import format_size, plural


@pytest.mark.parametrize("app_id", APP_IDS)
def test_metadata_fixtures(app_id):
    meta = parse_metadata((FIXTURES / "metadata" / f"{app_id}.metadata").read_bytes())
    assert meta.name == app_id
    assert meta.runtime.count("/") == 2
    assert meta.runtime_id and meta.runtime_branch
    assert "Context" in meta.sections


def test_split_list():
    assert split_list("ipc;network;") == ["ipc", "network"]
    assert split_list("") == []
    assert split_list(" a ; ;b") == ["a", "b"]


@pytest.mark.parametrize("app_id", APP_IDS)
def test_flathub_details(app_id):
    details = details_from_flathub(app_id, flathub_api_fixture(app_id, "appstream"))
    assert details.app_id == app_id
    assert details.name
    assert details.summary
    assert details.developer
    assert details.version
    assert details.icon_url.startswith("https://")
    assert "<p>" not in details.description


def test_firefox_is_verified():
    details = FlathubClient(fetch=FakeFlathub()).details("org.mozilla.firefox")
    assert details.verified
    assert details.name == "Firefox"


def test_unknown_app_on_flathub():
    with pytest.raises(MetadataUnavailableError):
        FlathubClient(fetch=FakeFlathub()).details("org.example.DoesNotExist")


def test_garbage_json():
    client = FlathubClient(fetch=lambda url: b"<html>")
    with pytest.raises(MetadataUnavailableError):
        client.details("x")


def test_html_to_text():
    text = html_to_text("<p>Hello &amp; welcome</p><ul><li>One</li><li>Two</li></ul>")
    assert text == "Hello & welcome\n• One\n• Two"


APPSTREAM_XML = b"""<?xml version="1.0"?>
<components version="0.8" origin="test">
  <component type="desktop-application">
    <id>org.example.Other</id><name>Other</name>
  </component>
  <component type="desktop-application">
    <id>org.example.App</id>
    <name>Example</name>
    <name xml:lang="de">Beispiel</name>
    <summary>Does things</summary>
    <developer><name>Example Devs</name></developer>
    <description><p>First paragraph.</p><ul><li>Point</li></ul></description>
    <icon type="remote">https://example.org/icon.png</icon>
    <url type="homepage">https://example.org</url>
    <project_license>MIT</project_license>
    <releases><release version="2.1" timestamp="1"/></releases>
  </component>
</components>"""


@pytest.mark.parametrize("compress", [False, True])
def test_appstream_xml(compress):
    data = gzip.compress(APPSTREAM_XML) if compress else APPSTREAM_XML
    details = details_from_appstream_xml(data, "org.example.App")
    assert details.name == "Example"
    assert details.developer == "Example Devs"
    assert details.version == "2.1"
    assert details.description == "First paragraph.\n• Point"
    assert details.icon_url == "https://example.org/icon.png"
    assert details.homepage == "https://example.org"
    assert details_from_appstream_xml(data, "org.missing.App") is None


def test_plural():
    assert plural(1, "app") == "1 app"
    assert plural(0, "app") == "0 apps"
    assert plural(3, "shared part") == "3 shared parts"
    assert plural(2, "person", "people") == "2 people"


def test_format_size():
    assert format_size(0) == "0 bytes"
    assert format_size(999) == "999 bytes"
    assert format_size(1955737) == "2.0 MB"
    assert format_size(1_126_776_832) == "1.1 GB"
    assert format_size(None) == "unknown"


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.org/x", "/etc/passwd", ""])
def test_http_get_only_fetches_web_addresses(url):
    """Icon and app-link addresses come from app metadata: never read local files for them."""
    from porch.core.appstream import http_get
    from porch.core.errors import MetadataUnavailableError

    with pytest.raises(MetadataUnavailableError):
        http_get(url)
