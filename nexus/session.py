"""Authoritative renderer-independent match simulation."""
from __future__ import annotations

import copy
import math
import random

import numpy as np

from .ai import BotBrain
from .config import DIFFICULTIES, FFA_MODES, MODE_IDS, PVP_TEAM_MODES, TEAM_MODES, score_target
from .entities import (BOT_NAMES, EYE_HEIGHT, GRAVITY, JUMP_SPEED, MOVE_SPEED,
                       PLAYER_HEIGHT, PLAYER_RADIUS, SPRINT_SPEED, STEP_HEIGHT,
                       TEAM_NAMES, WEAPONS, ControlPoint, Flag, Pickup, Player,
                       PlayerInput)
from .math3d import clamp, normalize, ray_aabb, vec3
from .world import World


def make_match_config(settings: dict) -> dict:
    """Extract the plain-data match configuration from app settings."""
    mode = settings.get("mode", "deathmatch")
    difficulty = settings.get("difficulty", "normal")
    try:
        ctf_target = max(1, min(20, int(settings.get("ctf_target", 3))))
    except (TypeError, ValueError):
        ctf_target = 3
    score_limit = ctf_target if mode == "ctf" else score_target(mode, difficulty)
    return {
        "mode": mode,
        "level": settings.get("level", "neon"),
        "difficulty": difficulty,
        "timed": bool(settings.get("timed", True)),
        "duration": int(settings.get("duration", 5)),
        "ctf_target": ctf_target,
        "bots": int(settings.get("bots", 7)),
        "local_players": int(settings.get("local_players", 1)),
        "max_players": int(settings.get("max_players", 8)),
        "ai_speed": float(settings.get("ai_speed", 0.65)),
        "auto_balance": bool(settings.get("auto_balance", True)),
        "auto_balance_time": int(settings.get("auto_balance_time", 10)),
        "score_limit": score_limit,
    }


