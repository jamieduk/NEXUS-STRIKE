"""Shared gameplay data types: players, flags, control points and pickups."""
from __future__ import annotations

import math

import numpy as np

from .math3d import clamp, vec3

PLAYER_RADIUS = 0.36
PLAYER_HEIGHT = 1.80
EYE_HEIGHT = 1.62
STEP_HEIGHT = 0.56
GRAVITY = 19.0
JUMP_SPEED = 6.9
MOVE_SPEED = 6.6
SPRINT_SPEED = 8.9

WEAPONS = (
    {
        "id": "pulse",
        "name": "Pulse Rifle",
        "short": "PULSE",
        "damage": 17.0,
        "pellets": 1,
        "spread": 0.011,
        "rate": 8.2,
        "mag": 30,
        "reserve": 120,
        "max_reserve": 180,
        "reload": 1.5,
        "range": 110.0,
        "auto": True,
        "headshot": 1.6,
        "sound": "rifle",
        "tracer": (0.35, 0.92, 1.0),
        "falloff": 0.0,
    },
    {
        "id": "scatter",
        "name": "Scatter Gun",
        "short": "SCATTER",
        "damage": 11.0,
        "pellets": 8,
        "spread": 0.095,
        "rate": 1.15,
        "mag": 6,
        "reserve": 24,
        "max_reserve": 36,
        "reload": 1.95,
        "range": 40.0,
        "auto": False,
        "headshot": 1.25,
        "sound": "shotgun",
        "tracer": (1.0, 0.72, 0.32),
        "falloff": 0.55,
    },
)

BOT_NAMES = (
    "Vex", "Nova", "Rook", "Blaze", "Echo", "Kilo", "Onyx", "Pyro",
    "Quill", "Raze", "Sable", "Talon", "Umbra", "Volt", "Wraith", "Xeno",
    "Yuki", "Zephyr", "Astra", "Bolt", "Cipher", "Dusk", "Flint", "Ghost",
    "Helix", "Ion", "Jinx", "Karma", "Lynx", "Mirage", "Nyx", "Orbit",
)

FFA_COLORS = (
    (1.0, 0.58, 0.18, 1.0),
    (0.70, 0.42, 1.0, 1.0),
    (0.20, 0.90, 0.60, 1.0),
    (1.0, 0.82, 0.20, 1.0),
    (1.0, 0.38, 0.58, 1.0),
    (0.38, 0.78, 1.0, 1.0),
    (0.86, 0.92, 0.38, 1.0),
    (0.48, 1.0, 0.55, 1.0),
)

TEAM_COLORS = {
    0: (0.20, 0.62, 1.0, 1.0),
    1: (1.0, 0.26, 0.34, 1.0),
}
TEAM_NAMES = {0: "Blue", 1: "Red"}


class PlayerInput:
    __slots__ = ("forward", "strafe", "yaw", "pitch", "jump", "shoot", "reload",
                 "interact", "sprint", "switch_next", "weapon")

    def __init__(self):
        self.forward = 0.0
        self.strafe = 0.0
        self.yaw = 0.0
        self.pitch = 0.0
        self.jump = False
        self.shoot = False
        self.reload = False
        self.interact = False
        self.sprint = False
        self.switch_next = False
        self.weapon = -1

    def reset(self):
        self.forward = 0.0
        self.strafe = 0.0
        self.jump = False
        self.shoot = False
        self.reload = False
        self.interact = False
        self.sprint = False
        self.switch_next = False
        self.weapon = -1

    def copy_from(self, other: "PlayerInput"):
        self.forward = other.forward
        self.strafe = other.strafe
        self.yaw = other.yaw
        self.pitch = other.pitch
        self.jump = other.jump
        self.shoot = other.shoot
        self.reload = other.reload
        self.interact = other.interact
        self.sprint = other.sprint
        self.switch_next = other.switch_next
        self.weapon = other.weapon

    def to_net(self):
        return {
            "f": round(float(self.forward), 3),
            "s": round(float(self.strafe), 3),
            "y": round(float(self.yaw), 4),
            "p": round(float(self.pitch), 4),
            "j": int(bool(self.jump)),
            "sh": int(bool(self.shoot)),
            "r": int(bool(self.reload)),
            "i": int(bool(self.interact)),
            "sp": int(bool(self.sprint)),
            "n": int(bool(self.switch_next)),
            "w": int(self.weapon),
        }

    def from_net(self, d):
        def num(key, default, lo=None, hi=None):
            try:
                v = float(d.get(key, default))
            except (TypeError, ValueError):
                v = default
            if not math.isfinite(v):
                v = default
            if lo is not None and v < lo:
                v = lo
            if hi is not None and v > hi:
                v = hi
            return v

        self.forward = num("f", 0.0, -1.0, 1.0)
        self.strafe = num("s", 0.0, -1.0, 1.0)
        self.yaw = num("y", 0.0)
        self.pitch = num("p", 0.0, -1.5, 1.5)
        self.jump = bool(d.get("j", 0))
        self.shoot = bool(d.get("sh", 0))
        self.reload = bool(d.get("r", 0))
        self.interact = bool(d.get("i", 0))
        self.sprint = bool(d.get("sp", 0))
        self.switch_next = bool(d.get("n", 0))
        try:
            w = int(d.get("w", -1))
        except (TypeError, ValueError):
            w = -1
        self.weapon = w if -1 <= w < len(WEAPONS) else -1


