"""Persistent settings, graphics presets and key/controller bindings."""
from __future__ import annotations

import copy
import json
import os
import platform
import shutil
from pathlib import Path

import pygame

APP_NAME = "nexus-strike"
APP_TITLE = "NEXUS STRIKE"
APP_VERSION = "1.0.0"
ABOUT_AUTHOR = "J~Net"
ABOUT_YEAR = 2026
ABOUT_TEXT = f"Made by (c) {ABOUT_AUTHOR} {ABOUT_YEAR}"

GRAPHICS_PRESETS = {
    "low": {
        "label": "Low",
        "render_scale": 0.60,
        "fxaa": False,
        "particles": 0.40,
        "sky_detail": 0,
        "view_distance": 55.0,
    },
    "medium": {
        "label": "Medium",
        "render_scale": 0.80,
        "fxaa": False,
        "particles": 0.80,
        "sky_detail": 1,
        "view_distance": 75.0,
    },
    "high": {
        "label": "High",
        "render_scale": 1.00,
        "fxaa": True,
        "particles": 1.25,
        "sky_detail": 2,
        "view_distance": 100.0,
    },
    "ultra": {
        "label": "Ultra",
        "render_scale": 1.00,
        "fxaa": True,
        "particles": 1.80,
        "sky_detail": 3,
        "view_distance": 140.0,
    },
}
GRAPHICS_KEYS = ("render_scale", "fxaa", "particles", "sky_detail", "view_distance")
PRESET_ORDER = ("auto", "low", "medium", "high", "ultra", "custom")

MODES = (
    {
        "id": "deathmatch",
        "name": "Free for All",
        "tag": "FREE-FOR-ALL",
        "desc": "Every striker for themselves. First to the elimination target wins.",
    },
    {
        "id": "team_deathmatch",
        "name": "Deathmatch",
        "tag": "TEAM DEATHMATCH",
        "desc": "Team deathmatch: Blue versus Red. Every elimination scores for your team — first team to the target wins.",
    },
    {
        "id": "juggernaut",
        "name": "Juggernaut",
        "tag": "FREE-FOR-ALL",
        "desc": "One striker becomes a super-powered Juggernaut. Hunt them down, take the crown and score bonus points.",
    },
    {
        "id": "ctf",
        "name": "Capture the Flag",
        "tag": "TEAM",
        "desc": "Steal the enemy flag and carry it to your base.",
    },
    {
        "id": "domination",
        "name": "Domination",
        "tag": "TEAM",
        "desc": "Hold zones A, B and C to earn points for your team.",
    },
    {
        "id": "onslaught",
        "name": "Onslaught",
        "tag": "CO-OP WAVES",
        "desc": "Allies versus relentless AI waves. Survive and clear waves.",
    },
)
MODE_IDS = tuple(m["id"] for m in MODES)
PVP_TEAM_MODES = ("team_deathmatch", "ctf", "domination")
TEAM_MODES = PVP_TEAM_MODES + ("onslaught",)
FFA_MODES = ("deathmatch", "juggernaut")

LEVELS = (
    {
        "id": "neon",
        "name": "Neon Foundry",
        "desc": "Glowing plasma forges and stacked cargo in a steel crucible.",
        "sky": "dusk",
    },
    {
        "id": "canyon",
        "name": "Canyon Relay",
        "desc": "A dusty comms outpost between towering red rock walls.",
        "sky": "sunset",
    },
    {
        "id": "orbital",
        "name": "Orbital Deck",
        "desc": "A research platform drifting above a blue giant.",
        "sky": "space",
    },
    {
        "id": "grid",
        "name": "Grid Zero",
        "desc": "A stark neon proving ground with clean sight lines.",
        "sky": "night",
    },
)
LEVEL_IDS = tuple(lv["id"] for lv in LEVELS)

