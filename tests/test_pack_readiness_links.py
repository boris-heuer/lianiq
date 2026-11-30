"""A linked ``models`` folder (junction or symlink) still counts as inside the project root."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from lianiq.languages.pack_readiness import relative_to_root


def _link(target: Path, link: Path) -> None:
    if sys.platform == "win32":
        import _winapi

        _winapi.CreateJunction(str(target), str(link))
        return
    os.symlink(target, link, target_is_directory=True)


def test_linked_models_folder_is_inside_root(tmp_path: Path) -> None:
    store = tmp_path / "image-models"
    (store / "voice").mkdir(parents=True)
    root = tmp_path / "checkout"
    root.mkdir()
    _link(store, root / "models")

    assert relative_to_root(root / "models" / "voice", root) == "models/voice"


def test_path_outside_root_is_none(tmp_path: Path) -> None:
    root = tmp_path / "checkout"
    root.mkdir()
    (tmp_path / "elsewhere").mkdir()

    assert relative_to_root(tmp_path / "elsewhere", root) is None


@pytest.mark.parametrize("relative", ["models/a", "models/../models/a"])
def test_relative_spelling_is_normalised(tmp_path: Path, relative: str) -> None:
    assert relative_to_root(tmp_path / relative, tmp_path) == "models/a"
