# SPDX-License-Identifier: GPL-3.0-or-later
import json

import pytest

from conftest import FIXTURES, FakeFlathub, FakePeek
from porch import cli
from porch.core import inspect as inspect_mod
from porch.core.appstream import FlathubClient
from porch.core.flatpakref import load_flatpakref

CALC = FIXTURES / "flatpakref" / "org.gnome.Calculator.flatpakref"


def test_inspect_ref_with_fakes():
    report = inspect_mod.inspect_ref(
        load_flatpakref(CALC), flathub=FlathubClient(fetch=FakeFlathub()), peek=FakePeek()
    )
    assert report.display_name == "Calculator"
    assert report.details.developer
    assert report.metadata.runtime.startswith("org.gnome.Platform/")
    assert report.ref_info.download_size > 0
    assert report.warnings == []


def test_inspect_ref_survives_network_failure():
    def offline(url):
        from porch.core.errors import MetadataUnavailableError

        raise MetadataUnavailableError("Porch couldn't reach the internet.", url)

    report = inspect_mod.inspect_ref(
        load_flatpakref(CALC), flathub=FlathubClient(fetch=offline), peek=FakePeek(fail=True)
    )
    assert report.display_name == "org.gnome.Calculator"
    assert len(report.warnings) == 2


def test_cli_offline(capsys):
    assert cli.main(["inspect", "--offline", str(CALC)]) == 0
    out = capsys.readouterr().out
    assert "org.gnome.Calculator" in out
    assert "Flathub" in out
    assert "stable" in out


@pytest.fixture
def faked_network(monkeypatch):
    real = inspect_mod.inspect_ref

    def fake(ref, **kwargs):
        kwargs.setdefault("flathub", FlathubClient(fetch=FakeFlathub()))
        kwargs.setdefault("peek", FakePeek())
        return real(ref, **kwargs)

    monkeypatch.setattr(inspect_mod, "inspect_ref", fake)


def test_cli_inspect_text(faked_network, capsys):
    assert cli.main(["inspect", str(CALC)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("Calculator")
    for label in ("App ID:", "Version:", "Developer:", "Source:", "Flathub", "Download:"):
        assert label in out


def test_cli_inspect_json(faked_network, capsys):
    assert cli.main(["inspect", "--json", str(CALC)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["app_id"] == "org.gnome.Calculator"
    assert data["source"] == "Flathub"
    assert data["download_size"] > 0


def test_cli_bad_file(tmp_path, capsys):
    bad = tmp_path / "bad.flatpakref"
    bad.write_text("not a flatpakref")
    assert cli.main(["inspect", str(bad)]) == 1
    assert "isn't a Flatpak app link" in capsys.readouterr().err


def test_no_command_or_a_file_opens_the_gui(monkeypatch):
    opened = []
    monkeypatch.setattr(cli, "cmd_gui", lambda args: opened.append(args.files) or 0)
    assert cli.main([]) == 0
    assert cli.main([str(CALC)]) == 0
    assert opened == [[], [str(CALC)]]