DIFFICULTIES = {
    "easy": {
        "label": "Easy",
        "ai_health": 0.80,
        "ai_damage": 0.65,
        "ai_rate": 0.65,
        "ai_accuracy": 0.45,
        "ai_speed": 0.82,
        "ai_reaction": 0.75,
        "wave_bonus": -1,
    },
    "normal": {
        "label": "Normal",
        "ai_health": 1.00,
        "ai_damage": 1.00,
        "ai_rate": 1.00,
        "ai_accuracy": 1.00,
        "ai_speed": 1.00,
        "ai_reaction": 1.00,
        "wave_bonus": 0,
    },
    "hard": {
        "label": "Hard",
        "ai_health": 1.25,
        "ai_damage": 1.30,
        "ai_rate": 1.35,
        "ai_accuracy": 1.40,
        "ai_speed": 1.10,
        "ai_reaction": 1.35,
        "wave_bonus": 1,
    },
    "insane": {
        "label": "Insane",
        "ai_health": 1.55,
        "ai_damage": 1.65,
        "ai_rate": 1.65,
        "ai_accuracy": 1.85,
        "ai_speed": 1.20,
        "ai_reaction": 1.80,
        "wave_bonus": 2,
    },
}
DIFFICULTY_IDS = ("easy", "normal", "hard", "insane")

FPS_OPTIONS = (0, 30, 45, 60, 75, 90, 120, 144)
DURATION_OPTIONS = (1, 3, 5, 10, 15)
TARGETS = {
    "deathmatch": {"easy": 10, "normal": 15, "hard": 20, "insane": 25},
    "team_deathmatch": {"easy": 20, "normal": 30, "hard": 40, "insane": 50},
    "juggernaut": {"easy": 20, "normal": 30, "hard": 36, "insane": 45},
    "ctf": {"easy": 2, "normal": 3, "hard": 4, "insane": 5},
    "domination": {"easy": 100, "normal": 150, "hard": 200, "insane": 250},
    "onslaught": {"easy": 4, "normal": 5, "hard": 6, "insane": 8},
}

DEFAULT_BINDINGS = {
    "forward": {"kb": ["k:119", "k:1073741906"], "pad": None},
    "back": {"kb": ["k:115", "k:1073741905"], "pad": None},
    "left": {"kb": ["k:97", "k:1073741904"], "pad": None},
    "right": {"kb": ["k:100", "k:1073741903"], "pad": None},
    "jump": {"kb": ["k:32"], "pad": "j:0"},
    "sprint": {"kb": ["k:1073742049"], "pad": "j:3"},
    "shoot": {"kb": ["m:0"], "pad": "j:5"},
    "reload": {"kb": ["k:114"], "pad": "j:2"},
    "interact": {"kb": ["k:101"], "pad": "j:1"},
    "weapon1": {"kb": ["k:49"], "pad": None},
    "weapon2": {"kb": ["k:50"], "pad": None},
    "weapon_next": {"kb": ["k:113"], "pad": "j:4"},
    "scoreboard": {"kb": ["k:9"], "pad": "j:6"},
    "chat": {"kb": ["k:116"], "pad": "j:9"},
    "console": {"kb": ["k:96"], "pad": None},
    "pause": {"kb": ["k:27"], "pad": "j:7"},
    "voice": {"kb": ["k:118"], "pad": "j:10"},
    "switch_team": {"kb": ["k:109"], "pad": "j:8"},
}

ACTION_LABELS = (
    ("forward", "Move Forward"),
    ("back", "Move Back"),
    ("left", "Strafe Left"),
    ("right", "Strafe Right"),
    ("jump", "Jump"),
    ("sprint", "Sprint"),
    ("shoot", "Fire Weapon"),
    ("reload", "Reload"),
    ("interact", "Interact / Use"),
    ("weapon1", "Weapon 1"),
    ("weapon2", "Weapon 2"),
    ("weapon_next", "Next Weapon"),
    ("scoreboard", "Scoreboard"),
    ("chat", "Open Chat"),
    ("console", "Command Console"),
    ("pause", "Pause / Menu"),
    ("voice", "Push-to-Talk"),
    ("switch_team", "Switch Side"),
)

