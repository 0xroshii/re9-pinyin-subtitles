"""Which game files hold subtitles. Paks store only path hashes, so the names are listed here."""
from __future__ import annotations

_AREAS = ("centba centce centhw centrb centuc ending ff2nd hotel3 mange mangl mangm2 mangm3 mangu "
          "mangua mangw manlc manlh manlm streetms underco underhb underlb").split()
_ROOT = "natives/stm/message"

DIALOGUE = [f"{_ROOT}/dialog/dialog_{name}.msg.23"
            for name in [*_AREAS, "movie", "battlepl", "platform", "reactionspl"]]
CAPTIONS = [f"{_ROOT}/soundsupport/soundsupport_{name}.msg.23"
            for name in [*(f"dialog_{a}" for a in [*_AREAS, "movie"]),
                         *(f"level_{a}" for a in _AREAS), "enemy", "hotel2"]]
OBSERVATIONS = [f"{_ROOT}/gamesystem/searchtelop.msg.23"]
DOCUMENTS = [f"{_ROOT}/gamesystem/file.msg.23"]

SUBTITLES = {"dialogue": DIALOGUE, "sound captions": CAPTIONS, "observations": OBSERVATIONS}

SC_FONTS = [f"natives/stm/gui/ui0000/font/mxiangheheiscpro-{weight}.oft.1"
            for weight in ("regular", "medium", "light")]
