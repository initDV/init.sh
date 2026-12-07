"""Tests du Jalon 5 : périmètre durci du workspace."""

from __future__ import annotations

import pytest

from studio.workspace import OutOfScopeError, Workspace


def test_ecriture_dans_la_zone(tmp_path):
    ws = Workspace(tmp_path, ["web/**"])
    chemin = ws.write_text("web/index.html", "<h1>ok</h1>")
    assert chemin.exists()
    assert ws.read_text("web/index.html") == "<h1>ok</h1>"
    assert ws.list_files() == ["web/index.html"]


def test_hors_zone_rejete(tmp_path):
    ws = Workspace(tmp_path, ["web/**"])
    with pytest.raises(OutOfScopeError):
        ws.write_text("src/app.js", "console.log(1)")


def test_debordement_parent_rejete(tmp_path):
    ws = Workspace(tmp_path, ["web/**"])
    with pytest.raises((OutOfScopeError, ValueError)):
        ws.write_text("../fichier.txt", "dehors")


def test_chemin_absolu_rejete(tmp_path):
    ws = Workspace(tmp_path, ["**"])
    with pytest.raises((OutOfScopeError, ValueError)):
        ws.write_text("/etc/passwd", "root")


def test_symlink_de_fuite_rejete(tmp_path):
    dehors = tmp_path / "dehors"
    dehors.mkdir()
    zone = tmp_path / "projet" / "web"
    zone.mkdir(parents=True)
    (zone / "lien").symlink_to(dehors, target_is_directory=True)
    ws = Workspace(tmp_path / "projet", ["web/**"])
    with pytest.raises(OutOfScopeError):
        ws.write_text("web/lien/fuite.txt", "dehors")


def test_allow_all_autorise_tout_sous_la_racine(tmp_path):
    ws = Workspace(tmp_path, [], allow_all=True)
    ws.write_text("a/b/c.txt", "x")
    assert ws.exists("a/b/c.txt")


def test_aucun_pattern_refout_tout(tmp_path):
    ws = Workspace(tmp_path, [])
    with pytest.raises(OutOfScopeError):
        ws.write_text("web/index.html", "x")


def test_tree_et_liste(tmp_path):
    ws = Workspace(tmp_path, ["**"], allow_all=True)
    ws.write_text("a.txt", "a")
    ws.write_text("b/c.txt", "c")
    assert ws.list_files() == ["a.txt", "b/c.txt"]
    assert "a.txt" in ws.tree()
