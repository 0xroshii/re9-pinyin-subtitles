# Resident Evil Requiem Mandarin Pinyin Subtitles

Learn Mandarin while playing **Resident Evil Requiem** with real tone-mark Pinyin subtitles stacked with English and/or Hanzi. Works on **Windows** and **SteamOS** (Steam Deck, Legion Go S and other x86-64 Linux PCs).

**Status:** built and checked against the real game's text and fonts, and installed on a Legion Go S (SteamOS). It has not been confirmed on screen yet, and `windows.bat` has not been run on a Windows PC. Reports are welcome.

## Features

- **Real Pinyin tone marks** in the game's own Chinese font
- **3 modes** covering about 3,470 lines: dialogue, sound captions and character observations
- **Word-segmented Pinyin** via `jieba` + `pypinyin`, with syllable apostrophes (`Xī'ān`), spoken tones for 一 and 不, and capitalised character names
- **Markup-safe:** colour, icon, italic and `{0}` tags are checked on every line, and a build with a damaged tag stops
- **Clean UI:** menus, item names and speaker names stay as they are
- **Non-destructive:** the mod is one separate `.pak`. Game archives are only ever read
- **One command** to build and install, one to uninstall

## Modes

| Mode | Shows | Example |
|---|---|---|
| **1** *(default)* | Pinyin + English | `wǒ děi zǒu le.`<br>`I have to go.` |
| **2** | Hanzi + Pinyin + English | `我得走了。`<br>`wǒ děi zǒu le.`<br>`I have to go.` |
| **3** | Hanzi + Pinyin | `我得走了。`<br>`wǒ děi zǒu le.` |

Mode 2 is the tallest: most lines take 3 rows, and the longest dialogue takes 7.

## Windows

You need [Python 3.9 or newer](https://www.python.org/downloads/) and the game installed through Steam. Close the game, open a terminal in this folder and run:

```powershell
.\windows.bat
```

You can also double-click `windows.bat`. Then apply the [in-game settings](#in-game-settings).

## SteamOS / Linux

1. Switch to **Desktop Mode** (Steam button → *Power* → *Switch to Desktop*), open **Konsole**, go to this folder and run:

   ```bash
   ./steamos.sh
   ```

2. In Steam, open Resident Evil Requiem → *Properties* → *General* → *Launch Options* and paste:

   ```
   WINEDLLOVERRIDES="dinput8.dll=n,b" %command%
   ```

   This is needed once. Without it, Proton ignores the mod loader and the subtitles stay vanilla. If you already have launch options, put `WINEDLLOVERRIDES="dinput8.dll=n,b"` in front of your `%command%`.

3. Return to Gaming Mode and apply the [in-game settings](#in-game-settings).

It needs no `sudo` and leaves the system partition alone. The game is found in every Steam library, including on an SD card.

## In-Game Settings

In the game's language options:

- **Subtitles / text:** `Simplified Chinese`. The mod replaces this subtitle track, so no other language shows it
- **Voice:** `Chinese` for listening practice, or `English`
- Turn **subtitles** on, and **captions** too if you want sound descriptions

If the game offers only one setting for menus and subtitles, the menus will be in Chinese too.

## Switching Modes and Uninstalling

Close the game first. On SteamOS use `./steamos.sh` in place of `.\windows.bat`:

```powershell
.\windows.bat --mode 2      # Hanzi + Pinyin + English
.\windows.bat --mode 3      # Hanzi + Pinyin
.\windows.bat --uninstall   # back to vanilla
```

**After a game update,** run the install command again so the mod is rebuilt from the updated text.

Uninstalling removes only what this tool added. The mod loader stays if other mods use it. On SteamOS you can then clear the launch option.

### More options

| Option | Effect |
|---|---|
| `--game-dir "<folder>"` | Use this game folder instead of searching Steam |
| `--dry-run` | Convert and check everything, write nothing |
| `--stats` | Print line counts and sample lines |
| `--include-documents` | Also convert in-game files and notes. Long pages may not fit |
| `--font <file.ttf>` | Replace the game's Chinese font with your own |
| `--output <folder>` | Where built files go (default `dist`) |

To build without installing, set up Python yourself and run the builder directly:

```bash
pip install -r requirements.txt
python build_pinyin_subs.py --mode all
```

## How It Works

The builder reads the Simplified Chinese and English text from your game archives, using the newest version of each file when an update has replaced it. It writes a new Chinese subtitle track and packs it as `dist/re9_pinyin_<mode>.pak`.

The installer adds these files to the game folder:

- `pak_mods/re9_pinyin_subtitles.pak`, the mod
- `pak_mods/re9_pinyin_subtitles.json`, a record used for uninstalling
- `dinput8.dll`, the mod loader [REFramework](https://github.com/praydog/REFramework), downloaded from its official release and checked against a fixed checksum. An existing `dinput8.dll` is kept
- `re2_fw_config.txt`, which keeps the REFramework window closed at startup. Press **Insert** to open it

**Fluffy Mod Manager (Windows):** each build also writes a `.zip` in Fluffy's folder layout. Use either the zip or `windows.bat`, not both. The zip has not been tested in Fluffy yet.

### Fonts

No font patch is needed. The game's three Simplified Chinese fonts draw all **25 of 25** Pinyin tone vowels (`āáǎà ēéěè īíǐì ōóǒò ūúǔù ǖǘǚǜü`). Every build checks this again. If an update ever removes some, the builder replaces the font with DengXian from Windows, or asks for one through `--font`, such as [Noto Sans SC](https://fonts.google.com/noto/specimen/Noto+Sans+SC).

### Pinyin notes

- Third-tone changes are not written, as in textbooks: `nǐ hǎo`, not `ní hǎo`
- Pinyin is generated automatically. Expect an occasional wrong reading or word break
- The game's fonts have no capital `Ā`, so Ashcroft appears as `āshíkèluófūtè`

## Tests

```bash
pip install pytest
python -m pytest
```

Set `RE9_GAME_DIR` to your game folder to also check every subtitle file and font in the real game.

## Note on Game Assets

This repository contains **only the open-source builder**: no game text, fonts, archives or mod loader binaries. Everything is generated locally from your own copy of the game.

## License

[MIT](LICENSE)
