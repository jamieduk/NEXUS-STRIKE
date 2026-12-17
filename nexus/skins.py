"""Player character skins loaded from drop-in JSON files.

Skins are discovered from ``./skins/<Character-Name>/skin.json`` and from
``./mods/<ModName>/skins/<Character-Name>/skin.json``.  A missing or broken
skin never stops the game: callers fall back to the built-in striker model.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

COLOR_TOKENS = {
    "team", "team_dark", "team_glow", "gold", "white", "dark", "black",
    "metal", "light", "red", "green", "blue", "amber", "orange", "cyan",
    "magenta", "skin", "glass",
}
ANIMS = {"", "none", "leg_l", "leg_r", "arm_l", "arm_r", "bob"}
NAMED_COLORS = {
    "white": (0.92, 0.94, 0.98), "black": (0.02, 0.025, 0.035), "dark": (0.08, 0.09, 0.12),
    "metal": (0.34, 0.39, 0.48), "light": (0.56, 0.61, 0.69), "gold": (1.0, 0.72, 0.18),
    "red": (0.95, 0.18, 0.22), "green": (0.25, 0.85, 0.45), "blue": (0.20, 0.48, 1.0),
    "amber": (1.0, 0.65, 0.15), "orange": (1.0, 0.48, 0.12), "cyan": (0.20, 0.90, 1.0),
    "magenta": (1.0, 0.25, 0.68), "skin": (0.82, 0.62, 0.48), "glass": (0.55, 0.85, 1.0),
}
MAX_PARTS = 256


@dataclass
class SkinPart:
    pos: tuple
    size: tuple
    color: object  # tuple(r,g,b,a) or "@token"
    emissive: float = 0.0
    anim: str = ""


@dataclass
class Skin:
    name: str                 # canonical folder name (used to match players)
    author: str
    description: str
    parts: list = field(default_factory=list)
    icon_path: Path | None = None
    source_dir: Path | None = None
    source: str = "skins"     # "skins" or the mod folder name
    beacon: bool = True
    version: str = "1"

    def top_y(self):
        try:
            return max(p.pos[1] + p.size[1] * 0.5 for p in self.parts)
        except Exception:
            return 1.8

    def palette(self, limit=6):
        out = []
        for p in self.parts:
            if isinstance(p.color, tuple) and len(p.color) >= 3:
                rgb = (int(max(0, min(1, p.color[0])) * 255),
                       int(max(0, min(1, p.color[1])) * 255),
                       int(max(0, min(1, p.color[2])) * 255))
                if rgb not in out:
                    out.append(rgb)
                    if len(out) >= limit:
                        break
        return out


def _num(v, lo, hi, default=0.0):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(x):
        return default
    return max(lo, min(hi, x))


def _vec3(v, lo, hi, default=0.0):
    if not isinstance(v, (list, tuple)) or len(v) != 3:
        return None
    return tuple(_num(v[i], lo, hi, default) for i in range(3))


def parse_color(spec):
    """Return an RGBA tuple or an '@token' string. Never raises."""
    if isinstance(spec, str):
        s = spec.strip()
        if s.startswith("@"):
            tok = s[1:].lower()
            if tok in COLOR_TOKENS:
                return "@" + tok
            return (1.0, 1.0, 1.0, 1.0)
        low = s.lower()
        if low in NAMED_COLORS:
            r, g, b = NAMED_COLORS[low]
            return (r, g, b, 1.0)
        if s.startswith("#"):
            h = s[1:]
            try:
                if len(h) == 3:
                    return tuple(int(c * 2, 16) / 255.0 for c in h) + (1.0,)
                if len(h) == 6:
                    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0,
                            int(h[4:6], 16) / 255.0, 1.0)
                if len(h) == 8:
                    return (int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0,
                            int(h[4:6], 16) / 255.0, int(h[6:8], 16) / 255.0)
            except ValueError:
                pass
        return (1.0, 1.0, 1.0, 1.0)
    if isinstance(spec, (list, tuple)) and len(spec) in (3, 4):
        vals = []
        for x in spec:
            try:
                vals.append(float(x))
            except (TypeError, ValueError):
                return (1.0, 1.0, 1.0, 1.0)
        if not all(math.isfinite(x) for x in vals):
            return (1.0, 1.0, 1.0, 1.0)
        if max(vals[:3]) > 1.0:
            vals = [x / 255.0 for x in vals]
        if len(vals) == 3:
            vals.append(1.0)
        return tuple(max(0.0, min(1.0, x)) for x in vals)
    return (1.0, 1.0, 1.0, 1.0)


def _parse_skin(folder: Path, fallback_name: str, source: str):
    jf = folder / "skin.json"
    try:
        raw = json.loads(jf.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(raw, dict):
        return None
    raw_parts = raw.get("parts")
    if not isinstance(raw_parts, list) or not raw_parts:
        return None
    parts = []
    for item in raw_parts[:MAX_PARTS]:
        if not isinstance(item, dict):
            continue
        pos = _vec3(item.get("pos"), -6.0, 6.0, 0.0)
        size = _vec3(item.get("size"), 0.01, 5.0, 0.1)
        if pos is None or size is None:
            continue
        anim = str(item.get("anim", "") or "").strip().lower()
        if anim not in ANIMS:
            anim = ""
        if anim == "none":
            anim = ""
        parts.append(SkinPart(
            pos=pos, size=size, color=parse_color(item.get("color", "#ffffff")),
            emissive=_num(item.get("emissive", 0.0), 0.0, 1.6, 0.0), anim=anim,
        ))
    if not parts:
        return None
    author = str(raw.get("author", "Unknown") or "Unknown").strip()[:40]
    desc = str(raw.get("description", "") or "").strip()[:300]
    version = str(raw.get("version", "1") or "1").strip()[:16]
    icon = folder / "icon.png"
    return Skin(
        name=fallback_name[:32], author=author, description=desc, parts=parts,
        icon_path=icon if icon.is_file() else None, source_dir=folder,
        source=source, beacon=bool(raw.get("beacon", True)), version=version,
    )


class SkinLibrary:
    def __init__(self):
        self.skins: dict[str, Skin] = {}   # casefolded name -> Skin
        self._file_cache: dict[str, tuple] = {}
        self._loaded = False
        self.last_error = ""

    @staticmethod
    def roots():
        sdir = os.environ.get("NEXUS_SKINS_DIR")
        mdir = os.environ.get("NEXUS_MODS_DIR")
        return (Path(sdir) if sdir else ROOT / "skins",
                Path(mdir) if mdir else ROOT / "mods")

    def _discover(self):
        main, mods_root = self.roots()
        found = []  # (folder name, folder path, source label)
        try:
            if main.is_dir():
                for entry in sorted(main.iterdir(), key=lambda p: p.name.casefold()):
                    if entry.is_dir() and (entry / "skin.json").is_file():
                        found.append((entry.name, entry, "skins"))
        except OSError:
            pass
        try:
            if mods_root.is_dir():
                for mod in sorted(mods_root.iterdir(), key=lambda p: p.name.casefold()):
                    if not mod.is_dir():
                        continue
                    mskins = mod / "skins"
                    if not mskins.is_dir():
                        continue
                    for entry in sorted(mskins.iterdir(), key=lambda p: p.name.casefold()):
                        if entry.is_dir() and (entry / "skin.json").is_file():
                            found.append((entry.name, entry, mod.name))
        except OSError:
            pass
        return found

    def refresh(self):
        self._loaded = True
        found = self._discover()
        new_skins: dict[str, Skin] = {}
        new_cache: dict[str, tuple] = {}
        self.last_error = ""
        for name, folder, source in found:
            key = name.casefold()
            if key in new_skins or key == "default":
                continue
            jf = folder / "skin.json"
            try:
                st = jf.stat()
                sig = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
            ck = str(jf)
            cached = self._file_cache.get(ck)
            if cached is not None and cached[0] == sig:
                skin = cached[1]
            else:
                skin = _parse_skin(folder, name, source)
                if skin is None:
                    self.last_error = f"Could not load skins/{name}/skin.json"
            new_cache[ck] = (sig, skin)
            if skin is not None:
                new_skins[key] = skin
        self.skins = new_skins
        self._file_cache = new_cache
        return list(self.skins.values())

    def ensure_loaded(self):
        if not self._loaded:
            self.refresh()

    def list_skins(self):
        self.ensure_loaded()
        return sorted(self.skins.values(), key=lambda s: s.name.casefold())

    def get(self, name):
        self.ensure_loaded()
        if not name:
            return None
        key = str(name).strip().casefold()
        if not key or key == "default":
            return None
        return self.skins.get(key)

    def canonical_name(self, name):
        if not name or str(name).strip().casefold() == "default":
            return "Default"
        self.ensure_loaded()
        sk = self.get(name)
        return sk.name if sk is not None else "Default"


_LIBRARY = SkinLibrary()


def library() -> SkinLibrary:
    return _LIBRARY


def refresh_skins():
    return _LIBRARY.refresh()


def list_skins():
    return _LIBRARY.list_skins()


def get_skin(name):
    return _LIBRARY.get(name)


def skin_exists(name):
    return _LIBRARY.get(name) is not None


def canonical_character(name):
    return _LIBRARY.canonical_name(name)


def resolve_color(spec, tokens):
    if isinstance(spec, str) and spec.startswith("@"):
        return tokens.get(spec[1:], (1.0, 1.0, 1.0, 1.0))
    return spec


def token_colors(team_rgba, is_juggernaut=False):
    if is_juggernaut:
        tc = (1.0, 0.72, 0.18, 1.0)
    else:
        tc = team_rgba
    r, g, b = tc[0], tc[1], tc[2]
    return {
        "team": (r, g, b, 1.0),
        "team_glow": (r, g, b, 1.0),
        "team_dark": (min(1.0, r * 0.52 + 0.05), min(1.0, g * 0.52 + 0.06),
                      min(1.0, b * 0.52 + 0.08), 1.0),
        "gold": (1.0, 0.72, 0.18, 1.0),
        "white": (0.92, 0.94, 0.98, 1.0),
        "black": (0.02, 0.025, 0.035, 1.0),
        "dark": (0.08, 0.09, 0.12, 1.0),
        "metal": (0.34, 0.39, 0.48, 1.0),
        "light": (0.56, 0.61, 0.69, 1.0),
        "red": (0.95, 0.18, 0.22, 1.0),
        "green": (0.25, 0.85, 0.45, 1.0),
        "blue": (0.20, 0.48, 1.0, 1.0),
        "amber": (1.0, 0.65, 0.15, 1.0),
        "orange": (1.0, 0.48, 0.12, 1.0),
        "cyan": (0.20, 0.90, 1.0, 1.0),
        "magenta": (1.0, 0.25, 0.68, 1.0),
        "skin": (0.82, 0.62, 0.48, 1.0),
        "glass": (0.55, 0.85, 1.0, 1.0),
    }
