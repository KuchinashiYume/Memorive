"""The check box of Setup for the expression pack that comes with the program: what the first start makes of it."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from memorive.desktop.settings.expression_packs import BUILTIN_DEFAULT, ExpressionPacks
from memorive.platform.folders import ProfileFolderManager
from update_startup import initialize_expressions

SOURCE = Path(__file__).resolve().parents[1] / "source"


@pytest.fixture
def place(tmp_path):
    data, state = tmp_path / "Data", tmp_path / "Data" / "state"
    state.mkdir(parents=True)
    folders = ProfileFolderManager(state / "profile")

    class Place:
        def start(self):
            initialize_expressions(state, data, SOURCE)
            return ExpressionPacks.of_profile(SOURCE, folders.path_for)

        @staticmethod
        def clear():
            (data / "installer-default-expressions.json").write_text(json.dumps({"expressions": False}), encoding="utf-8")

    return Place()


def test_with_the_box_ticked_the_pack_is_used(place):
    packs = place.start()
    assert packs.active()["id"] == BUILTIN_DEFAULT and not packs.choice_path.exists()


def test_with_the_box_cleared_no_pack_is_used_until_one_is_chosen(place):
    place.clear()
    packs = place.start()
    assert packs.active() is None
    assert [(row["id"], row["installed"]) for row in packs.state()["packs"] if row["id"] == BUILTIN_DEFAULT] == [(BUILTIN_DEFAULT, False)]
    packs.use(BUILTIN_DEFAULT)
    assert place.start().active()["id"] == BUILTIN_DEFAULT


def test_a_choice_that_was_made_stays(place):
    place.start().use(BUILTIN_DEFAULT)
    place.clear()
    assert place.start().active()["id"] == BUILTIN_DEFAULT


def test_a_program_without_an_installation_has_no_such_file(tmp_path):
    initialize_expressions(tmp_path, None, SOURCE)
    assert list(tmp_path.iterdir()) == []
