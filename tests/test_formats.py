"""Pak, .msg and font formats, on synthetic data."""
import pytest
from conftest import LATIN, ROWS, make_font, make_msg

from re_font import PINYIN_TONE_VOWELS, Font, FontError, decode_oft, encode_oft
from re_msg import MsgError, MsgFile
from re_pak import GamePaks, Pak, PakError, murmur3_32, pak_load_order, path_hash, write_pak


def test_murmur3_reference_values():
    assert murmur3_32(b"", 0) == 0
    assert murmur3_32(b"", 1) == 0x514E28B7
    assert murmur3_32(b"hello", 0) == 0x248BFA47


def test_path_hash_ignores_case_and_slashes():
    assert path_hash("Natives/STM/a.msg.23") == path_hash("natives\\stm\\A.MSG.23")


def test_pak_round_trip(tmp_path):
    files = {"natives/a": b"one", "natives/b": b"", "natives/c": b"three" * 100}
    path = tmp_path / "x.pak"
    path.write_bytes(write_pak(files))
    pak = Pak(path)
    assert {name: pak.read(path_hash(name)) for name in files} == files


def test_load_order():
    names = ["re_chunk_000.pak.patch_010.pak", "re_chunk_000.pak.sub_000.pak.patch_002.pak",
             "re_chunk_000.pak", "re_chunk_000.pak.patch_002.pak", "re_chunk_000.pak.sub_000.pak",
             "notes.txt"]
    assert pak_load_order(names) == [
        "re_chunk_000.pak", "re_chunk_000.pak.sub_000.pak", "re_chunk_000.pak.patch_002.pak",
        "re_chunk_000.pak.sub_000.pak.patch_002.pak", "re_chunk_000.pak.patch_010.pak"]


def test_highest_patch_wins(tmp_path):
    for suffix, text in (("", b"main"), (".patch_002.pak", b"two"), (".patch_010.pak", b"ten")):
        (tmp_path / f"re_chunk_000.pak{suffix}").write_bytes(write_pak({"natives/a": text}))
    (tmp_path / "re_chunk_000.pak.patch_011.pak").write_bytes(write_pak({"natives/b": b"other"}))
    paks = GamePaks(tmp_path)
    assert paks.read("natives/a") == b"ten"
    assert len(paks.sources("natives/a")) == 3
    assert paks.read("natives/missing") is None


def test_no_paks(tmp_path):
    with pytest.raises(PakError):
        GamePaks(tmp_path)


def test_msg_untouched_is_byte_identical():
    data = make_msg(ROWS)
    assert MsgFile(data).to_bytes() == data


def test_msg_edit_changes_only_that_string():
    # Both entries share one pooled string; editing one must not touch the other.
    data = make_msg([("a", "Hi", "你好"), ("b", "Hi", "你好")])
    message = MsgFile(data)
    message.set_text(0, 13, "nǐ hǎo\r\nHi")
    before, after = MsgFile(data), MsgFile(message.to_bytes())
    assert after.entries[0].texts == {**before.entries[0].texts, 13: "nǐ hǎo\r\nHi"}
    assert after.entries[1] == before.entries[1]
    assert [(e.guid, e.name, e.attributes) for e in after.entries] == \
           [(e.guid, e.name, e.attributes) for e in before.entries]


def test_msg_rejects_other_versions():
    data = bytearray(make_msg(ROWS))
    data[0] = 24
    with pytest.raises(MsgError, match="version 24"):
        MsgFile(bytes(data))
    with pytest.raises(MsgError):
        MsgFile(b"nonsense" * 20)


@pytest.mark.parametrize("size", [0, 1, 7, 8, 63, 64, 65, 1000])
def test_oft_round_trip(size):
    data = bytes(i * 7 & 255 for i in range(size))
    assert decode_oft(encode_oft(data)) == data


def test_font_reports_missing_and_blank_glyphs():
    vowels = PINYIN_TONE_VOWELS.replace("ǖ", "").replace("ǚ", "")
    font = Font(make_font(LATIN + vowels, empty=" ǚ"))
    assert font.missing(PINYIN_TONE_VOWELS + " ") == ["ǖ", "ǚ"]  # unmapped, and mapped but blank
    assert font.width("abcd") == 2.0


def test_font_rejects_collections():
    with pytest.raises(FontError, match="ttc"):
        Font(b"ttcf" + bytes(100))