DEFAULT_SETTINGS = {
    "player_name": "Striker",
    "character": "Default",
    # Graphics
    "graphics_preset": "auto",
    "render_scale": 0.80,
    "fxaa": False,
    "particles": 0.80,
    "sky_detail": 1,
    "view_distance": 75.0,
    "vsync": True,
    "fps_limit": 60,
    "fullscreen": True,
    "show_fps": False,
    # Display / feel
    "fov": 82.0,
    "sensitivity": 1.0,
    "controller_sensitivity": 1.0,
    "invert_y": False,
    # Audio
    "master_volume": 0.80,
    "sfx_volume": 0.90,
    "music_volume": 0.45,
    "voice_volume": 0.85,
    # Gameplay defaults
    "mode": "deathmatch",
    "level": "neon",
    "difficulty": "normal",
    "ai_speed": 0.65,
    "auto_balance": True,
    "auto_balance_time": 10,
    "timed": True,
    "duration": 5,
    "ctf_target": 3,
    "bots": 7,
    "local_players": 1,
    "max_players": 8,
    # Online
    "public_host": "",
    "online_host_port": 8765,
    "online_family": "auto",
    "online_ipv6": "auto",
    "voice_enabled": True,
}

CONFIG_DIR_ENV = "NEXUS_STRIKE_HOME"


def config_dir() -> Path:
    override = os.environ.get(CONFIG_DIR_ENV)
    if override:
        return Path(override)
    base = os.environ.get("XDG_CONFIG_HOME")
    if base:
        return Path(base) / APP_NAME
    return Path.home() / ".config" / APP_NAME


def default_settings() -> dict:
    data = copy.deepcopy(DEFAULT_SETTINGS)
    data["bindings"] = copy.deepcopy(DEFAULT_BINDINGS)
    return data


def load_settings() -> dict:
    data = default_settings()
    path = config_dir() / "config.json"
    try:
        raw = json.loads(path.read_text())
        for key, value in raw.items():
            if key == "bindings" and isinstance(value, dict):
                for action, binding in value.items():
                    if action in data["bindings"] and isinstance(binding, dict):
                        kb = binding.get("kb")
                        pad = binding.get("pad")
                        if isinstance(kb, list) and all(isinstance(x, str) for x in kb):
                            data["bindings"][action]["kb"] = kb
                        if pad is None or isinstance(pad, str):
                            data["bindings"][action]["pad"] = pad
            elif key in data:
                data[key] = value
    except (OSError, ValueError, TypeError):
        pass
    data = sanitise_settings(data)
    return data


def save_settings(data: dict) -> bool:
    try:
        folder = config_dir()
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / "config.json"
        tmp = folder / "config.json.tmp"
        tmp.write_text(json.dumps(data, indent=2))
        tmp.replace(path)
        return True
    except OSError:
        return False


def reset_settings(data: dict) -> dict:
    fresh = default_settings()
    data.clear()
    data.update(fresh)
    return data


