#!/usr/bin/env python3
"""
Resident Evil Requiem Mandarin Pinyin Subtitle Builder

Reads the Simplified Chinese and English subtitles from your own copy of the game, builds a
small standalone .pak with Pinyin subtitles, and optionally installs it into pak_mods/.
The game's own archives are only ever read.
"""
from __future__ import annotations

import argparse
import io
import os
import sys
import time
import zipfile
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import game_files
import installer
from installer import IS_WINDOWS, RUN_CMD, InstallError
from pinyin_text import CJK_RE, PinyinConverter, expected_tags, stack, tags, wrap
from re_font import PINYIN_TONE_VOWELS, Font, FontError, decode_oft, encode_oft
from re_msg import LANG_ENGLISH, LANG_SIMPLIFIED_CHINESE, MsgError, MsgFile
from re_pak import GamePaks, PakError, write_pak

SCRIPT_DIR = Path(__file__).resolve().parent
MODES = {"1": "re9_pinyin_1_pinyin_en", "2": "re9_pinyin_2_hanzi_pinyin_en", "3": "re9_pinyin_3_hanzi_pinyin"}
MODE_LABELS = {"1": "Mode 1: Pinyin + English", "2": "Mode 2: Hanzi + Pinyin + English",
               "3": "Mode 3: Hanzi + Pinyin"}
# Widest vanilla subtitle lines: about 28 em in English, 31 em in the longer languages
MAX_LINE_EM = 30.0
# Leftover developer entries that are never shown
JUNK = ("Sound Team ID", "#Rejected#")

COMMON_FONTS = [
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "Dengb.ttf",
    Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / "Deng.ttf",
    SCRIPT_DIR / "fonts" / "NotoSansSC-Bold.ttf",
    Path("/usr/share/fonts/noto-cjk/NotoSansSC-Bold.otf"),
]


class BuildError(Exception):
    pass


@dataclass
class Result:
    files: dict[str, bytes] = field(default_factory=dict)
    lines: Counter = field(default_factory=Counter)
    patched: Counter = field(default_factory=Counter)
    tags: int = 0
    wrapped: int = 0
    rows: Counter = field(default_factory=Counter)
    new_chars: set = field(default_factory=set)
    samples: list = field(default_factory=list)  # (hanzi, english, result)


def is_subtitle(hanzi: str) -> bool:
    return bool(CJK_RE.search(hanzi)) and not any(junk in hanzi for junk in JUNK)


def load_messages(paks: GamePaks, documents: bool) -> dict[str, dict[str, bytes]]:
    groups = dict(game_files.SUBTITLES)
    if documents:
        groups["documents"] = game_files.DOCUMENTS
    found: dict[str, dict[str, bytes]] = {}
    for group, paths in groups.items():
        found[group] = {path: data for path in paths if (data := paks.read(path)) is not None}
        missing = [Path(path).name for path in paths if path not in found[group]]
        if len(missing) == len(paths):
            raise BuildError(f"No {group} files found in the game archives. "
                             "A game update may have changed the file format.")
        if missing:
            print(f"[WARN] Not in this game version ({group}): {', '.join(missing)}")
    return found


def build(messages: dict[str, dict[str, bytes]], mode: str, converter: PinyinConverter, font: Font) -> Result:
    result = Result()
    for group, files in messages.items():
        for path, data in files.items():
            message = MsgFile(data)
            for needed in (LANG_SIMPLIFIED_CHINESE, LANG_ENGLISH):
                if needed not in message.languages:
                    raise BuildError(f"{path} has no language {needed}")
            changed: dict[int, str] = {}
            for index, entry in enumerate(message.entries):
                hanzi = entry.texts[LANG_SIMPLIFIED_CHINESE]
                english = entry.texts[LANG_ENGLISH]
                if not is_subtitle(hanzi):
                    continue
                pinyin = converter.convert(hanzi)
                fitted = wrap(pinyin, font.width, MAX_LINE_EM)
                text = stack(mode, hanzi, fitted, english)
                if tags(text) != expected_tags(mode, hanzi, english):
                    raise BuildError(f"Tags damaged in {path}, entry {entry.name}")
                message.set_text(index, LANG_SIMPLIFIED_CHINESE, text)
                changed[index] = text
                result.tags += len(tags(text))
                result.wrapped += fitted != pinyin
                result.rows[text.count("\n") + 1] += 1
                result.new_chars |= set(pinyin) - set(hanzi)
                result.samples.append((hanzi, english, text))
            if changed:
                result.files[path] = check_rebuilt(path, data, message.to_bytes(), changed)
                result.lines[group] += len(changed)
                result.patched[group] += 1
    if not result.files:
        raise BuildError("No subtitles found to convert.")
    return result


