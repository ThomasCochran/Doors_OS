# SPDX-License-Identifier: GPL-3.0-or-later
"""Finding apps on Flathub: porch.core.store and ``porch search``."""

import json
import urllib.error

import pytest

from porch import cli
from porch.core import store
from porch.core.errors import MetadataUnavailableError
from porch.core.preflight import OfflineError
from porch.core.store import StoreApp, search_apps


def hit(app_id, name="", type_="desktop-application", arches=("x86_64", "aarch64"), **extra):
    return {
        "app_id": app_id,
        "name": name or app_id.rsplit(".", 1)[-1],
        "summary": f"About {app_id}",
        "type": type_,
        "arches": list(arches),
        "icon": f"https://dl.flathub.org/media/{app_id}.png",
        "developer_name": "Someone",
        "verification_verified": True,
        **extra,
    }


def test_results_keep_flathubs_order_and_details():
    hits = [hit("org.gimp.GIMP", "GIMP"), hit("org.kde.krita", "Krita")]
    apps = search_apps("paint", search=lambda q: hits, arch="x86_64")
    assert [a.app_id for a in apps] == ["org.gimp.GIMP", "org.kde.krita"]
    gimp = apps[0]
    assert gimp == StoreApp(
        "org.gimp.GIMP",
        "GIMP",
        "About org.gimp.GIMP",
        "Someone",
        "https://dl.flathub.org/media/org.gimp.GIMP.png",
        True,
    )
    assert gimp.ref_url == "https://dl.flathub.org/repo/appstream/org.gimp.GIMP.flatpakref"


def test_skips_non_apps_other_processors_duplicates_and_junk():
    hits = [
        hit("org.example.Font", type_="addon"),
        hit("org.example.ArmOnly", arches=["aarch64"]),
        hit("org.example.Good"),
        hit("org.example.Good"),
        {"name": "no id"},
        "not a dict",
        hit("org.example.NoArchList", arches=[]),
    ]
    apps = search_apps("x", search=lambda q: hits, arch="x86_64")
    assert [a.app_id for a in apps] == ["org.example.Good", "org.example.NoArchList"]


def test_limit():
    hits = [hit(f"org.example.App{i}") for i in range(10)]
    assert len(search_apps("x", search=lambda q: hits, arch="x86_64", limit=3)) == 3


@pytest.mark.parametrize("query", ["", "   ", "\n"])
def test_empty_search_asks_nothing(query):
    def boom(q):
        raise AssertionError("should not search")

    assert search_apps(query, search=boom) == []


def test_query_whitespace_is_tidied():
    seen = []
    search_apps("  photo   editor ", search=lambda q: seen.append(q) or [])
    assert seen == ["photo editor"]


def _failing(cause):
    def search(q):
        try:
            raise cause
        except Exception as exc:
            raise MetadataUnavailableError("Porch couldn't search Flathub.", str(exc)) from exc

    return search


@pytest.mark.parametrize(
    "cause", [urllib.error.URLError("Name or service not known"), TimeoutError("timed out")]
)
def test_no_connection_is_offline(cause):
    with pytest.raises(OfflineError) as info:
        search_apps("gimp", search=_failing(cause))
    assert info.value.message == "You're not connected to the internet."


def test_flathub_trouble_is_not_called_offline():
    cause = urllib.error.HTTPError("https://flathub.org", 503, "down", None, None)
    with pytest.raises(MetadataUnavailableError) as info:
        search_apps("gimp", search=_failing(cause))
    assert not isinstance(info.value, OfflineError)
    with pytest.raises(MetadataUnavailableError):
        search_apps("gimp", search=_failing(ValueError("bad json")))


def test_this_arch_uses_flatpak_names(monkeypatch):
    monkeypatch.setattr(store.platform, "machine", lambda: "arm64")
    assert store.this_arch() == "aarch64"
    monkeypatch.setattr(store.platform, "machine", lambda: "AMD64")
    assert store.this_arch() == "x86_64"


# --- porch search ------------------------------------------------------------------


@pytest.fixture
def fake_search(monkeypatch):
    def search(query, **_kw):
        if query == "nothing":
            return []
        return [
            StoreApp("org.gimp.GIMP", "GIMP", "Image editor", verified=True),
            StoreApp("org.example.Paint", "Paint", "Draw things"),
        ]

    monkeypatch.setattr(store, "search_apps", search)


def test_cli_search(fake_search, capsys):
    assert cli.main(["search", "image", "editor"]) == 0
    out = capsys.readouterr().out
    assert "GIMP  ✔  org.gimp.GIMP  Image editor" in out
    assert "Paint" in out and "org.example.Paint" in out
    assert "porch install https://dl.flathub.org/repo/appstream/org.gimp.GIMP.flatpakref" in out


def test_cli_search_json(fake_search, capsys):
    assert cli.main(["search", "--json", "gimp"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["app_id"] == "org.gimp.GIMP" and data[0]["verified"] is True


def test_cli_search_nothing(fake_search, capsys):
    assert cli.main(["search", "nothing"]) == 0
    assert "No apps found on Flathub." in capsys.readouterr().out
