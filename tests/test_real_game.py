"""Checks against a real copy of the game. Skipped unless RE9_GAME_DIR points to one."""
import os
from pathlib import Path

import game_files
import pytest

from build_pinyin_subs import build, load_messages
from pinyin_text import CJK_RE
from re_font import PINYIN_TONE_VOWELS, Font, decode_oft
from re_msg import MsgFile
from re_pak import GamePaks

GAME = os.environ.get("RE9_GAME_DIR")
pytestmark = pytest.mark.skipif(not GAME, reason="RE9_GAME_DIR is not set")


@pytest.fixture(scope="module")
def paks():
    return GamePaks(Path(GAME))


@pytest.fixture(scope="module")
def messages(paks):
    return load_messages(paks, documents=True)


def test_every_listed_file_round_trips(messages):
    for files in messages.values():
        for path, data in files.items():
            assert MsgFile(data).to_bytes() == data, path


@pytest.mark.parametrize("path", game_files.SC_FONTS)
def test_game_font_draws_all_tone_vowels(paks, path):
    assert len(PINYIN_TONE_VOWELS) == 25
    assert Font(decode_oft(paks.read(path))).missing(PINYIN_TONE_VOWELS) == []


@pytest.mark.parametrize("mode", "123")
def test_full_build(paks, messages, converter, mode):
    font = Font(decode_oft(paks.read(game_files.SC_FONTS[0])))
    result = build(messages, mode, converter, font)  # also verifies tags and every rebuilt file
    assert sum(result.lines.values()) > 3000
    assert font.missing(c for c in result.new_chars if not c.isspace()) == []
    if mode == "1":
        assert not [t for _, en, t in result.samples if CJK_RE.search(t.replace(en, ""))]