def check_rebuilt(path: str, before: bytes, after: bytes, changed: dict[int, str]) -> bytes:
    """Re-read the rebuilt file: only the intended Simplified Chinese strings may differ."""
    old, new = MsgFile(before), MsgFile(after)
    same_shape = old.languages == new.languages and len(old.entries) == len(new.entries)
    for index, (a, b) in enumerate(zip(old.entries, new.entries)):
        wanted = dict(a.texts)
        if index in changed:
            wanted[LANG_SIMPLIFIED_CHINESE] = changed[index]
        same_shape &= (a.guid, a.name, a.attributes, wanted) == (b.guid, b.name, b.attributes, b.texts)
    if not same_shape:
        raise BuildError(f"Self-check failed after rebuilding {path}")
    return after


def load_font(path: Path) -> tuple[Font, bytes]:
    data = path.read_bytes()
    font = Font(data)
    missing = font.missing(PINYIN_TONE_VOWELS + "你好")
    if missing:
        raise FontError(f"{path.name} lacks needed characters: {' '.join(missing)}")
    return font, data


def choose_font(paks: GamePaks, given: str | None) -> tuple[Font, dict[str, bytes]]:
    """Return the font to measure with, plus replacement font files if any are needed."""
    if not given:
        fonts = []
        gaps: set[str] = set()
        for path in game_files.SC_FONTS:
            data = paks.read(path)
            if data is None:
                raise BuildError(f"Simplified Chinese font not found: {path}")
            fonts.append(Font(decode_oft(data)))
            gaps.update(fonts[-1].missing(PINYIN_TONE_VOWELS))
        have = len(PINYIN_TONE_VOWELS) - len(gaps)
        print(f"[OK] Game's Chinese font draws {have}/{len(PINYIN_TONE_VOWELS)} Pinyin tone vowels")
        if not gaps:
            return fonts[0], {}
        print(f"[INFO] Missing {' '.join(sorted(gaps))}: adding a font override")
    candidates = [Path(given).expanduser()] if given else COMMON_FONTS
    path = next((p for p in candidates if p.is_file()), None)
    if path is None:
        raise FontError("No usable font found. Pass one that has Hanzi and Pinyin tone marks: "
                        "--font <file.ttf>\n(tried " + ", ".join(map(str, candidates)) + ")")
    font, data = load_font(path)
    print(f"[INFO] Font override: {path}")
    return font, {target: encode_oft(data) for target in game_files.SC_FONTS}


def fluffy_zip(mode: str, files: dict[str, bytes]) -> bytes:
    """A mod archive in Fluffy Mod Manager's layout (loose files under natives/)."""
    folder = MODES[mode]
    info = (f"name=Mandarin Pinyin Subtitles - {MODE_LABELS[mode]}\r\n"
            "description=Replaces the Simplified Chinese subtitles with Pinyin.\r\n"
            "author=re9-pinyin-subtitles\r\nversion=1.0\r\n")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr(f"{folder}/modinfo.ini", info)
        for path, data in files.items():
            bundle.writestr(f"{folder}/{path}", data)
    return buffer.getvalue()