class Player:
    def __init__(self, pid, name, team, is_bot=False, is_local=False, slot=0, character="Default"):
        self.pid = pid
        self.name = name
        self.team = team
        self.is_bot = is_bot
        self.is_local = is_local
        self.slot = slot
        self.character = str(character or "Default")[:32]
        self.team_mode = True
        self.pos = vec3(0.0, 0.0, 0.0)
        self.net_target = self.pos.copy()
        self.vel = vec3(0.0, 0.0, 0.0)
        self.yaw = 0.0
        self.pitch = 0.0
        self.max_health = 100.0
        self.health = 100.0
        self.alive = True
        self.respawn_timer = 0.0
        self.ammo = [w["mag"] for w in WEAPONS]
        self.reserve = [w["reserve"] for w in WEAPONS]
        self.weapon = 0
        self.reload_t = 0.0
        self.shoot_cd = 0.0
        self.switch_t = 0.0
        self.invuln = 0.0
        self.score = 0
        self.kills = 0
        self.deaths = 0
        self.captures = 0
        self.on_ground = True
        self.walk_phase = 0.0
        self.moving = 0.0
        self.muzzle_t = 0.0
        self.hit_flash = 0.0
        self.damage_mult = 1.0
        self.fire_rate_mult = 1.0
        self.speed_mult = 1.0
        self.base_max_health = 100.0
        self.base_damage_mult = 1.0
        self.base_speed_mult = 1.0
        self.juggernaut = False
        self.ctrl = PlayerInput()
        self.prev_shoot = False
        self.brain = None
        self.ping = 0
        self.carrier_flag = -1
        self.voice = False
        self.last_attacker = None
        self.connected = True

    def eye_pos(self):
        return vec3(self.pos[0], self.pos[1] + EYE_HEIGHT, self.pos[2])

    def view_dir(self):
        cp = math.cos(self.pitch)
        return vec3(math.sin(self.yaw) * cp, math.sin(self.pitch), -math.cos(self.yaw) * cp)

    def color(self):
        if self.team_mode:
            return TEAM_COLORS.get(self.team, FFA_COLORS[self.slot % len(FFA_COLORS)])
        return FFA_COLORS[self.slot % len(FFA_COLORS)]

    def to_net(self):
        return {
            "id": self.pid,
            "n": self.name,
            "t": self.team,
            "b": int(self.is_bot),
            "s": self.slot,
            "p": [round(float(v), 3) for v in self.pos],
            "y": round(float(self.yaw), 4),
            "pt": round(float(self.pitch), 4),
            "h": round(float(self.health), 1),
            "mh": round(float(self.max_health), 1),
            "al": int(self.alive),
            "rt": round(float(self.respawn_timer), 2),
            "w": self.weapon,
            "a": list(self.ammo),
            "r": list(self.reserve),
            "rl": round(float(self.reload_t), 3),
            "cd": round(float(self.shoot_cd), 3),
            "sc": self.score,
            "k": self.kills,
            "d": self.deaths,
            "c": self.captures,
            "iv": round(float(self.invuln), 2),
            "cf": self.carrier_flag,
            "jg": int(self.juggernaut),
            "ch": self.character,
            "pi": self.ping,
            "vo": int(self.voice),
        }

    def from_net(self, d):
        old_pos = self.pos.copy()
        self.name = d.get("n", self.name)
        self.team = int(d.get("t", self.team))
        self.is_bot = bool(d.get("b", False))
        self.slot = int(d.get("s", self.slot))
        self.net_target = vec3(*d["p"])
        if not getattr(self, "_net_init", False):
            self.pos = self.net_target.copy()
            self._net_init = True
        else:
            # If the server teleported us (respawn/large gap), snap immediately.
            if float(np.linalg.norm(self.net_target - old_pos)) > 6.0:
                self.pos = self.net_target.copy()
        self.yaw = float(d.get("y", 0.0))
        self.pitch = float(d.get("pt", 0.0))
        self.health = float(d.get("h", 100.0))
        self.max_health = float(d.get("mh", 100.0))
        self.alive = bool(d.get("al", 1))
        self.respawn_timer = float(d.get("rt", 0.0))
        self.weapon = int(d.get("w", 0))
        self.ammo = list(d.get("a", [0, 0]))
        self.reserve = list(d.get("r", [0, 0]))
        self.reload_t = float(d.get("rl", 0.0))
        self.shoot_cd = float(d.get("cd", 0.0))
        self.score = int(d.get("sc", 0))
        self.kills = int(d.get("k", 0))
        self.deaths = int(d.get("d", 0))
        self.captures = int(d.get("c", 0))
        self.invuln = float(d.get("iv", 0.0))
        self.carrier_flag = int(d.get("cf", -1))
        self.juggernaut = bool(d.get("jg", 0))
        self.character = str(d.get("ch", "Default") or "Default")[:32]
        self.ping = int(d.get("pi", 0))
        self.voice = bool(d.get("vo", 0))


