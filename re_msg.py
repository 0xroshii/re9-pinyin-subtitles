"""Parser and serializer for RE Engine message files (.msg, GMSG version 23).

Layout notes come from the MIT-licensed REMSG_Converter project. Everything that is
not a string offset is kept verbatim, and untouched strings keep their original pool
position, so parse -> serialize without edits is byte-identical.
"""
from __future__ import annotations

import struct
import uuid
from dataclasses import dataclass, field

VERSION = 23
MAGIC = b"GMSG"
LANG_JAPANESE = 0
LANG_ENGLISH = 1
LANG_TRADITIONAL_CHINESE = 12
LANG_SIMPLIFIED_CHINESE = 13
ATTR_WSTRINGS = (-1, 2)
STRING_KEY = bytes.fromhex("CFCEFBF8EC0A336693A91D9350395F09")


class MsgError(Exception):
    pass


def decrypt_pool(data: bytes) -> bytes:
    size = len(data)
    if not size:
        return b""
    key = (STRING_KEY * (size // 16 + 1))[:size]
    value = (int.from_bytes(data, "little")
             ^ int.from_bytes(b"\0" + data[:-1], "little")
             ^ int.from_bytes(key, "little"))
    return value.to_bytes(size, "little")


def encrypt_pool(data: bytes) -> bytes:
    out = bytearray(len(data))
    previous = 0
    for i, byte in enumerate(data):
        previous = out[i] = byte ^ previous ^ STRING_KEY[i & 15]
    return bytes(out)


@dataclass
class MsgEntry:
    guid: uuid.UUID
    name: str
    texts: dict[int, str]
    attributes: dict[str, object] = field(default_factory=dict)


class MsgFile:
    def __init__(self, data: bytes):
        if len(data) < 72 or data[4:8] != MAGIC:
            raise MsgError("not a GMSG file")
        self.version, _, header, count, attr_count, lang_count = struct.unpack_from(
            "<I4sQIII", data)
        if self.version != VERSION:
            raise MsgError(f"unsupported .msg version {self.version} (expected {VERSION})")
        self._raw = data
        (self._pool_offset, _, lang_offset, attr_offset,
         attr_name_offset) = struct.unpack_from("<QQQQQ", data, 32)
        entry_offsets = struct.unpack_from(f"<{count}Q", data, 72)
        self.languages = list(struct.unpack_from(f"<{lang_count}i", data, lang_offset))
        attr_types = struct.unpack_from(f"<{attr_count}i", data, attr_offset)
        name_slots = [attr_name_offset + 8 * i for i in range(attr_count)]
        self._pool = decrypt_pool(data[self._pool_offset:])

        # Every 8-byte field that points into the string pool.
        self._slots: list[int] = list(name_slots)
        attr_names = [self._string_at(slot) for slot in name_slots]
        self.entries: list[MsgEntry] = []
        self._text_slots: list[dict[int, int]] = []
        for offset in entry_offsets:
            guid = uuid.UUID(bytes_le=data[offset:offset + 16])
            name_slot = offset + 24
            self._slots.append(name_slot)
            values_offset = struct.unpack_from("<Q", data, offset + 32)[0]
            texts, slots = {}, {}
            for i, language in enumerate(self.languages):
                slot = offset + 40 + 8 * i
                self._slots.append(slot)
                if language >= 0:
                    texts[language] = self._string_at(slot)
                    slots[language] = slot
            attributes = {}
            for i, kind in enumerate(attr_types):
                slot = values_offset + 8 * i
                if kind in ATTR_WSTRINGS:
                    self._slots.append(slot)
                    attributes[attr_names[i]] = self._string_at(slot)
                else:
                    attributes[attr_names[i]] = struct.unpack_from(
                        "<d" if kind == 1 else "<q", data, slot)[0]
            self.entries.append(MsgEntry(guid, self._string_at(name_slot), texts, attributes))
            self._text_slots.append(slots)
        self._edits: dict[int, str] = {}

    def _string_at(self, slot: int) -> str:
        start = struct.unpack_from("<Q", self._raw, slot)[0] - self._pool_offset
        if not 0 <= start < len(self._pool):
            raise MsgError(f"string offset out of range at 0x{slot:X}")
        end = start
        while True:
            end = self._pool.find(b"\0\0", end)
            if end < 0:
                raise MsgError("unterminated string")
            if (end - start) % 2 == 0:
                return self._pool[start:end].decode("utf-16-le", "surrogatepass")
            end += 1

    def set_text(self, index: int, language: int, text: str) -> None:
        """Replace one language of one entry. Other entries sharing the string are untouched."""
        if "\0" in text:
            raise MsgError("text cannot contain NUL")
        slot = self._text_slots[index][language]
        if text == self.entries[index].texts[language]:
            return
        self.entries[index].texts[language] = text
        self._edits[slot] = text

    def to_bytes(self) -> bytes:
        """Serialize. Without edits this returns exactly the parsed bytes.

        Strings no longer referenced are dropped; the others keep their original order.
        New strings are de-duplicated and appended.
        """
        if not self._edits:
            pool = self._pool
            return self._raw[:self._pool_offset] + encrypt_pool(pool)
        head = bytearray(self._raw[:self._pool_offset])
        kept: dict[int, list[int]] = {}
        for slot in self._slots:
            if slot not in self._edits:
                kept.setdefault(struct.unpack_from("<Q", self._raw, slot)[0], []).append(slot)
        pool = bytearray()
        for old in sorted(kept):
            text = self._string_at(kept[old][0])
            for slot in kept[old]:
                struct.pack_into("<Q", head, slot, self._pool_offset + len(pool))
            pool += text.encode("utf-16-le", "surrogatepass") + b"\0\0"
        added: dict[str, int] = {}
        for slot, text in self._edits.items():
            if text not in added:
                added[text] = self._pool_offset + len(pool)
                pool += text.encode("utf-16-le", "surrogatepass") + b"\0\0"
            struct.pack_into("<Q", head, slot, added[text])
        return bytes(head) + encrypt_pool(bytes(pool))
