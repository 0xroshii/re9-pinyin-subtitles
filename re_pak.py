"""Read-only access to RE Engine KPKA archives (v4.x), plus a small patch-pak writer.

Format notes come from the MIT-licensed ree-pak-rs project. Archives are only ever
opened for reading; nothing in this module writes to a game folder.
"""
from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

MAGIC = b"KPKA"
FLAG_EXTRA_DATA = 0x04
FLAG_ENCRYPTED_TOC = 0x08
FLAG_EXTRA_U32 = 0x10
FLAG_CHUNK_TABLE = 0x20
FLAG_ENTRY_REMAP = 0x40
KNOWN_FLAGS = (FLAG_EXTRA_DATA | FLAG_ENCRYPTED_TOC | FLAG_EXTRA_U32
               | FLAG_CHUNK_TABLE | FLAG_ENTRY_REMAP)
ENTRY = struct.Struct("<IIQQQqQ")
ENTRY_V2_SIZE = 48
ATTR_CHUNKED = 1 << 24

_TOC_MODULUS = int.from_bytes(bytes.fromhex(
    "7D0BF8C17C23FD3BD47516D23321D81071F97CD13493BA7726FCAB2CEEDAD91C89E7297BDD8A"
    "AE5039B6016D21895DA5A13EA2C08C93133665EBE8DF06176796062BAC23ED8CB78B90ADEA71"
    "C440449D1C7BBAC4B62DD6D24B62D626FC742007ECE3599AE6AFB9A8358BE0E8D3CD4565B091"
    "C4951BF3231EC671CF3E352D6BE300"), "little")
_RES_MODULUS = int.from_bytes(bytes.fromhex(
    "13D79C8988914810D7AA78AEF859DF7D3C43A0D0BB3677B5F05C02AF65D87703"), "little")
_RES_EXPONENT = int.from_bytes(bytes.fromhex(
    "C0C2771F5B346A01C7D4D7852E422B3B163A171316EA833030DF3FF425932001"), "little")


class PakError(Exception):
    pass


def zstd_decompress(data: bytes, size: int) -> bytes:
    try:
        from compression import zstd  # Python 3.14+
    except ImportError:
        try:
            import zstandard
        except ImportError as error:
            raise PakError("Zstandard support is missing. Use Python 3.14+ or run: "
                           "pip install zstandard") from error
        return zstandard.ZstdDecompressor().decompress(data, max_output_size=size)
    return zstd.decompress(data)


def murmur3_32(data: bytes, seed: int = 0xFFFFFFFF) -> int:
    mask = 0xFFFFFFFF
    h = seed
    whole = len(data) & ~3
    for (k,) in struct.iter_unpack("<I", data[:whole]):
        k = (k * 0xCC9E2D51) & mask
        k = ((k << 15) | (k >> 17)) & mask
        h ^= (k * 0x1B873593) & mask
        h = ((h << 13) | (h >> 19)) & mask
        h = (h * 5 + 0xE6546B64) & mask
    tail = data[whole:]
    if tail:
        k = (int.from_bytes(tail, "little") * 0xCC9E2D51) & mask
        k = ((k << 15) | (k >> 17)) & mask
        h ^= (k * 0x1B873593) & mask
    h ^= len(data)
    h ^= h >> 16
    h = (h * 0x85EBCA6B) & mask
    h ^= h >> 13
    h = (h * 0xC2B2AE35) & mask
    return h ^ (h >> 16)


def path_hash(path: str) -> tuple[int, int]:
    """Return the (lowercase, uppercase) hashes that identify a path in a pak."""
    path = path.replace("\\", "/")
    return (murmur3_32(path.lower().encode("utf-16-le")),
            murmur3_32(path.upper().encode("utf-16-le")))