def sanitise_settings(data: dict) -> dict:
    def f(key, lo, hi):
        try:
            data[key] = max(lo, min(hi, float(data[key])))
        except (KeyError, TypeError, ValueError):
            data[key] = DEFAULT_SETTINGS[key]

    def i(key, lo, hi):
        try:
            data[key] = max(lo, min(hi, int(float(data[key]))))
        except (KeyError, TypeError, ValueError):
            data[key] = DEFAULT_SETTINGS[key]

    f("render_scale", 0.4, 1.0)
    f("particles", 0.2, 1.8)
    i("sky_detail", 0, 3)
    f("view_distance", 45.0, 140.0)
    i("fps_limit", 0, 144)
    f("fov", 65.0, 110.0)
    f("sensitivity", 0.2, 3.0)
    f("controller_sensitivity", 0.2, 3.0)
    f("master_volume", 0.0, 1.0)
    f("sfx_volume", 0.0, 1.0)
    f("music_volume", 0.0, 1.0)
    f("voice_volume", 0.0, 1.0)
    f("ai_speed", 0.25, 1.5)
    i("auto_balance_time", 3, 60)
    i("ctf_target", 1, 20)
    i("duration", 1, 15)
    i("bots", 0, 15)
    i("local_players", 1, 2)
    i("max_players", 2, 12)
    if data.get("mode") not in MODE_IDS:
        data["mode"] = "deathmatch"
    if data.get("level") not in LEVEL_IDS:
        data["level"] = "neon"
    if data.get("difficulty") not in DIFFICULTY_IDS:
        data["difficulty"] = "normal"
    if data.get("graphics_preset") not in PRESET_ORDER:
        data["graphics_preset"] = "auto"
    if not isinstance(data.get("player_name"), str) or not data["player_name"].strip():
        data["player_name"] = "Striker"
    data["player_name"] = data["player_name"].strip()[:18]
    if not isinstance(data.get("character"), str) or not data["character"].strip():
        data["character"] = "Default"
    data["character"] = data["character"].strip()[:32]
    if not isinstance(data.get("public_host"), str):
        data["public_host"] = ""
    data["public_host"] = data["public_host"].strip()[:80]
    try:
        data["online_host_port"] = max(1, min(65535, int(data.get("online_host_port", 8765))))
    except (TypeError, ValueError):
        data["online_host_port"] = 8765
    if data.get("online_family") not in ("auto", "ipv4", "ipv6"):
        data["online_family"] = "auto"
    if not isinstance(data.get("online_ipv6"), str):
        data["online_ipv6"] = "auto"
    data["online_ipv6"] = data["online_ipv6"].strip()[:64] or "auto"
    if data["online_ipv6"].lower() not in ("auto", "off"):
        import ipaddress
        try:
            data["online_ipv6"] = str(ipaddress.IPv6Address(data["online_ipv6"].strip("[]")))
        except ValueError:
            data["online_ipv6"] = "auto"
    else:
        data["online_ipv6"] = data["online_ipv6"].lower()
    for key in ("fxaa", "vsync", "fullscreen", "show_fps", "invert_y", "timed", "voice_enabled", "auto_balance"):
        data[key] = bool(data.get(key, DEFAULT_SETTINGS[key]))
    if data.get("local_players") == 2:
        data["local_players"] = 2
    if not isinstance(data.get("bindings"), dict):
        data["bindings"] = copy.deepcopy(DEFAULT_BINDINGS)
    return data


def score_target(mode: str, difficulty: str) -> int:
    return TARGETS.get(mode, TARGETS["deathmatch"]).get(difficulty, 15)


def auto_graphics_environment() -> dict:
    """Detect CPU / RAM / platform for the hardware auto-tune."""
    cores = os.cpu_count() or 2
    ram_gb = 4.0
    try:
        if hasattr(os, "sysconf"):
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            ram_gb = round(pages * page_size / (1024 ** 3), 1)
    except (ValueError, OSError):
        pass
    model = ""
    for p in ("/proc/device-tree/model", "/sys/firmware/devicetree/base/model"):
        try:
            model = Path(p).read_text(errors="ignore").strip("\x00 \n")
            break
        except OSError:
            continue
    return {
        "cores": cores,
        "ram_gb": ram_gb,
        "platform": platform.system(),
        "machine": platform.machine(),
        "model": model,
    }


