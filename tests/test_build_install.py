"""The whole tool, run against a small fake game folder."""
import sys
import zipfile

import game_files
import installer
import pytest
from conftest import LATIN, make_font

import build_pinyin_subs
from re_font import PINYIN_TONE_VOWELS, decode_oft
from re_msg import MsgFile
from re_pak import Pak, path_hash

ROOT = installer.Path(installer.__file__).parent


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["build_pinyin_subs.py", *map(str, args)])
    build_pinyin_subs.main()


def snapshot(folder):
    return {str(p.relative_to(folder)): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


@pytest.fixture
def offline(monkeypatch):
    monkeypatch.setattr(installer.install, "__defaults__", (lambda: b"loader",))
    monkeypatch.setattr(installer, "game_is_running", lambda: False)


def test_build(make_game, tmp_path, monkeypatch):
    game = make_game()
    before = snapshot(game)
    run(monkeypatch, "--game-dir", game, "--mode", "all", "--output", tmp_path / "out", "--stats")
    assert snapshot(game) == before
    pak = Pak(tmp_path / "out" / "re9_pinyin_2_hanzi_pinyin_en.pak")
    assert len(pak.entries) == 3  # documents and fonts are not included by default
    data = pak.read(path_hash(game_files.DIALOGUE[0]))
    texts = [e.texts for e in MsgFile(data).entries]
    assert texts[0][13] == "我是里昂。\r\nwǒ shì Lǐ'áng.\r\nI'm <ITALIC>Leon</ITALIC>."
    assert texts[1][13] == ("锁住了。\r\n去找{0}。\r\nsuǒzhù le.\r\nqù zhǎo {0}.\r\n"
                            "Locked.\r\nFind {0}.")
    assert texts[2][13] == "<Sound Team ID>声音" and texts[3][13] == ""
    assert texts[0][1] == "I'm <ITALIC>Leon</ITALIC>."
    with zipfile.ZipFile(tmp_path / "out" / "re9_pinyin_2_hanzi_pinyin_en.zip") as bundle:
        assert bundle.read(f"re9_pinyin_2_hanzi_pinyin_en/{game_files.DIALOGUE[0]}") == data


def test_dry_run_writes_nothing(make_game, tmp_path, monkeypatch, offline):
    game = make_game()
    before = snapshot(tmp_path)
    run(monkeypatch, "--game-dir", game, "--output", tmp_path / "out", "--install", "--dry-run")
    assert snapshot(tmp_path) == before


def test_documents_flag(make_game, tmp_path, monkeypatch):
    run(monkeypatch, "--game-dir", make_game(), "--output", tmp_path, "--include-documents")
    assert path_hash(game_files.DOCUMENTS[0]) in Pak(tmp_path / "re9_pinyin_1_pinyin_en.pak").entries


def test_font_override_when_glyphs_are_missing(make_game, tmp_path, monkeypatch):
    game = make_game(font_chars=LATIN)
    monkeypatch.setattr(build_pinyin_subs, "COMMON_FONTS", [])
    with pytest.raises(SystemExit, match="--font"):
        run(monkeypatch, "--game-dir", game, "--output", tmp_path)
    good = make_font(LATIN + PINYIN_TONE_VOWELS + "你好", " ")
    (tmp_path / "good.ttf").write_bytes(good)
    monkeypatch.setattr(build_pinyin_subs, "COMMON_FONTS", [tmp_path / "good.ttf"])
    run(monkeypatch, "--game-dir", game, "--output", tmp_path)
    pak = Pak(tmp_path / "re9_pinyin_1_pinyin_en.pak")
    assert decode_oft(pak.read(path_hash(game_files.SC_FONTS[0]))) == good


def test_install_switch_uninstall(make_game, tmp_path, monkeypatch, offline):
    game = make_game()
    before = snapshot(game)
    common = ("--game-dir", game, "--output", tmp_path / "out")
    run(monkeypatch, *common, "--install")
    first = snapshot(game)
    assert {k: first[k] for k in before} == before
    assert set(first) - set(before) == {installer.MOD_PAK, installer.RECORD, installer.LOADER,
                                        installer.LOADER_CONFIG}
    run(monkeypatch, *common, "--install", "--mode", "3")
    assert snapshot(game)[installer.MOD_PAK] != first[installer.MOD_PAK]
    (game / installer.LOADER_LOG).write_text("log")
    run(monkeypatch, *common, "--uninstall")
    assert snapshot(game) == before
    assert not (game / installer.MOD_DIR).exists()
    run(monkeypatch, *common, "--uninstall")  # harmless when nothing is installed


def test_existing_loader_is_kept(make_game, offline):
    game = make_game()
    (game / installer.LOADER).write_bytes(b"user's own")
    before = snapshot(game)
    installer.install(game, b"pak")
    assert installer.LOADER_CONFIG not in snapshot(game)
    installer.uninstall(game)
    assert snapshot(game) == before


@pytest.mark.parametrize("other", ["pak_mods/other.pak", "reframework/autorun/mod.lua"])
def test_loader_is_kept_for_other_mods(make_game, offline, other):
    game = make_game()
    installer.install(game, b"pak")
    (game / other).parent.mkdir(parents=True, exist_ok=True)
    (game / other).write_bytes(b"x")
    installer.uninstall(game)
    assert (game / installer.LOADER).exists() and (game / other).exists()
    assert not (game / installer.MOD_PAK).exists()


def test_refuses_foreign_pak_and_running_game(make_game, monkeypatch, offline):
    game = make_game()
    (game / installer.MOD_DIR).mkdir()
    (game / installer.MOD_PAK).write_bytes(b"not ours")
    with pytest.raises(installer.InstallError, match="not touching"):
        installer.install(game, b"pak")
    monkeypatch.setattr(installer, "game_is_running", lambda: True)
    with pytest.raises(installer.InstallError, match="running"):
        installer.uninstall(game)


def test_failed_download_installs_nothing(make_game, offline):
    game = make_game()
    before = snapshot(game)

    def broken():
        raise installer.InstallError("offline")

    with pytest.raises(installer.InstallError):
        installer.install(game, b"pak", broken)
    assert snapshot(game) == before


def test_finds_game_in_extra_library(make_game, tmp_path, monkeypatch):
    steam, card = tmp_path / "steam", tmp_path / "sd card"
    (steam / "steamapps").mkdir(parents=True)
    (steam / "steamapps" / "libraryfolders.vdf").write_text(f'"0" {{ "path"\t\t"{card}" }}')
    target = card / "steamapps" / "common" / installer.GAME_FOLDER
    target.parent.mkdir(parents=True)
    make_game().rename(target)
    monkeypatch.setattr(installer, "_steam_roots", lambda: [steam])
    assert installer.find_game_dir(None) == target


def test_windows_library_paths(tmp_path):
    (tmp_path / "steamapps").mkdir()
    (tmp_path / "steamapps" / "libraryfolders.vdf").write_text(r'"path"  "D:\\SteamLibrary"')
    assert str(installer.steam_libraries(tmp_path)[1]) == r"D:\SteamLibrary"


def test_windows_launcher_uses_crlf():
    data = (ROOT / "windows.bat").read_bytes()
    assert data.count(b"\n") == data.count(b"\r\n") > 0