class GameSession:
    def __init__(self, config: dict, world: World, local: bool = True, seed=None):
        self.config = config
        self.world = world
        self.local_mode = local
        self.mode = config.get("mode", "deathmatch")
        if self.mode not in MODE_IDS:
            self.mode = "deathmatch"
        self.difficulty = config.get("difficulty", "normal")
        self.diff = DIFFICULTIES.get(self.difficulty, DIFFICULTIES["normal"])
        self.timed = bool(config.get("timed", True))
        self.duration = float(config.get("duration", 5)) * 60.0 if self.timed else 0.0
        self.bot_total = int(config.get("bots", 7))
        try:
            self.ctf_target = max(1, min(20, int(config.get("ctf_target", 3))))
        except (TypeError, ValueError):
            self.ctf_target = 3
        default_target = self.ctf_target if self.mode == "ctf" else score_target(self.mode, self.difficulty)
        self.target = int(config.get("score_limit") or default_target)
        self.local_players = int(config.get("local_players", 1))
        self.max_players = int(config.get("max_players", 8))
        try:
            self.ai_speed = max(0.25, min(1.5, float(config.get("ai_speed", 0.65))))
        except (TypeError, ValueError):
            self.ai_speed = 0.65
        self.auto_balance = bool(config.get("auto_balance", True))
        try:
            self.auto_balance_time = max(3.0, min(60.0, float(config.get("auto_balance_time", 10))))
        except (TypeError, ValueError):
            self.auto_balance_time = 10.0
        self._balance_timer = self.auto_balance_time
        self.team_mode = self.mode in TEAM_MODES
        self.rng = random.Random(seed)
        self.players: dict[str, Player] = {}
        self.flags: list[Flag] = []
        self.points: list[ControlPoint] = []
        self.pickups: list[Pickup] = []
        self.events: list[dict] = []
        self._event_seq = 0
        self.state = "lobby"
        self.elapsed = 0.0
        self.team_scores = {0: 0, 1: 0}
        self.score_accum = 0.0
        self.wave = 0
        self.waves_cleared = 0
        self.wave_timer = 0.0
        self.winner = None
        self.juggernaut_pid = None
        self.tick_count = 0
        self._pid_h = 0
        self._pid_b = 0
        self._name_idx = 0
        self._slot = 0
        self.setup_static_world()

    # ------------------------------------------------------------- setup
    def setup_static_world(self):
        self.flags = []
        if self.mode == "ctf":
            self.flags = [
                Flag(0, self.world.flag_bases["blue"]),
                Flag(1, self.world.flag_bases["red"]),
            ]
        self.points = []
        if self.mode == "domination":
            self.points = [ControlPoint(c["name"], c["pos"]) for c in self.world.control_points]
        self.pickups = [Pickup(spot[:3], spot[3]) for spot in self.world.pickup_spots]

    def _new_pid(self, bot=False):
        if bot:
            self._pid_b += 1
            return f"b{self._pid_b}"
        self._pid_h += 1
        return f"h{self._pid_h}"

    def _next_slot(self):
        s = self._slot
        self._slot += 1
        return s

    def _bot_name(self):
        if self._name_idx < len(BOT_NAMES):
            name = BOT_NAMES[self._name_idx]
        else:
            name = f"{BOT_NAMES[self._name_idx % len(BOT_NAMES)]}{self._name_idx // len(BOT_NAMES) + 1}"
        self._name_idx += 1
        if any(p.name == name for p in self.players.values()):
            name = name + " 2"
        return name

    def _team_for_new_human(self) -> int:
        if self.mode == "onslaught" or self.mode in FFA_MODES:
            return 0
        c0 = sum(1 for p in self.players.values() if not p.is_bot and p.team == 0)
        c1 = sum(1 for p in self.players.values() if not p.is_bot and p.team == 1)
        return 0 if c0 <= c1 else 1

    def add_player(self, name: str, is_bot=False, is_local=False, team=None, pid=None,
                   character="Default"):
        if pid is None:
            pid = self._new_pid(is_bot)
        if team is None:
            team = 0 if is_bot else self._team_for_new_human()
        display_name = (name or "Striker")[:18]
        if is_bot:
            char_name = display_name[:32] or "Default"
        else:
            char_name = (str(character or "Default").strip() or "Default")[:32]
        p = Player(pid, display_name, int(team), is_bot=is_bot,
                   is_local=is_local, slot=self._next_slot(), character=char_name)
        p.team_mode = self.team_mode
        if is_bot:
            p.max_health = 100.0 * float(self.diff["ai_health"])
            p.health = p.max_health
            p.damage_mult = float(self.diff["ai_damage"])
            p.fire_rate_mult = float(self.diff["ai_rate"]) * self.ai_speed
            p.speed_mult = float(self.diff["ai_speed"])
            p.reserve = [999, 999]
            bot_diff = dict(self.diff)
            bot_diff["ai_speed"] = self.ai_speed
            p.brain = BotBrain(self.rng, bot_diff)
        else:
            p.max_health = 100.0
            p.health = 100.0
            p.reserve = [w["reserve"] for w in WEAPONS]
        p.base_max_health = p.max_health
        p.base_damage_mult = p.damage_mult
        p.base_speed_mult = p.speed_mult
        self.players[pid] = p
        self._place_at_spawn(p)
        return p

    def add_local_player(self, name, team=0, character="Default"):
        p = self.add_player(name or "Striker", is_bot=False, is_local=True, team=team,
                            character=character)
        self._reset_player_stats(p)
        self._place_at_spawn(p)
        return p

    def remove_player(self, pid):
        p = self.players.pop(pid, None)
        if p is not None:
            if p.juggernaut:
                p.juggernaut = False
            for f in self.flags:
                if f.carrier == pid:
                    f.state = "dropped"
                    f.carrier = None
                    f.pos = vec3(p.pos[0], 0.0, p.pos[2])
                    f.drop_timer = 15.0
            if self.mode == "juggernaut" and self.juggernaut_pid == pid:
                self.juggernaut_pid = None
                if self.state == "playing":
                    cands = [q for q in self.players.values() if q.alive]
                    if cands:
                        self._promote_juggernaut(self.rng.choice(cands))
        return p

    def _add_bots(self):
        total = max(0, min(15, self.bot_total))
        if self.mode == "onslaught":
            ally_count = max(0, min(4, total // 2))
            for _ in range(ally_count):
                self.add_player(self._bot_name(), is_bot=True, team=0)
            return
        if total <= 0:
            if self.mode in FFA_MODES and len(self.players) < 2:
                self.add_player(self._bot_name(), is_bot=True, team=0)
            return
        for _ in range(total):
            if self.mode in FFA_MODES:
                self.add_player(self._bot_name(), is_bot=True, team=0)
            else:
                c0 = sum(1 for p in self.players.values() if p.team == 0)
                c1 = sum(1 for p in self.players.values() if p.team == 1)
                if c0 < c1:
                    team = 0
                elif c1 < c0:
                    team = 1
                else:
                    team = 1 if self.mode == "ctf" else 0
                self.add_player(self._bot_name(), is_bot=True, team=team)

    def start_match(self, reset_bots=True):
        if reset_bots:
            for pid in [pid for pid, p in self.players.items() if p.is_bot]:
                self.players.pop(pid, None)
            self._name_idx = 0
        self.setup_static_world()
        if self.state == "lobby":
            # humans added while in lobby have no stats yet
            []
        self.juggernaut_pid = None
        for p in self.players.values():
            self._reset_player_stats(p)
        self._add_bots()
        self.state = "playing"
        self.elapsed = 0.0
        self.team_scores = {0: 0, 1: 0}
        self.score_accum = 0.0
        self.wave = 0
        self.waves_cleared = 0
        self.wave_timer = 0.0
        self.winner = None
        self.events = []
        self._event_seq = 0
        for p in self.players.values():
            self._place_at_spawn(p)
            if p.brain:
                p.brain.reset()
        if self.mode == "onslaught":
            self._spawn_wave(1)
        self._balance_timer = self.auto_balance_time
        self.emit("match_start", mode=self.mode)
        if self.mode == "juggernaut" and self.players:
            self._promote_juggernaut(self.rng.choice(list(self.players.values())), initial=True)
        return self

    def return_to_lobby(self):
        """Drop bots and return to a clean pre-match lobby (server rematch flow)."""
        for pid in [pid for pid, p in self.players.items() if p.is_bot]:
            self.players.pop(pid, None)
        self.setup_static_world()
        for p in self.players.values():
            self._reset_player_stats(p)
            self._place_at_spawn(p)
        self.state = "lobby"
        self.elapsed = 0.0
        self.team_scores = {0: 0, 1: 0}
        self.score_accum = 0.0
        self.wave = 0
        self.waves_cleared = 0
        self.wave_timer = 0.0
        self.winner = None
        self.juggernaut_pid = None
        self._balance_timer = self.auto_balance_time
        self.events = []
        self._event_seq = 0

    def _reset_player_stats(self, p: Player):
        p.score = 0
        p.kills = 0
        p.deaths = 0
        p.captures = 0
        p.juggernaut = False
        p.max_health = p.base_max_health
        p.damage_mult = p.base_damage_mult
        p.speed_mult = p.base_speed_mult
        p.health = p.max_health
        p.alive = True
        p.respawn_timer = 0.0
        p.weapon = 0
        p.ammo = [w["mag"] for w in WEAPONS]
        p.reserve = ([999, 999] if p.is_bot else [w["reserve"] for w in WEAPONS])
        p.reload_t = 0.0
        p.shoot_cd = 0.0
        p.switch_t = 0.0
        p.invuln = 0.0
        p.vel[:] = 0.0
        p.prev_shoot = False
        p.carrier_flag = -1
        p.health = p.max_health
        p._net_init = True
        p.ctrl.reset()
        if p.brain:
            p.brain.reset()

    def _place_at_spawn(self, p: Player):
        if self.mode == "onslaught":
            spots = self.world.spawns.get("blue" if p.team == 0 else "red") or self.world.spawns["blue"]
        elif self.mode in PVP_TEAM_MODES:
            spots = self.world.spawns.get("blue" if p.team == 0 else "red") or self.world.spawns["ffa"]
        else:
            spots = self.world.spawns["ffa"]
        if not spots:
            spots = [(0.0, 0.0, 20.0, 0.0)]
        valid = [s for s in spots if self.world.is_free(s[0], s[2], 0.55, PLAYER_HEIGHT)]
        spots = valid or spots
        if self.mode in FFA_MODES:
            enemies = [q for q in self.players.values() if q is not p and q.alive]
            best = None
            best_score = -1e9
            for sp in spots:
                md = 100.0
                for q in enemies:
                    md = min(md, math.hypot(sp[0] - q.pos[0], sp[2] - q.pos[2]))
                score = md + self.rng.random() * 3.0
                if score > best_score:
                    best_score = score
                    best = sp
            sp = best or spots[0]
        else:
            sp = self.rng.choice(spots)
        p.pos = vec3(sp[0], float(sp[1]) if len(sp) > 1 else 0.0, sp[2])
        p.net_target = p.pos.copy()
        p.yaw = float(sp[3]) if len(sp) > 3 else 0.0
        p.pitch = 0.0
        p.vel[:] = 0.0
        p.on_ground = True
        if p.brain:
            p.brain.aim_init = False
            p.brain.has_goal = False

    def _spawn_wave(self, wave: int):
        for pid in [pid for pid, p in self.players.items() if p.is_bot and p.team == 1]:
            self.players.pop(pid, None)
        self.wave = wave
        count = max(2, min(9, 2 + wave + int(self.diff["wave_bonus"])))
        spots = self.world.spawns.get("red") or self.world.spawns["ffa"]
        valid = [s for s in spots if self.world.is_free(s[0], s[2], 0.55, PLAYER_HEIGHT)] or spots
        for _ in range(count):
            bot = self.add_player(self._bot_name(), is_bot=True, team=1)
            sp = self.rng.choice(valid)
            bot.pos = vec3(sp[0], float(sp[1]) if len(sp) > 1 else 0.0, sp[2])
            bot.net_target = bot.pos.copy()
            bot.yaw = float(sp[3]) if len(sp) > 3 else math.pi
            bot.health = bot.max_health
            bot.alive = True
        self.emit("wave", wave=wave, count=count)

    # ------------------------------------------------------------- helpers
    def emit(self, event_type, **data):
        data["kind"] = event_type
        data["seq"] = self._event_seq
        self._event_seq += 1
        self.events.append(data)

    def take_events(self):
        ev = self.events
        self.events = []
        return ev

    def time_left(self):
        if not self.timed or self.duration <= 0:
            return None
        return max(0.0, self.duration - self.elapsed)

    # -------------------------------------------------------------- update
    def update(self, dt: float):
        dt = max(0.0, min(0.05, float(dt)))
        if self.state != "playing":
            return
        self.tick_count += 1
        self.elapsed += dt
        for p in list(self.players.values()):
            if p.is_bot and p.alive and p.brain is not None:
                p.brain.tick(p, self, dt)
        for p in list(self.players.values()):
            if p.alive:
                self._update_player(p, dt)
            else:
                self._update_dead(p, dt)
        if self.mode == "ctf":
            self._update_ctf(dt)
        elif self.mode == "domination":
            self._update_domination(dt)
        elif self.mode == "onslaught":
            self._update_onslaught(dt)
        self._update_pickups(dt)
        self._update_auto_balance(dt)
        self._check_match_end()

    def _update_dead(self, p: Player, dt):
        if p.respawn_timer > 0.0:
            p.respawn_timer -= dt
            if p.respawn_timer <= 0.0:
                if self.mode == "onslaught" and p.team == 1:
                    p.respawn_timer = 0.0
                    return
                self._respawn(p)

    def _respawn(self, p: Player):
        p.alive = True
        p.juggernaut = False
        p.max_health = p.base_max_health
        p.damage_mult = p.base_damage_mult
        p.speed_mult = p.base_speed_mult
        p.health = p.max_health
        p.ammo = [w["mag"] for w in WEAPONS]
        p.reserve = [999, 999] if p.is_bot else [w["reserve"] for w in WEAPONS]
        p.weapon = 0
        p.reload_t = 0.0
        p.shoot_cd = 0.0
        p.switch_t = 0.0
        p.invuln = 2.0
        p.carrier_flag = -1
        p.respawn_timer = 0.0
        p.prev_shoot = False
        self._place_at_spawn(p)
        self.emit("respawn", pid=p.pid, pos=[float(v) for v in p.pos])

    def _update_player(self, p: Player, dt: float):
        ctrl = p.ctrl
        p.yaw = float(ctrl.yaw)
        p.pitch = clamp(float(ctrl.pitch), -1.42, 1.42)
        p.shoot_cd = max(0.0, p.shoot_cd - dt)
        p.switch_t = max(0.0, p.switch_t - dt)
        p.invuln = max(0.0, p.invuln - dt)
        p.muzzle_t = max(0.0, p.muzzle_t - dt)
        p.hit_flash = max(0.0, p.hit_flash - dt * 3.0)
        if p.reload_t > 0.0:
            p.reload_t -= dt
            if p.reload_t <= 0.0:
                p.reload_t = 0.0
                idx = p.weapon
                mag = WEAPONS[idx]["mag"]
                if p.is_bot:
                    p.ammo[idx] = mag
                else:
                    take = min(mag - p.ammo[idx], p.reserve[idx])
                    p.ammo[idx] += take
                    p.reserve[idx] -= take
        req = ctrl.weapon
        if req < 0 and ctrl.switch_next:
            req = (p.weapon + 1) % len(WEAPONS)
        if 0 <= req < len(WEAPONS) and req != p.weapon and p.switch_t <= 0.0:
            p.weapon = req
            p.reload_t = 0.0
            p.switch_t = 0.28
            p.shoot_cd = max(p.shoot_cd, 0.26)
            self.emit("switch", pid=p.pid, weapon=req)
        self._move_player(p, dt)
        if p.ammo[p.weapon] <= 0 and p.reload_t <= 0.0 and p.switch_t <= 0.0:
            other = 1 - p.weapon
            if p.reserve[p.weapon] <= 0 and p.ammo[other] > 0:
                p.weapon = other
                p.switch_t = 0.28
                p.shoot_cd = max(p.shoot_cd, 0.26)
                self.emit("switch", pid=p.pid, weapon=other)
            elif p.reserve[p.weapon] > 0:
                self._start_reload(p)
        if ctrl.reload:
            self._start_reload(p)
        weapon = WEAPONS[p.weapon]
        want_shoot = bool(ctrl.shoot) and (weapon["auto"] or not p.prev_shoot)
        p.prev_shoot = bool(ctrl.shoot)
        if want_shoot and p.shoot_cd <= 0.0 and p.switch_t <= 0.0:
            if p.reload_t <= 0.0:
                if p.ammo[p.weapon] > 0:
                    self._fire_weapon(p, weapon)
                else:
                    self._start_reload(p)
                    if p.ammo[p.weapon] <= 0 and p.ammo[1 - p.weapon] > 0:
                        p.weapon = 1 - p.weapon
                        p.switch_t = 0.28
                        p.shoot_cd = max(p.shoot_cd, 0.26)
                        self.emit("switch", pid=p.pid, weapon=p.weapon)

    def _start_reload(self, p: Player):
        if p.reload_t > 0.0 or p.switch_t > 0.0:
            return
        weapon = WEAPONS[p.weapon]
        if p.ammo[p.weapon] >= weapon["mag"]:
            return
        if not p.is_bot and p.reserve[p.weapon] <= 0:
            return
        p.reload_t = float(weapon["reload"])
        self.emit("reload", pid=p.pid)

    def _move_player(self, p: Player, dt: float):
        ctrl = p.ctrl
        yaw = p.yaw
        fwd = vec3(math.sin(yaw), 0.0, -math.cos(yaw))
        right = vec3(math.cos(yaw), 0.0, math.sin(yaw))
        wish = fwd * float(ctrl.forward) + right * float(ctrl.strafe)
        wl = float(np.linalg.norm(wish))
        if wl > 1.0:
            wish /= wl
        speed = (SPRINT_SPEED if (ctrl.sprint and (ctrl.forward > 0.15 or p.is_bot)) else MOVE_SPEED) * p.speed_mult
        target_vx, target_vz = float(wish[0]) * speed, float(wish[2]) * speed
        accel = 17.0 if p.on_ground else 4.5
        k = min(1.0, accel * dt)
        p.vel[0] += (target_vx - p.vel[0]) * k
        p.vel[2] += (target_vz - p.vel[2]) * k
        if ctrl.jump and p.on_ground:
            p.vel[1] = JUMP_SPEED
            p.on_ground = False
            self.emit("jump", pid=p.pid, pos=[float(v) for v in p.pos])
        self._move_axis(p, 0, float(p.vel[0]) * dt)
        self._move_axis(p, 2, float(p.vel[2]) * dt)
        p.vel[1] -= GRAVITY * dt
        new_y = float(p.pos[1] + p.vel[1] * dt)
        support = self._support_height(p, float(p.pos[0]), float(p.pos[2]), float(p.pos[1]))
        if new_y <= support and p.vel[1] <= 0.0:
            p.pos[1] = support
            p.vel[1] = 0.0
            p.on_ground = True
        else:
            if p.vel[1] > 0.0:
                ceiling = self._ceiling_height(p, float(p.pos[0]), float(p.pos[2]), float(p.pos[1]))
                if ceiling is not None and new_y + PLAYER_HEIGHT > ceiling:
                    new_y = max(float(p.pos[1]), ceiling - PLAYER_HEIGHT)
                    p.vel[1] = 0.0
            p.pos[1] = new_y
            p.on_ground = False
        self.world.clamp_to_arena(p.pos)
        planar_speed = math.hypot(float(p.vel[0]), float(p.vel[2]))
        p.moving = min(1.0, planar_speed / MOVE_SPEED)
        if p.on_ground and planar_speed > 0.4:
            p.walk_phase += dt * (7.0 + planar_speed * 0.6)

    def _blocked_horizontally(self, p: Player, x: float, z: float) -> bool:
        r = PLAYER_RADIUS
        foot_y = float(p.pos[1])
        for b in self.world.solids:
            if b.max[1] <= foot_y + STEP_HEIGHT + 0.01:
                continue
            if b.min[1] >= foot_y + PLAYER_HEIGHT:
                continue
            if x + r > b.min[0] and x - r < b.max[0] and z + r > b.min[2] and z - r < b.max[2]:
                return True
        return False

    def _move_axis(self, p: Player, axis: int, delta: float):
        if abs(delta) < 1e-8:
            return
        nx = float(p.pos[0]) + (delta if axis == 0 else 0.0)
        nz = float(p.pos[2]) + (delta if axis == 2 else 0.0)
        lim = 28.35
        nx = clamp(nx, -lim, lim)
        nz = clamp(nz, -lim, lim)
        if self._blocked_horizontally(p, nx, nz):
            p.vel[axis] = 0.0
            return
        p.pos[0] = nx
        p.pos[2] = nz
        top = self._support_height(p, nx, nz, float(p.pos[1]))
        if top > float(p.pos[1]) + 0.001 and top - float(p.pos[1]) <= STEP_HEIGHT + 0.05:
            p.pos[1] = top
            p.on_ground = True

    def _support_height(self, p: Player, x: float, z: float, ref_y: float) -> float:
        r = PLAYER_RADIUS * 0.92
        best = 0.0
        limit = ref_y + STEP_HEIGHT + 0.06
        for b in self.world.solids:
            top = b.max[1]
            if top > limit or b.min[1] > ref_y + 0.5:
                continue
            if x + r > b.min[0] and x - r < b.max[0] and z + r > b.min[2] and z - r < b.max[2]:
                if top > best:
                    best = top
        return best

    def _ceiling_height(self, p: Player, x: float, z: float, ref_y: float):
        r = PLAYER_RADIUS * 0.92
        best = None
        head = ref_y + PLAYER_HEIGHT
        for b in self.world.solids:
            if head - 0.05 <= b.min[1] <= head + 0.9:
                if x + r > b.min[0] and x - r < b.max[0] and z + r > b.min[2] and z - r < b.max[2]:
                    if best is None or b.min[1] < best:
                        best = b.min[1]
        return best

    # ------------------------------------------------------------ combat
    def _friendly(self, a: Player, b: Player) -> bool:
        if a.pid == b.pid:
            return True
        return self.mode in TEAM_MODES and a.team == b.team

    def _fire_weapon(self, p: Player, weapon: dict):
        p.ammo[p.weapon] -= 1
        p.shoot_cd = 1.0 / max(0.1, weapon["rate"] * p.fire_rate_mult)
        p.muzzle_t = 0.07
        eye = p.eye_pos()
        fwd = p.view_dir()
        right = vec3(math.cos(p.yaw), 0.0, math.sin(p.yaw))
        up = np.cross(right, fwd)
        up = normalize(up) if float(np.linalg.norm(up)) > 1e-5 else vec3(0.0, 1.0, 0.0)
        muzzle = eye + fwd * 0.42 + right * 0.18 - up * 0.12
        self.emit("shot", pid=p.pid, weapon=p.weapon,
                  pos=[float(v) for v in muzzle], dir=[float(v) for v in fwd],
                  origin=[float(v) for v in eye])
        wall_t_full = float(weapon["range"])
        for _ in range(int(weapon["pellets"])):
            spread = float(weapon["spread"])
            ang = self.rng.random() * math.tau
            rad = math.sqrt(self.rng.random()) * spread
            direction = normalize(fwd + right * (math.cos(ang) * rad) + up * (math.sin(ang) * rad))
            wall_t, wall_n, wall_box = self.world.raycast(eye, direction, wall_t_full)
            end_t = wall_t
            hit_player = None
            hit_normal = wall_n
            hit_head = False
            for q in self.players.values():
                if not q.alive or self._friendly(p, q):
                    continue
                bmin = (float(q.pos[0]) - 0.38, float(q.pos[1]), float(q.pos[2]) - 0.38)
                bmax = (float(q.pos[0]) + 0.38, float(q.pos[1]) + PLAYER_HEIGHT, float(q.pos[2]) + 0.38)
                t, n, hit = ray_aabb(eye, direction, bmin, bmax, end_t)
                if hit and t < end_t:
                    end_t = t
                    hit_player = q
                    hit_normal = n
                    hit_point = eye + direction * t
                    hit_head = float(hit_point[1]) > float(q.pos[1]) + 1.42
            end = eye + direction * end_t
            self.emit("tracer", pid=p.pid, weapon=p.weapon,
                      a=[float(v) for v in muzzle], b=[float(v) for v in end],
                      hit=int(hit_player is not None))
            if hit_player is not None:
                dmg = float(weapon["damage"]) * p.damage_mult
                if weapon.get("falloff", 0.0) > 0.0:
                    frac = clamp(end_t / max(1.0, wall_t_full), 0.0, 1.0)
                    dmg *= (1.0 - weapon["falloff"] * frac)
                if hit_head:
                    dmg *= float(weapon["headshot"])
                self.emit("impact", pos=[float(v) for v in end],
                          normal=[float(v) for v in hit_normal], surface="flesh",
                          pid=p.pid, victim=hit_player.pid)
                self._damage(p, hit_player, dmg, hit_head, weapon["id"])
            elif wall_box is not None:
                self.emit("impact", pos=[float(v) for v in end],
                          normal=[float(v) for v in wall_n], surface="wall",
                          pid=p.pid, victim=None)

    def _damage(self, attacker: Player, victim: Player, amount: float, headshot: bool, weapon_id: str):
        if not victim.alive or victim.invuln > 0.0 or self.state != "playing":
            return
        amount = max(0.0, float(amount))
        if amount <= 0.0:
            return
        victim.health -= amount
        victim.hit_flash = 1.0
        victim.last_attacker = attacker.pid
        self.emit("hit", pid=attacker.pid, victim=victim.pid, damage=round(amount, 1),
                  headshot=bool(headshot))
        self.emit("hurt", pid=victim.pid, attacker=attacker.pid, damage=round(amount, 1),
                  pos=[float(v) for v in victim.pos])
        if victim.health <= 0.0:
            victim.health = 0.0
            self._kill(attacker, victim, headshot, weapon_id)

    def _kill(self, attacker: Player, victim: Player, headshot: bool, weapon_id: str):
        victim.alive = False
        victim.deaths += 1
        victim.respawn_timer = 3.2
        victim.prev_shoot = False
        victim.carrier_flag = -1
        for f in self.flags:
            if f.carrier == victim.pid:
                f.state = "dropped"
                f.carrier = None
                f.pos = vec3(victim.pos[0], 0.0, victim.pos[2])
                f.drop_timer = 15.0
                self.emit("flag", action="dropped", team=f.team, pos=[float(v) for v in f.pos])
        jugg_kill = bool(self.mode == "juggernaut" and victim.juggernaut)
        was_jugg = bool(attacker.juggernaut)
        attacker.kills += 1
        attacker.score += 1
        if self.mode == "juggernaut":
            if jugg_kill:
                attacker.score += 2
            elif was_jugg:
                attacker.score += 1
        elif self.mode == "team_deathmatch":
            self.team_scores[attacker.team] = self.team_scores.get(attacker.team, 0) + 1
        self.emit("kill", killer=attacker.pid, victim=victim.pid,
                  killer_name=attacker.name, victim_name=victim.name,
                  weapon=weapon_id, headshot=bool(headshot),
                  juggernaut_kill=jugg_kill,
                  killer_team=attacker.team, victim_team=victim.team,
                  pos=[float(v) for v in victim.pos])
        if self.mode == "onslaught" and victim.is_bot and victim.team == 1:
            victim.respawn_timer = 0.0
            victim.brain = None
        if jugg_kill:
            self._promote_juggernaut(attacker)
        self._check_match_end()

    def _promote_juggernaut(self, new_player: Player, initial: bool = False):
        if self.mode != "juggernaut" or new_player is None:
            return
        old = self.players.get(self.juggernaut_pid) if self.juggernaut_pid else None
        if old is not None and old is not new_player:
            old.juggernaut = False
            old.max_health = old.base_max_health
            old.damage_mult = old.base_damage_mult
            old.speed_mult = old.base_speed_mult
            old.health = min(old.health, old.max_health)
        self.juggernaut_pid = new_player.pid
        new_player.juggernaut = True
        new_player.max_health = new_player.base_max_health * 1.8
        new_player.damage_mult = new_player.base_damage_mult * 1.25
        new_player.speed_mult = new_player.base_speed_mult * 1.08
        new_player.health = new_player.max_health
        new_player.invuln = max(new_player.invuln, 0.8)
        self.emit("juggernaut", pid=new_player.pid, name=new_player.name,
                  initial=bool(initial), pos=[float(v) for v in new_player.pos])

    # --------------------------------------------------------------- modes
    def _near(self, p: Player, pos, radius: float) -> bool:
        dx = float(p.pos[0] - pos[0])
        dz = float(p.pos[2] - pos[2])
        dy = float(p.pos[1] - pos[1])
        return dx * dx + dz * dz <= radius * radius and abs(dy) < 2.6

    def _own_base(self, team: int):
        return self.world.flag_bases["blue" if team == 0 else "red"]

    def _update_ctf(self, dt: float):
        for idx, f in enumerate(self.flags):
            if f.state == "home":
                for p in self.players.values():
                    if not p.alive or p.team == f.team:
                        continue
                    if self._near(p, f.pos, 1.5):
                        if any(ff.carrier == p.pid for ff in self.flags):
                            continue
                        f.state = "carried"
                        f.carrier = p.pid
                        p.carrier_flag = idx
                        self.emit("flag", action="taken", team=f.team, pid=p.pid, name=p.name,
                                  pos=[float(v) for v in f.pos])
                        break
            elif f.state == "carried":
                carrier = self.players.get(f.carrier)
                if carrier is None or not carrier.alive:
                    f.state = "dropped"
                    f.carrier = None
                    if carrier is not None:
                        f.pos = vec3(carrier.pos[0], 0.0, carrier.pos[2])
                        carrier.carrier_flag = -1
                    f.drop_timer = 15.0
                    self.emit("flag", action="dropped", team=f.team, pos=[float(v) for v in f.pos])
                    continue
                f.pos = vec3(carrier.pos[0], carrier.pos[1] + 2.35, carrier.pos[2])
                f.drop_timer = 0.0
                carrier.carrier_flag = idx
                own_flag = self.flags[carrier.team] if carrier.team in (0, 1) else None
                at_home = self._near(carrier, self._own_base(carrier.team), 2.3)
                if at_home and own_flag is not None and own_flag.state != "carried" and own_flag is not f:
                    carrier.captures += 1
                    carrier.score += 3
                    self.team_scores[carrier.team] = self.team_scores.get(carrier.team, 0) + 1
                    self.emit("flag", action="captured", team=f.team, pid=carrier.pid,
                              name=carrier.name, scoring_team=carrier.team,
                              pos=[float(v) for v in self._own_base(carrier.team)])
                    carrier.carrier_flag = -1
                    f.reset()
                    self._check_match_end()
                    if self.state != "playing":
                        return
            elif f.state == "dropped":
                f.drop_timer -= dt
                if f.drop_timer <= 0.0:
                    f.reset()
                    self.emit("flag", action="returned", team=f.team, pos=[float(v) for v in f.base])
                    continue
                for p in self.players.values():
                    if not p.alive or self.state != "playing":
                        continue
                    if self._near(p, f.pos, 1.7):
                        if p.team == f.team:
                            f.reset()
                            self.emit("flag", action="returned", team=f.team, pid=p.pid,
                                      name=p.name, pos=[float(v) for v in f.base])
                        else:
                            if any(ff.carrier == p.pid for ff in self.flags):
                                continue
                            f.state = "carried"
                            f.carrier = p.pid
                            f.drop_timer = 0.0
                            p.carrier_flag = idx
                            self.emit("flag", action="taken", team=f.team, pid=p.pid,
                                      name=p.name, pos=[float(v) for v in f.pos])
                        break

    def _update_domination(self, dt: float):
        for pt in self.points:
            counts = {0: 0, 1: 0}
            for p in self.players.values():
                if p.alive and p.team in (0, 1) and self._near(p, pt.pos, pt.radius):
                    counts[p.team] += 1
            if counts[0] > 0 and counts[1] > 0:
                pt.progress = max(0.0, pt.progress - dt * 0.15)
                continue
            present = 0 if counts[0] > 0 else 1 if counts[1] > 0 else -1
            if present == -1:
                pt.progress = max(0.0, pt.progress - dt * 0.35)
                if pt.progress <= 0.0:
                    pt.capturing_team = -1
                continue
            if pt.owner == present:
                pt.progress = max(0.0, pt.progress - dt * 0.6)
                continue
            if pt.capturing_team != present:
                pt.capturing_team = present
                pt.progress = 0.0
            pt.progress += dt / 3.0
            if pt.progress >= 1.0:
                pt.owner = present
                pt.progress = 0.0
                pt.capturing_team = -1
                credit = None
                best_d = 1e9
                for p in self.players.values():
                    if p.alive and p.team == present and self._near(p, pt.pos, pt.radius + 0.4):
                        d = float(np.linalg.norm(p.pos - pt.pos))
                        if d < best_d:
                            best_d = d
                            credit = p
                if credit is not None:
                    credit.score += 2
                    credit.captures += 1
                self.emit("point", action="captured", index=self.points.index(pt),
                          name=pt.name, owner=present, pid=credit.pid if credit else None,
                          player_name=credit.name if credit else "")
        self.score_accum += dt
        guard = 0
        while self.score_accum >= 1.0 and guard < 4:
            guard += 1
            self.score_accum -= 1.0
            for pt in self.points:
                if pt.owner in (0, 1):
                    self.team_scores[pt.owner] += 1
            self._check_match_end()
            if self.state != "playing":
                break

    def _update_onslaught(self, dt: float):
        if self.wave_timer > 0.0:
            self.wave_timer -= dt
            if self.wave_timer <= 0.0:
                self._spawn_wave(self.wave + 1)
            return
        enemies_alive = [p for p in self.players.values() if p.team == 1 and p.alive]
        if not enemies_alive and self.wave >= 1:
            self.waves_cleared += 1
            self.team_scores[0] = self.waves_cleared
            self.emit("wave_clear", wave=self.wave, cleared=self.waves_cleared)
            if self.waves_cleared >= self.target:
                self._end("team", team=0, name="Allies")
                return
            self.wave_timer = 3.5

    def _update_pickups(self, dt: float):
        for pk in self.pickups:
            if not pk.active:
                pk.timer -= dt
                if pk.timer <= 0.0:
                    pk.active = True
                continue
            for p in self.players.values():
                if not p.alive or not self._near(p, pk.pos, 1.35):
                    continue
                took = False
                if pk.kind == "health":
                    if p.health < p.max_health - 0.5:
                        p.health = min(p.max_health, p.health + 35.0)
                        took = True
                elif pk.kind == "ammo":
                    if p.is_bot:
                        took = any(p.ammo[i] < WEAPONS[i]["mag"] for i in range(len(WEAPONS)))
                    else:
                        took = any(p.ammo[i] < WEAPONS[i]["mag"] or p.reserve[i] < WEAPONS[i]["max_reserve"]
                                   for i in range(len(WEAPONS)))
                    if took:
                        if p.is_bot:
                            p.ammo = [w["mag"] for w in WEAPONS]
                        else:
                            for i, w in enumerate(WEAPONS):
                                p.ammo[i] = w["mag"]
                                p.reserve[i] = min(w["max_reserve"], p.reserve[i] + (w["reserve"] // 2 + 6))
                if took:
                    pk.active = False
                    pk.timer = 16.0
                    self.emit("pickup", pid=p.pid, kind=pk.kind, pos=[float(v) for v in pk.pos])
                    break

    # -------------------------------------------------- teams & auto balance
    def _drop_carried_flags(self, p: Player):
        for f in self.flags:
            if f.carrier == p.pid:
                f.state = "dropped"
                f.carrier = None
                f.pos = vec3(p.pos[0], 0.0, p.pos[2])
                f.drop_timer = 15.0
                p.carrier_flag = -1
                self.emit("flag", action="dropped", team=f.team, pos=[float(v) for v in f.pos])

    def switch_player_team(self, pid: str, announce: bool = True) -> bool:
        """Move a player to the other team and respawn them at its base."""
        if self.mode not in PVP_TEAM_MODES:
            return False
        p = self.players.get(pid)
        if p is None:
            return False
        old_team = p.team if p.team in (0, 1) else 0
        new_team = 1 - old_team
        self._drop_carried_flags(p)
        p.team = new_team
        p.team_mode = True
        if p.alive:
            p.max_health = p.base_max_health
            p.damage_mult = p.base_damage_mult
            p.speed_mult = p.base_speed_mult
            p.health = p.max_health
            p.ammo = [w["mag"] for w in WEAPONS]
            p.reserve = [999, 999] if p.is_bot else [w["reserve"] for w in WEAPONS]
            p.weapon = 0
            p.reload_t = 0.0
            p.shoot_cd = 0.0
            p.switch_t = 0.0
            p.prev_shoot = False
            p.invuln = max(p.invuln, 2.0)
            self._place_at_spawn(p)
            if p.brain is not None:
                p.brain.reset()
            self.emit("respawn", pid=p.pid, pos=[float(v) for v in p.pos])
        else:
            p.carrier_flag = -1
        if announce:
            self.emit("switch_team", pid=p.pid, name=p.name, team=new_team, old_team=old_team,
                      pos=[float(v) for v in p.pos])
        return True

    def _auto_balance(self):
        if self.mode not in PVP_TEAM_MODES:
            return
        moved = []
        moved_pids = []
        for _ in range(16):
            t0 = [p for p in self.players.values() if p.team == 0]
            t1 = [p for p in self.players.values() if p.team == 1]
            if abs(len(t0) - len(t1)) <= 1:
                break
            big = t0 if len(t0) > len(t1) else t1
            bots = [p for p in big if p.is_bot]
            if bots:
                cands = sorted(bots, key=lambda p: (p.carrier_flag >= 0, p.score, p.slot))
                chosen = cands[0]
            else:
                humans = list(big)
                if not humans:
                    break
                chosen = max(humans, key=lambda p: p.slot)
            if not self.switch_player_team(chosen.pid, announce=False):
                break
            moved.append(chosen.name)
            moved_pids.append(chosen.pid)
        if moved:
            counts = [sum(1 for p in self.players.values() if p.team == t) for t in (0, 1)]
            self.emit("auto_balance", moved=moved, moved_pids=moved_pids, teams=counts)

    def _update_auto_balance(self, dt: float):
        if self.mode not in PVP_TEAM_MODES or not self.auto_balance or self.auto_balance_time <= 0.0:
            return
        self._balance_timer -= dt
        guard = 0
        while self._balance_timer <= 0.0 and guard < 4:
            guard += 1
            self._balance_timer += self.auto_balance_time
            self._auto_balance()

    # ---------------------------------------------------------- match end
    def _leaders(self):
        if self.mode == "juggernaut":
            return sorted(self.players.values(), key=lambda p: (p.score, p.kills, -p.deaths), reverse=True)
        return sorted(self.players.values(), key=lambda p: (p.kills, p.score, -p.deaths), reverse=True)

    def _end(self, kind: str, team=None, pid=None, name=""):
        if self.state == "ended":
            return
        self.state = "ended"
        self.winner = {"kind": kind, "team": team, "pid": pid, "name": name}
        self.emit("match_end", winner=copy.deepcopy(self.winner))

    def _check_match_end(self):
        if self.state != "playing":
            return
        mode = self.mode
        if mode == "deathmatch":
            top = None
            for p in self.players.values():
                if top is None or (p.kills, p.score, -p.deaths) > (top.kills, top.score, -top.deaths):
                    top = p
            if top is not None and top.kills >= self.target:
                self._end("player", pid=top.pid, name=top.name)
                return
        elif mode == "juggernaut":
            top = None
            for p in self.players.values():
                if top is None or (p.score, p.kills, -p.deaths) > (top.score, top.kills, -top.deaths):
                    top = p
            if top is not None and top.score >= self.target:
                self._end("player", pid=top.pid, name=top.name)
                return
        elif mode in ("ctf", "domination", "team_deathmatch"):
            for team in (0, 1):
                if self.team_scores.get(team, 0) >= self.target:
                    self._end("team", team=team, name=TEAM_NAMES[team])
                    return
        elif mode == "onslaught":
            if self.waves_cleared >= self.target:
                self._end("team", team=0, name="Allies")
                return
        if self.timed and self.duration > 0 and self.elapsed >= self.duration:
            self._end_on_time()

    def _end_on_time(self):
        mode = self.mode
        if mode in FFA_MODES:
            ranked = self._leaders()
            if not ranked:
                self._end("draw", name="Draw")
                return
            if mode == "juggernaut":
                tied = len(ranked) > 1 and (ranked[0].score, ranked[0].kills) == (ranked[1].score, ranked[1].kills)
            else:
                tied = len(ranked) > 1 and (ranked[0].kills, ranked[0].score) == (ranked[1].kills, ranked[1].score)
            if tied:
                self._end("draw", name="Draw")
            else:
                top = ranked[0]
                self._end("player", pid=top.pid, name=top.name)
        elif mode in ("ctf", "domination", "team_deathmatch"):
            s0, s1 = self.team_scores.get(0, 0), self.team_scores.get(1, 0)
            if s0 == s1:
                self._end("draw", name="Draw")
            else:
                team = 0 if s0 > s1 else 1
                self._end("team", team=team, name=TEAM_NAMES[team])
        else:
            self._end("team", team=1, name="Hostiles")

    def results(self):
        ranked = self._leaders() if self.mode in FFA_MODES else sorted(
            self.players.values(), key=lambda p: (p.team, -p.kills, -p.score, p.deaths))
        stats = []
        for p in ranked:
            stats.append({
                "pid": p.pid, "name": p.name, "team": p.team, "is_bot": p.is_bot,
                "kills": p.kills, "deaths": p.deaths, "score": p.score,
                "captures": p.captures, "color": p.color(),
            })
        winner = self.winner or {"kind": "draw", "team": None, "pid": None, "name": "Draw"}
        return {
            "mode": self.mode, "winner": winner, "team_scores": dict(self.team_scores),
            "stats": stats, "target": self.target, "waves": self.waves_cleared,
            "elapsed": self.elapsed, "timed": self.timed,
        }

    # ------------------------------------------------------------ snapshot
    def snapshot(self, include_events=True):
        data = {
            "state": self.state,
            "tick": self.tick_count,
            "elapsed": round(self.elapsed, 3),
            "mode": self.mode,
            "team_scores": {str(k): v for k, v in self.team_scores.items()},
            "target": self.target,
            "wave": self.wave,
            "waves_cleared": self.waves_cleared,
            "wave_timer": round(self.wave_timer, 2),
            "winner": self.winner,
            "juggernaut": self.juggernaut_pid,
            "players": [p.to_net() for p in self.players.values()],
            "flags": [f.to_net() for f in self.flags],
            "points": [pt.to_net() for pt in self.points],
            "pickups": [{"a": int(pk.active), "t": round(pk.timer, 1)} for pk in self.pickups],
        }
        if include_events:
            data["events"] = self.events
        return data

    def load_snapshot(self, data: dict, local_ids=()):
        self.state = data.get("state", self.state)
        self.elapsed = float(data.get("elapsed", self.elapsed))
        self.tick_count = int(data.get("tick", self.tick_count))
        ts = data.get("team_scores", {})
        self.team_scores = {int(k): int(v) for k, v in ts.items()}
        self.target = int(data.get("target", self.target))
        self.wave = int(data.get("wave", self.wave))
        self.waves_cleared = int(data.get("waves_cleared", self.waves_cleared))
        self.wave_timer = float(data.get("wave_timer", self.wave_timer))
        self.winner = data.get("winner", self.winner)
        self.juggernaut_pid = data.get("juggernaut", self.juggernaut_pid)
        seen = set()
        for pd in data.get("players", []):
            pid = pd["id"]
            seen.add(pid)
            p = self.players.get(pid)
            if p is None:
                p = Player(pid, pd.get("n", "Player"), int(pd.get("t", 0)),
                           is_bot=bool(pd.get("b", False)), is_local=pid in local_ids,
                           slot=int(pd.get("s", 0)))
                p._net_init = False
                p.team_mode = self.team_mode
                self.players[pid] = p
            if pid in local_ids:
                p.is_local = True
            p.from_net(pd)
        for pid in list(self.players.keys()):
            if pid not in seen:
                self.players.pop(pid, None)
        for i, fd in enumerate(data.get("flags", [])):
            if i < len(self.flags):
                self.flags[i].from_net(fd)
        for i, cd in enumerate(data.get("points", [])):
            if i < len(self.points):
                self.points[i].from_net(cd)
        for i, pkd in enumerate(data.get("pickups", [])):
            if i < len(self.pickups):
                self.pickups[i].active = bool(pkd.get("a", 1))
                self.pickups[i].timer = float(pkd.get("t", 0.0))

    def interpolate_remote(self, dt: float):
        a = min(1.0, dt * 18.0)
        for p in self.players.values():
            p.pos += (p.net_target - p.pos) * a