class Flag:
    def __init__(self, team, base):
        self.team = team
        self.base = np.array(base, dtype=np.float32)
        self.pos = self.base.copy()
        self.state = "home"
        self.carrier = None
        self.drop_timer = 0.0

    def reset(self):
        self.pos = self.base.copy()
        self.state = "home"
        self.carrier = None
        self.drop_timer = 0.0

    def to_net(self):
        return {
            "team": self.team,
            "pos": [round(float(v), 3) for v in self.pos],
            "state": self.state,
            "carrier": self.carrier,
            "dt": round(float(self.drop_timer), 2),
        }

    def from_net(self, d):
        self.pos = vec3(*d["pos"])
        self.state = d.get("state", "home")
        self.carrier = d.get("carrier")
        self.drop_timer = float(d.get("dt", 0.0))


class ControlPoint:
    def __init__(self, name, pos):
        self.name = name
        self.pos = np.array(pos, dtype=np.float32)
        self.owner = -1
        self.progress = 0.0
        self.capturing_team = -1
        self.radius = 2.6

    def reset(self):
        self.owner = -1
        self.progress = 0.0
        self.capturing_team = -1

    def to_net(self):
        return {
            "name": self.name,
            "pos": [float(v) for v in self.pos],
            "owner": self.owner,
            "prog": round(float(self.progress), 3),
            "cap": self.capturing_team,
            "r": self.radius,
        }

    def from_net(self, d):
        self.owner = int(d.get("owner", -1))
        self.progress = float(d.get("prog", 0.0))
        self.capturing_team = int(d.get("cap", -1))


class Pickup:
    def __init__(self, pos, kind):
        self.pos = np.array(pos, dtype=np.float32)
        self.kind = kind
        self.active = True
        self.timer = 0.0

    def reset(self):
        self.active = True
        self.timer = 0.0


def weapon_idx_for(weapon):
    return 0 if weapon["id"] == "pulse" else 1
