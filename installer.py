"""Finds the game on Windows and Linux, and installs / uninstalls the mod.

The mod lives in <game>/pak_mods/, which REFramework loads on top of the game's own archives.
No game file is opened for writing. A small record file lists what was added, so uninstalling
removes exactly that and nothing else.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

IS_WINDOWS = os.name == "nt"
RUN_CMD = "windows.bat" if IS_WINDOWS else "./steamos.sh"
GAME_FOLDER = "RESIDENT EVIL requiem BIOHAZARD requiem"
GAME_EXE = "re9.exe"
BASE_PAK = "re_chunk_000.pak"

MOD_DIR = "pak_mods"
MOD_PAK = f"{MOD_DIR}/re9_pinyin_subtitles.pak"
RECORD = f"{MOD_DIR}/re9_pinyin_subtitles.json"
LOADER = "dinput8.dll"
LOADER_CONFIG = "re2_fw_config.txt"  # REFramework uses this name for every game
LOADER_LOG = "re2_framework_log.txt"
# Keeps the REFramework window closed at startup (Insert opens it)
LOADER_CONFIG_TEXT = ("REFrameworkConfig_RememberMenuState=true\n"
                      "REFrameworkConfig_MenuOpen=false\n")
LAUNCH_OPTION = 'WINEDLLOVERRIDES="dinput8.dll=n,b" %command%'

_BUILD = "nightly-01481-186a3435b7ce4ff4ac270aa9f9605436c7836786"
REFRAMEWORK_URL = ("https://github.com/praydog/REFramework-nightly/releases/download/"
                   f"{_BUILD}/REFramework.zip")
REFRAMEWORK_SHA256 = "1749cc2d172c4a8eb596b15c9f8d45f591eb6a1ae0c4c5feb4a521b2a40aa312"

LINUX_STEAM_ROOTS = ("~/.local/share/Steam", "~/.steam/steam",
                     "~/.var/app/com.valvesoftware.Steam/.local/share/Steam")


class InstallError(Exception):
    pass


def is_game_dir(path: Path) -> bool:
    return (path / BASE_PAK).is_file() and (path / GAME_EXE).is_file()


def steam_libraries(root: Path) -> list[Path]:
    """A Steam folder plus every extra library (other drives, SD cards) it knows about."""
    libraries = [root]
    vdf = root / "steamapps" / "libraryfolders.vdf"
    if vdf.is_file():
        text = vdf.read_text(encoding="utf-8", errors="replace")
        libraries += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', text)]
    return libraries


def _steam_roots() -> list[Path]:
    if not IS_WINDOWS:
        return [Path(root).expanduser() for root in LINUX_STEAM_ROOTS]
    roots = [Path(r"C:\Program Files (x86)\Steam")]
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            roots.insert(0, Path(winreg.QueryValueEx(key, "SteamPath")[0]))
    except OSError:
        pass
    return roots


def find_game_dir(given: str | None) -> Path:
    if given:
        path = Path(given).expanduser().resolve()
        if is_game_dir(path):
            return path
        raise InstallError(f"Not a Resident Evil Requiem folder (no {GAME_EXE} + {BASE_PAK}): {path}")
    for root in _steam_roots():
        for library in steam_libraries(root):
            path = library / "steamapps" / "common" / GAME_FOLDER
            if is_game_dir(path):
                return path
    raise InstallError("Could not find Resident Evil Requiem.\n"
                       f'Pass its folder: {RUN_CMD} --game-dir "<path to>/{GAME_FOLDER}"')


def game_is_running() -> bool:
    """Linux only; on Windows a running game locks the files and the copy itself fails."""
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            program = cmdline.read_bytes().split(b"\0")[0]
        except OSError:
            continue
        if re.split(rb"[\\/]", program)[-1].lower() == GAME_EXE.encode():
            return True
    return False


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".new")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def download_loader() -> bytes:
    """REFramework's dinput8.dll, from the pinned official release."""
    print(f"[SETUP] REFramework ({_BUILD[:13]})", flush=True)
    try:
        with urllib.request.urlopen(REFRAMEWORK_URL, timeout=60) as response:
            archive = response.read()
    except OSError as error:
        raise InstallError(f"Could not download REFramework: {error}\n{REFRAMEWORK_URL}") from error
    if _sha256(archive) != REFRAMEWORK_SHA256:
        raise InstallError("The REFramework download is corrupt (checksum mismatch). Nothing was installed.")
    with zipfile.ZipFile(io.BytesIO(archive)) as bundle:
        return bundle.read(LOADER)


def _read_record(game_dir: Path) -> dict:
    try:
        record = json.loads((game_dir / RECORD).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except ValueError as error:
        raise InstallError(f"Damaged install record: {game_dir / RECORD}") from error
    return record.get("files", {})


def install(game_dir: Path, pak: bytes, get_loader=download_loader) -> None:
    if game_is_running():
        raise InstallError("Resident Evil Requiem is running. Close it and run this again.")
    files = _read_record(game_dir)
    if (game_dir / MOD_PAK).exists() and MOD_PAK not in files:
        raise InstallError(f"{game_dir / MOD_PAK} was not installed by this tool; not touching it.")

    new: dict[str, bytes] = {}
    if (game_dir / LOADER).exists():
        print(f"[OK] {LOADER} is already there; keeping it")
    else:
        files.pop(LOADER, None)
        new[LOADER] = get_loader()
        if not (game_dir / LOADER_CONFIG).exists():
            new[LOADER_CONFIG] = LOADER_CONFIG_TEXT.encode()
    new[MOD_PAK] = pak

    # The record goes first: an interrupted install can then still be uninstalled cleanly.
    files.update({name: _sha256(data) for name, data in new.items()})
    _write(game_dir / RECORD, json.dumps({"files": files}, indent=2).encode())
    for name, data in new.items():
        _write(game_dir / name, data)
        print(f"[ACTIVE] Installed {game_dir / name}")


def uninstall(game_dir: Path) -> None:
    if game_is_running():
        raise InstallError("Resident Evil Requiem is running. Close it and run this again.")
    files = _read_record(game_dir)
    if not files:
        print(f"[OK] Nothing to remove: the mod is not installed in {game_dir}")
        return

    remove = [MOD_PAK]
    if LOADER in files:
        loader = game_dir / LOADER
        others = [p for p in (game_dir / MOD_DIR).rglob("*")
                  if p.is_file() and p not in (game_dir / MOD_PAK, game_dir / RECORD)]
        for folder in ("autorun", "plugins"):
            others += [p for p in (game_dir / "reframework" / folder).rglob("*") if p.is_file()]
        if others:
            print(f"[OK] Keeping {LOADER}: other mods use it (for example {others[0].name})")
        elif loader.is_file() and _sha256(loader.read_bytes()) != files[LOADER]:
            print(f"[OK] Keeping {LOADER}: it was changed after this tool installed it")
        else:
            remove.append(LOADER)
            if LOADER_CONFIG in files:  # REFramework rewrites its settings and log on every start
                remove += [LOADER_CONFIG, LOADER_LOG]
    for name in remove:
        path = game_dir / name
        if path.is_file():
            path.unlink()
            print(f"[OK] Removed {path}")
    (game_dir / RECORD).unlink()
    if not any((game_dir / MOD_DIR).iterdir()):
        (game_dir / MOD_DIR).rmdir()
    if LOADER in remove and (game_dir / "reframework").is_dir():
        print(f"[NOTE] REFramework's own data folder is left in place: {game_dir / 'reframework'}")
    print("[DONE] Back to vanilla. Game files were never changed.")


def fail(message: object) -> None:
    sys.exit(f"[ERROR] {message}")
