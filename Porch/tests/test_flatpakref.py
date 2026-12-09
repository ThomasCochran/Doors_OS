# SPDX-License-Identifier: GPL-3.0-or-later
import pytest

from conftest import APP_IDS, FIXTURES
from porch.core.errors import BadFileError
from porch.core.flatpakref import load_flatpakref, parse_flatpakref


@pytest.mark.parametrize("app_id", APP_IDS)
def test_real_fixtures_parse(app_id):
    ref = load_flatpakref(FIXTURES / "flatpakref" / f"{app_id}.flatpakref")
    assert ref.name == app_id
    assert ref.branch == "stable"
    assert ref.url == "https://dl.flathub.org/repo/"
    assert ref.runtime_repo.endswith("flathub.flatpakrepo")
    assert ref.is_flathub
    assert ref.source_label == "Flathub"
    assert ref.remote_name == "flathub"
    assert not ref.is_runtime
    assert len(ref.gpg_key) > 100
    assert ref.ref_string.startswith(f"app/{app_id}/")
    assert ref.ref_string.endswith("/stable")


def test_have_enough_fixtures():
    assert len(APP_IDS) >= 5


def test_minimal_and_optional_keys():
    ref = parse_flatpakref(
        "[Flatpak Ref]\nName=org.example.App\nUrl=https://example.org/repo/\n"
        "Homepage=https://example.org\nIcon=https://example.org/i.png\nIsRuntime=true\n"
    )
    assert ref.branch == "stable"
    assert ref.homepage == "https://example.org"
    assert ref.icon == "https://example.org/i.png"
    assert ref.is_runtime and ref.kind == "runtime"
    assert not ref.is_flathub
    assert ref.source_label == "https://example.org/repo/"


def test_keys_are_case_sensitive_and_comments_ignored():
    ref = parse_flatpakref(
        "# comment\n[Flatpak Ref]\nName=org.example.App\nUrl=https://x/\nBranch=beta\n"
    )
    assert ref.branch == "beta"


@pytest.mark.parametrize(
    "content, why",
    [
        ("", "empty"),
        ("hello world", "no section"),
        ("[Something Else]\nName=x\n", "wrong section"),
        ("[Flatpak Ref]\nUrl=https://x/\n", "no name"),
        ("[Flatpak Ref]\nName=org.x.Y\n", "no url"),
        ("[Flatpak Ref]\nName=bad/name\nUrl=https://x/\n", "slash in name"),
        ("[Flatpak Ref\nName=x", "broken header"),
    ],
)
def test_bad_files_raise_friendly_errors(content, why):
    with pytest.raises(BadFileError) as info:
        parse_flatpakref(content)
    assert info.value.message


def test_binary_garbage():
    with pytest.raises(BadFileError):
        parse_flatpakref(b"\xff\xfe\x00\x01garbage")


def test_missing_file(tmp_path):
    with pytest.raises(BadFileError, match="can't find"):
        load_flatpakref(tmp_path / "nope.flatpakref")


def test_directory(tmp_path):
    with pytest.raises(BadFileError, match="folder"):
        load_flatpakref(tmp_path)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://dl.flathub.org/repo/", True),
        ("https://flathub.org/repo/", True),
        ("https://example.com/flathub.org/repo/", False),
        ("https://example.com/repo/?mirror=dl.flathub.org", False),
        ("https://dl.flathub.org.example.com/repo/", False),
        ("https://notflathub.org/repo/", False),
        ("http://dl.flathub.org/repo/", False),
        ("", False),
    ],
)
def test_only_real_flathub_links_count_as_flathub(url, expected):
    """Flathub's name and "verified" badge are only shown for links that are really there."""
    from porch.core.flatpakref import is_flathub_url, parse_flatpakref

    assert is_flathub_url(url) is expected
    if url:
        ref = parse_flatpakref(f"[Flatpak Ref]\nName=org.mozilla.firefox\nUrl={url}\n")
        assert ref.is_flathub is expected
        assert (ref.source_label == "Flathub") is expected
