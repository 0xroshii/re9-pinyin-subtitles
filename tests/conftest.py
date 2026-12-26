"""Shared fixtures. Everything here is synthetic: the repo contains no game data."""
import io
import struct
import sys
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import game_files  # noqa: E402
from pinyin_text import PinyinConverter  # noqa: E402
from re_font import PINYIN_TONE_VOWELS, encode_oft  # noqa: E402
from re_msg import encrypt_pool  # noqa: E402
from re_pak import write_pak  # noqa: E402

LANGUAGES = (0, 1, 13)


def make_msg(rows):
    """Build a version 23 .msg from ``[(name, english, chinese), ...]`` with one attribute."""
    count, languages = len(rows), len(LANGUAGES)
    entry_size = 40 + 8 * languages
    first = 72 + 8 * count
    values = first + entry_size * count
    lang_table = values + 8 * count
    attr_table = lang_table + 4 * languages + 4
    attr_names = attr_table + 8
    pool_at = attr_names + 8
    pool, offsets = bytearray(), {}

    def ref(text):
        if text not in offsets:
            offsets[text] = pool_at + len(pool)
            pool.extend(text.encode("utf-16-le") + b"\0\0")
        return offsets[text]

    out = struct.pack("<I4sQIII", 23, b"GMSG", 32, count, 1, languages).ljust(32, b"\0")
    out += struct.pack("<QQQQQ", pool_at, 0, lang_table, attr_table, attr_names)
    out += b"".join(struct.pack("<Q", first + entry_size * i) for i in range(count))
    for i, (name, english, chinese) in enumerate(rows):
        out += uuid.UUID(int=i + 1).bytes_le + struct.pack("<II", 7, 9)
        out += struct.pack("<QQ", ref(name), values + 8 * i)
        out += b"".join(struct.pack("<Q", ref(t)) for t in ("日本語", english, chinese))
    out += b"".join(struct.pack("<q", 100 + i) for i in range(count))
    out += struct.pack(f"<{languages}i", *LANGUAGES) + b"\0" * 4
    out += struct.pack("<ii", 0, 0) + struct.pack("<Q", ref("Slot"))
    assert len(out) == pool_at
    return out + encrypt_pool(bytes(pool))


def make_font(chars, empty=""):
    """A minimal TrueType font: a square for each of ``chars``, nothing drawn for ``empty``."""
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    everything = sorted(set(chars) | set(empty))
    names = {ord(c): f"g{ord(c)}" for c in everything}
    glyphs = {}
    for name in [".notdef", *names.values()]:
        pen = TTGlyphPen(None)
        if name not in [f"g{ord(c)}" for c in empty]:
            pen.moveTo((0, 0)), pen.lineTo((0, 500)), pen.lineTo((500, 500)), pen.closePath()
        glyphs[name] = pen.glyph()
    builder = FontBuilder(1000)
    builder.setupGlyphOrder(list(glyphs))
    builder.setupCharacterMap(names)
    builder.setupGlyf(glyphs)
    builder.setupHorizontalMetrics({name: (500, 0) for name in glyphs})
    builder.setupHorizontalHeader()
    builder.setupPost()
    data = io.BytesIO()
    builder.font.save(data)
    return data.getvalue()


LATIN = "".join(map(chr, range(33, 127)))
ROWS = [
    ("line_1", "I'm <ITALIC>Leon</ITALIC>.", "我是里昂。"),
    ("line_2", "Locked.\r\nFind {0}.", "锁住了。\r\n去找{0}。"),
    ("junk", "<Sound Team ID>", "<Sound Team ID>声音"),
    ("empty", "", ""),
]


@pytest.fixture(scope="session")
def converter():
    return PinyinConverter()


@pytest.fixture
def make_game(tmp_path):
    def make(font_chars=LATIN + PINYIN_TONE_VOWELS + "你好", rows=ROWS):
        game = tmp_path / "game"
        game.mkdir()
        files = {p: make_msg(rows) for p in (game_files.DIALOGUE[0], game_files.CAPTIONS[0],
                                             game_files.OBSERVATIONS[0], game_files.DOCUMENTS[0])}
        files.update({p: encode_oft(make_font(font_chars, " ")) for p in game_files.SC_FONTS})
        (game / "re_chunk_000.pak").write_bytes(write_pak(files))
        (game / "re9.exe").write_bytes(b"exe")
        return game
    return make