def choose_auto_preset(gl_renderer: str, gl_vendor: str = "") -> tuple[str, str]:
    """Return (preset_name, reason) for the hardware being used."""
    r = (gl_renderer or "").lower()
    v = (gl_vendor or "").lower()
    env = auto_graphics_environment()
    is_rpi = "raspberry" in env["model"].lower() or "bcm" in r
    if "llvmpipe" in r or "softpipe" in r or "software" in r:
        return "low", "Software renderer detected - using Low"
    if any(x in r for x in ("v3d", "broadcom")) or is_rpi:
        if env["ram_gb"] <= 4.2:
            return "medium", "Raspberry Pi / Broadcom V3D GPU detected - Medium tuned for 4 GB"
        return "high", "Raspberry Pi / Broadcom V3D GPU detected - High"
    if any(x in r for x in ("nvidia", "geforce", "rtx", "gtx")) or ("amd" in r and "radeon" in r and "vega" not in r and "graphics" not in r):
        return "ultra", f"Dedicated GPU detected ({gl_renderer}) - Ultra"
    if any(x in r for x in ("intel", "mesa", "radeon", "vulkan", "adreno", "mali")):
        if env["ram_gb"] <= 4.2:
            return "medium", f"Integrated GPU detected ({gl_renderer}) - Medium"
        return "high", f"Capable GPU detected ({gl_renderer}) - High"
    if env["cores"] >= 8 and env["ram_gb"] >= 12:
        return "high", "Modern multi-core system - High"
    return "medium", "Balanced automatic preset - Medium"


def apply_graphics_preset(settings: dict, preset: str) -> str:
    """Apply a named preset to settings. Returns a human readable reason."""
    if preset == "auto":
        preset = "medium"
    vals = GRAPHICS_PRESETS.get(preset, GRAPHICS_PRESETS["medium"])
    for key in GRAPHICS_KEYS:
        settings[key] = vals[key]
    if preset in GRAPHICS_PRESETS:
        settings["graphics_preset"] = preset
    return preset


def mark_custom_graphics(settings: dict) -> None:
    if settings.get("graphics_preset") not in ("custom",):
        settings["graphics_preset"] = "custom"


def token_label(token) -> str:
    if not token:
        return "-"
    if token.startswith("k:"):
        try:
            code = int(token[2:])
            name = pygame.key.name(code)
        except (ValueError, TypeError):
            name = token[2:]
        special = {
            "left shift": "L-Shift",
            "right shift": "R-Shift",
            "left ctrl": "L-Ctrl",
            "right ctrl": "R-Ctrl",
            "left alt": "L-Alt",
            "right alt": "R-Alt",
            "escape": "Esc",
            "return": "Enter",
            "backspace": "Bksp",
            "space": "Space",
            "tab": "Tab",
            "up": "Up",
            "down": "Down",
            "left": "Left",
            "right": "Right",
            "`": "` (Tilde)",
            "caps lock": "CapsLock",
            "page up": "PgUp",
            "page down": "PgDn",
            "left": "Left",
            "kp enter": "NumEnter",
        }
        label = special.get(name, name)
        if len(label) == 1:
            label = label.upper()
        elif len(label) > 1 and name not in special:
            label = label.title()
        return label
    if token.startswith("m:"):
        try:
            idx = int(token[2:])
        except ValueError:
            idx = 0
        return ("Mouse Left", "Mouse Middle", "Mouse Right", "Mouse 4", "Mouse 5")[min(idx, 4)]
    if token.startswith("j:"):
        try:
            idx = int(token[2:])
        except ValueError:
            idx = 0
        names = {0: "A / Cross", 1: "B / Circle", 2: "X / Square", 3: "Y / Triangle",
                 4: "LB / L1", 5: "RB / R1", 6: "Back / Share", 7: "Start / Options",
                 8: "L3", 9: "R3", 10: "Guide"}
        return f"Pad {names.get(idx, 'Btn ' + str(idx))}"
    return token


def event_to_token(event) -> str | None:
    """Convert a pygame input event into a binding token."""
    if event.type == pygame.KEYDOWN:
        return f"k:{event.key}"
    if event.type == pygame.MOUSEBUTTONDOWN:
        if 1 <= event.button <= 5:
            return f"m:{event.button - 1}"
    if event.type == pygame.JOYBUTTONDOWN:
        return f"j:{event.button}"
    return None