def print_stats(results: dict[str, Result]) -> None:
    first = next(iter(results.values()))
    for group, count in first.lines.items():
        print(f"       {group}: {count:,} lines in {first.patched[group]} files")
    for mode, result in results.items():
        rows = ", ".join(f"{n} rows: {c:,}" for n, c in sorted(result.rows.items()))
        print(f"       {MODE_LABELS[mode]}: {result.wrapped:,} long lines wrapped, "
              f"{result.tags} tags kept | {rows}")
    usable = [i for i, (zh, en, _) in enumerate(first.samples) if en.strip() and 6 <= len(zh) <= 28]
    print("\nSamples:")
    for i in usable[::max(1, len(usable) // 10)][:10]:
        print(f"\n  {first.samples[i][0]!r}  |  {first.samples[i][1]!r}")
        for mode, result in results.items():
            print(f"    [{mode}] " + result.samples[i][2].replace("\r\n", "\n        "))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build Pinyin subtitles for Resident Evil Requiem.")
    parser.add_argument("--game-dir", help="game folder (found automatically in Steam libraries)")
    parser.add_argument("--mode", choices=(*MODES, "all"), default="1",
                        help="1 = Pinyin + English (default), 2 = Hanzi + Pinyin + English, "
                             "3 = Hanzi + Pinyin, all = build all three")
    parser.add_argument("--font", help="replace the game's Chinese font with this .ttf/.otf (normally not needed)")
    parser.add_argument("--output", default=str(SCRIPT_DIR / "dist"), help="folder for built files (default: dist)")
    parser.add_argument("--include-documents", action="store_true",
                        help="also convert in-game files and notes (long texts may not fit the page)")
    parser.add_argument("--dry-run", action="store_true", help="convert and check everything, write nothing")
    parser.add_argument("--stats", action="store_true", help="print details and sample lines")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--install", action="store_true", help="install the built mode into the game folder")
    action.add_argument("--uninstall", action="store_true", help="remove the mod from the game folder")
    args = parser.parse_args()
    if args.install and args.mode == "all":
        parser.error("--install needs one mode: 1, 2 or 3")
    return args


def run(args: argparse.Namespace) -> None:
    game_dir = installer.find_game_dir(args.game_dir)
    print(f"[INFO] Game: {game_dir}", flush=True)
    if args.uninstall:
        if args.dry_run:
            print("[DRY RUN] Would remove the mod; nothing was changed.")
        else:
            installer.uninstall(game_dir)
        return

    started = time.time()
    paks = GamePaks(game_dir)
    font, overrides = choose_font(paks, args.font)
    messages = load_messages(paks, args.include_documents)
    converter = PinyinConverter()
    results: dict[str, Result] = {}
    for mode in MODES if args.mode == "all" else (args.mode,):
        result = results[mode] = build(messages, mode, converter, font)
        missing = font.missing(c for c in result.new_chars if not c.isspace())
        if missing:
            raise BuildError(f"The font cannot draw: {' '.join(missing)}")
        print(f"[OK] {MODE_LABELS[mode]}: {sum(result.lines.values()):,} lines in "
              f"{len(result.files)} files, 0 broken tags", flush=True)
    if args.stats:
        print_stats(results)
    if args.dry_run:
        print(f"[DRY RUN] All checks passed in {time.time() - started:.1f} s; nothing was written.")
        return

    output = Path(args.output).expanduser()
    output.mkdir(parents=True, exist_ok=True)
    for mode, result in results.items():
        files = {**result.files, **overrides}
        pak = write_pak(files)
        for suffix, data in ((".pak", pak), (".zip", fluffy_zip(mode, files))):
            target = output / (MODES[mode] + suffix)
            target.write_bytes(data)
            print(f"[DONE] {target} ({len(data) / 1e6:.1f} MB)")

    if not args.install:
        print(f"Not installed. To install: {RUN_CMD} --mode {next(iter(results))}")
        return
    installer.install(game_dir, pak)
    print(f"\n{MODE_LABELS[args.mode]} is installed.")
    if not IS_WINDOWS:
        print("Steam > game > Properties > Launch Options must contain:\n  " + installer.LAUNCH_OPTION)
    print("In the game, set the subtitle language to Simplified Chinese.\n"
          f"Switch:    {RUN_CMD} --mode 2\nUninstall: {RUN_CMD} --uninstall")


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        run(parse_args())
    except PermissionError as error:
        installer.fail(f"No access to {error.filename}. Close the game and try again.")
    except (InstallError, BuildError, FontError, MsgError, PakError, OSError) as error:
        installer.fail(error)


if __name__ == "__main__":
    main()
