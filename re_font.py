"""RE Engine font files (.oft.1): decoding, encoding, glyph checks and text widths."""
from __future__ import annotations

import io

MAGIC = b"FBFO"
PINYIN_TONE_VOWELS = "āáǎàēéěèīíǐìōóǒòūúǔùǖǘǚǜü"
_KEY = 0xAE6E39B58A355F45
_MASK = (1 << 64) - 1


class FontError(Exception):
    pass


def _crypt(data: bytes) -> bytes:
    """XOR with a key rotated by the data length. The same call encrypts and decrypts."""
    shift = len(data) & 63
    key = ((_KEY >> shift) | (_KEY << (64 - shift))) & _MASK
    stream = (key.to_bytes(8, "little") * (len(data) // 8 + 1))[:len(data)]
    mixed = int.from_bytes(data, "little") ^ int.from_bytes(stream, "little")
    return mixed.to_bytes(len(data), "little")


def decode_oft(data: bytes) -> bytes:
    if data[:4] != MAGIC:
        raise FontError("not an RE Engine font file")
    return _crypt(data[4:])


def encode_oft(font: bytes) -> bytes:
    return MAGIC + _crypt(font)


class Font:
    """Glyph coverage and advance widths of a .ttf/.otf font."""

    def __init__(self, data: bytes):
        from fontTools.ttLib import TTFont, TTLibError

        if data[:4] not in (b"\x00\x01\x00\x00", b"true", b"OTTO"):
            raise FontError("not a standalone .ttf/.otf font (.ttc collections are not supported)")
        try:
            self._font = TTFont(io.BytesIO(data), lazy=True)
            self.cmap = self._font.getBestCmap() or {}
            self._units = self._font["head"].unitsPerEm
            self._metrics = self._font["hmtx"].metrics
        except (TTLibError, KeyError) as error:
            raise FontError(f"unreadable font: {error}") from error
        self._glyphs = self._font.getGlyphSet()

    def has_glyph(self, char: str) -> bool:
        """True if the character is mapped and, unless it is a space, actually draws something."""
        from fontTools.pens.boundsPen import ControlBoundsPen

        name = self.cmap.get(ord(char))
        if name is None:
            return False
        if char.isspace():
            return True
        pen = ControlBoundsPen(self._glyphs)
        self._glyphs[name].draw(pen)
        return pen.bounds is not None

    def missing(self, chars) -> list[str]:
        return [c for c in sorted(set(chars)) if not self.has_glyph(c)]

    def width(self, text: str) -> float:
        """Text width in em (1.0 = one Hanzi)."""
        total = 0
        for char in text:
            name = self.cmap.get(ord(char))
            total += self._metrics[name][0] if name else self._units
        return total / self._units