def _decrypt_toc(data: bytes, encrypted_key: bytes) -> bytes:
    number = pow(int.from_bytes(encrypted_key, "little"), 0x10001, _TOC_MODULUS)
    key = number.to_bytes(129, "little")
    period = 256 * 29  # lcm(256, 32, 29)
    stream = bytes((i + key[i % 32] * key[i % 29]) & 0xFF for i in range(period))
    stream = (stream * (len(data) // period + 1))[:len(data)]
    mixed = int.from_bytes(data, "little") ^ int.from_bytes(stream, "little")
    return mixed.to_bytes(len(data), "little")


def _decrypt_resource(data: bytes) -> bytes:
    out = bytearray()
    for pos in range(8, len(data) - 127, 128):
        key = int.from_bytes(data[pos:pos + 64], "little")
        value = int.from_bytes(data[pos + 64:pos + 128], "little")
        divisor = pow(key, _RES_EXPONENT, _RES_MODULUS)
        if not divisor:
            raise PakError("invalid resource key")
        out += ((value // divisor) & 0xFFFFFFFFFFFFFFFF).to_bytes(8, "little")
    return bytes(out)[:struct.unpack_from("<Q", data)[0]]


@dataclass(frozen=True)
class Entry:
    offset: int
    compressed: int
    size: int
    attributes: int
    checksum: int

    @property
    def compression(self) -> int:
        return self.attributes & 0xF

    @property
    def encryption(self) -> int:
        return (self.attributes >> 16) & 0xFF

    @property
    def chunked(self) -> bool:
        return bool(self.attributes & ATTR_CHUNKED)


class Pak:
    """One pak archive, opened read-only."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.entries: dict[tuple[int, int], Entry] = {}
        self.chunks: list[tuple[int, int]] = []
        self.block_size = 0
        with self.path.open("rb") as handle:
            header = handle.read(16)
            if len(header) < 16 or header[:4] != MAGIC:
                raise PakError(f"{self.path.name}: not a KPKA archive")
            _, major, minor, feature, count, self.header_hash = struct.unpack(
                "<4sBBHII", header)
            self.version = (major, minor)
            self.feature = feature
            if major != 4:
                raise PakError(f"{self.path.name}: unsupported pak version {major}.{minor}")
            if feature & ~KNOWN_FLAGS:
                raise PakError(f"{self.path.name}: unknown pak feature flags 0x{feature:X}")
            toc = handle.read(count * ENTRY_V2_SIZE)
            if feature & FLAG_EXTRA_U32:
                handle.read(4)
            if feature & FLAG_EXTRA_DATA:
                handle.read(9)
            if feature & FLAG_ENTRY_REMAP:
                remap = struct.unpack("<Q", handle.read(8))[0]
                handle.seek(remap * 16, 1)
            if feature & FLAG_ENCRYPTED_TOC:
                toc = _decrypt_toc(toc, handle.read(128))
            if feature & FLAG_CHUNK_TABLE:
                self.block_size, chunk_count = struct.unpack("<II", handle.read(8))
                raw = handle.read(chunk_count * 8)
                self.chunks = [(((meta & 0x3FF) << 32) | low, meta >> 10)
                               for low, meta in struct.iter_unpack("<II", raw)]
        if len(toc) != count * ENTRY_V2_SIZE:
            raise PakError(f"{self.path.name}: truncated table of contents")
        for low, up, offset, packed, size, attrs, checksum in ENTRY.iter_unpack(toc):
            self.entries[(low, up)] = Entry(offset, packed, size, attrs, checksum)

    def read(self, key: tuple[int, int]) -> bytes:
        entry = self.entries[key]
        with self.path.open("rb") as handle:
            if entry.chunked:
                return self._read_chunks(handle, entry)
            handle.seek(entry.offset)
            data = handle.read(entry.compressed if entry.compression else
                               entry.size if not entry.encryption else entry.compressed)
        if entry.encryption:
            data = _decrypt_resource(data)
        if entry.compression == 1:
            data = zlib.decompress(data, -15)
        elif entry.compression == 2:
            data = zstd_decompress(data, entry.size)
        elif entry.compression:
            raise PakError(f"unknown compression type {entry.compression}")
        if len(data) != entry.size:
            raise PakError(f"{self.path.name}: size mismatch ({len(data)} != {entry.size})")
        return data

    def _read_chunks(self, handle, entry: Entry) -> bytes:
        out = bytearray()
        index = entry.offset
        while len(out) < entry.size:
            start, packed = self.chunks[index]
            handle.seek(start)
            data = handle.read(packed)
            if packed != self.block_size:
                data = zstd_decompress(data, self.block_size)
            out += data
            index += 1
        return bytes(out[:entry.size])


_PATCH_RE = re.compile(r"^(re_chunk_\d+\.pak(?:\.sub_\d+\.pak)?)(?:\.patch_(\d+)\.pak)?$",
                       re.IGNORECASE)


def pak_load_order(names) -> list[str]:
    """Sort official archives from lowest to highest priority.

    A higher patch number overrides a lower one. At the same patch number the
    ``sub_000`` family is placed after the main family.
    """
    ranked = []
    for name in names:
        match = _PATCH_RE.match(name)
        if match:
            family, patch = match.group(1).lower(), int(match.group(2) or 0)
            ranked.append((patch, ".sub_" in family, family, name))
    return [item[-1] for item in sorted(ranked)]


class GamePaks:
    """All official paks of an install, resolved with patch precedence."""

    def __init__(self, game_dir: Path):
        names = pak_load_order(p.name for p in Path(game_dir).glob("re_chunk_*.pak"))
        if not names:
            raise PakError(f"No re_chunk_*.pak archives found in {game_dir}")
        self.paks = [Pak(Path(game_dir) / name) for name in names]

    def sources(self, path: str) -> list[Pak]:
        """Every pak holding ``path``, lowest priority first."""
        key = path_hash(path)
        return [pak for pak in self.paks if key in pak.entries]

    def read(self, path: str) -> bytes | None:
        found = self.sources(path)
        return found[-1].read(path_hash(path)) if found else None


def write_pak(files: dict[str, bytes]) -> bytes:
    """Pack ``{path: data}`` into a plain KPKA v4.0 archive (no compression, no encryption)."""
    keys = [path_hash(path) for path in files]
    if len(set(keys)) != len(keys):
        raise PakError("two paths have the same hash")
    header = struct.pack("<4sBBHII", MAGIC, 4, 0, 0, len(files), 0)
    table, body = bytearray(), bytearray()
    start = len(header) + ENTRY.size * len(files)
    for (lower, upper), data in zip(keys, files.values()):
        table += ENTRY.pack(lower, upper, start + len(body), len(data), len(data), 0, 0)
        body += data
    return header + bytes(table) + bytes(body)
