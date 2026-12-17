"""Bot decision making for all game modes."""
from __future__ import annotations

import math
import random

import numpy as np

from .config import TEAM_MODES
from .entities import MOVE_SPEED, PLAYER_HEIGHT, PLAYER_RADIUS, WEAPONS, weapon_idx_for
from .math3d import clamp, vec3


class BotBrain:
    def __init__(self, rng: random.Random, diff: dict):
        self.rng = rng
        self.diff = diff
        self.target_pid = None
        self.target_seen = 0.0
        self.reaction = 0.0
        self.goal = np.zeros(3, dtype=np.float32)
        self.has_goal = False
        self.roam_timer = 0.0
        self.strafe_dir = 1.0 if rng.random() < 0.5 else -1.0
        self.strafe_timer = rng.uniform(0.8, 2.0)
        self.jump_cd = rng.uniform(1.0, 4.0)
        self.stuck_timer = 0.0
        self.last_pos = np.zeros(2, dtype=np.float32)
        self.unstick = 0.0
        self.unstick_dir = 0.0
        self.aim_error = (0.0, 0.0)
        self.aim_error_timer = 0.0
        self.aim_yaw = 0.0
        self.aim_pitch = 0.0
        self.aim_init = False

    def reset(self):
        self.target_pid = None
        self.has_goal = False
        self.aim_init = False
        self.reaction = 0.0
        self.unstick = 0.0
        self.stuck_timer = 0.0
        self.roam_timer = 0.0

    def tick(self, p, session, dt: float):
        mode = session.mode
        diff = self.diff
        rng = self.rng
        ctrl = p.ctrl
        ctrl.forward = 0.0
        ctrl.strafe = 0.0
        ctrl.jump = False
        ctrl.shoot = False
        ctrl.reload = False
        ctrl.interact = False
        ctrl.sprint = False
        ctrl.switch_next = False
        ctrl.weapon = -1

        eye = p.eye_pos()
        if not self.aim_init:
            self.aim_yaw = float(p.yaw)
            self.aim_pitch = float(p.pitch)
            self.aim_init = True

        # ----------------------------------------------------------- perception
        enemies = []
        for q in session.players.values():
            if q.pid == p.pid or not q.alive:
                continue
            if session.mode in TEAM_MODES and q.team == p.team:
                continue
            enemies.append(q)
        visible = []
        for q in enemies:
            dx, dz = float(q.pos[0] - p.pos[0]), float(q.pos[2] - p.pos[2])
            dist = math.hypot(dx, dz)
            if dist < 46.0:
                q_eye = q.eye_pos()
                if (session.world.line_of_sight(eye, q_eye, 0.15) or
                        session.world.line_of_sight(eye, (q.pos[0], q.pos[1] + 1.0, q.pos[2]), 0.15)):
                    visible.append((dist, q))
        visible.sort(key=lambda t: t[0])
        target = visible[0][1] if visible else None
        nearest_dist = visible[0][0] if visible else 1e9
        if target is not None:
            if self.target_pid != target.pid:
                ais = max(0.25, float(diff.get("ai_speed", 1.0)))
                self.reaction = max(0.10, 0.60 / max(0.35, diff["ai_reaction"] * ais))
            self.target_pid = target.pid
            self.target_seen = 0.0
        else:
            self.target_seen += dt
            if self.target_seen > 2.2:
                self.target_pid = None

        # nearest enemy for pursuit even without line of sight
        pursuit = None
        best_pd = 52.0
        for q in enemies:
            dx, dz = float(q.pos[0] - p.pos[0]), float(q.pos[2] - p.pos[2])
            d = math.hypot(dx, dz)
            if d < best_pd:
                best_pd = d
                pursuit = q

        # ----------------------------------------------------------- objective
        hold_here = False
        goal = None
        carrying_flag = False
        if mode == "ctf":
            for f in session.flags:
                if f.carrier == p.pid:
                    carrying_flag = True
                    break
        if mode in ("deathmatch", "team_deathmatch"):
            if target is not None:
                goal = target.pos
                hold_here = nearest_dist < 9.5
            elif pursuit is not None:
                goal = pursuit.pos
            else:
                goal = self._roam_goal(p, session, dt)
        elif mode == "juggernaut":
            jug = session.players.get(getattr(session, "juggernaut_pid", None))
            if p.juggernaut or jug is None or not jug.alive or jug.pid == p.pid:
                # The Juggernaut hunts everyone; others fall back to normal FFA
                if target is not None:
                    goal = target.pos
                    hold_here = nearest_dist < 9.5
                elif pursuit is not None:
                    goal = pursuit.pos
                else:
                    goal = self._roam_goal(p, session, dt)
            else:
                # Hunters converge on the Juggernaut, but fight close threats first
                if target is not None and nearest_dist < 12.0:
                    goal = target.pos
                    hold_here = nearest_dist < 8.5
                else:
                    goal = jug.pos
                    if target is not None and target.pid == jug.pid:
                        hold_here = nearest_dist < 9.5
        elif mode == "ctf":
            goal = self._ctf_goal(p, session)
        elif mode == "domination":
            goal = self._dom_goal(p, session)
        elif mode == "onslaught":
            if target is not None:
                goal = target.pos
                hold_here = nearest_dist < 7.5
            elif pursuit is not None:
                goal = pursuit.pos
            else:
                goal = self._roam_goal(p, session, dt)
        if goal is None:
            goal = self._roam_goal(p, session, dt)

        gx, gz = float(goal[0]), float(goal[2])
        dx, dz = gx - float(p.pos[0]), gz - float(p.pos[2])
        gdist = math.hypot(dx, dz)
        if mode in ("ctf", "domination"):
            hold_here = bool(target is not None and mode == "domination" and gdist < 2.8 and nearest_dist < 8.5)
        if gdist > 0.2:
            dirx, dirz = dx / gdist, dz / gdist
        else:
            dirx, dirz = 0.0, 0.0

        moving = True
        if hold_here and target is not None:
            tx, tz = float(target.pos[0] - p.pos[0]), float(target.pos[2] - p.pos[2])
            tl = math.hypot(tx, tz) or 1.0
            perp_x, perp_z = -tz / tl * self.strafe_dir, tx / tl * self.strafe_dir
            keep = 10.0 if mode in ("deathmatch", "team_deathmatch", "juggernaut") else 7.5
            radial = clamp((tl - keep) * 0.14, -0.8, 0.8)
            dirx = perp_x * 0.9 + (tx / tl) * radial
            dirz = perp_z * 0.9 + (tz / tl) * radial
            ln = math.hypot(dirx, dirz) or 1.0
            dirx, dirz = dirx / ln, dirz / ln
            self.strafe_timer -= dt
            if self.strafe_timer <= 0.0:
                self.strafe_timer = rng.uniform(0.9, 2.4)
                if rng.random() < 0.7:
                    self.strafe_dir *= -1.0
        elif gdist <= 0.35:
            moving = False

        # gentle separation from other players
        if moving:
            sep_x = sep_z = 0.0
            for q in session.players.values():
                if q.pid == p.pid or not q.alive:
                    continue
                sx, sz = float(p.pos[0] - q.pos[0]), float(p.pos[2] - q.pos[2])
                sl = math.hypot(sx, sz)
                if 0.05 < sl < 1.45:
                    sep_x += sx / sl * (1.45 - sl)
                    sep_z += sz / sl * (1.45 - sl)
            if abs(sep_x) + abs(sep_z) > 0.01:
                dirx += sep_x * 0.6
                dirz += sep_z * 0.6
                ln = math.hypot(dirx, dirz) or 1.0
                dirx, dirz = dirx / ln, dirz / ln

        if self.unstick > 0.0:
            self.unstick -= dt
            ca, sa = math.cos(self.unstick_dir), math.sin(self.unstick_dir)
            dirx, dirz = dirx * ca - dirz * sa, dirx * sa + dirz * ca

        # obstacle avoidance
        if moving and (abs(dirx) + abs(dirz)) > 0.01:
            px, pz = float(p.pos[0]), float(p.pos[2])
            fy = float(p.pos[1])
            blocked = not session.world.is_free(px + dirx * 1.05, pz + dirz * 1.05,
                                                PLAYER_RADIUS + 0.06, PLAYER_HEIGHT, fy)
            if not blocked:
                blocked = not session.world.is_free(px + dirx * 0.55, pz + dirz * 0.55,
                                                    PLAYER_RADIUS, PLAYER_HEIGHT, fy)
            if blocked:
                base_ang = math.atan2(dirz, dirx)
                found = False
                sign = 1.0 if self.strafe_dir >= 0 else -1.0
                for off in (0.8, -0.8, 1.45, -1.45, 2.2, -2.2, math.pi):
                    ang = base_ang + off * sign
                    nx, nz = math.cos(ang), math.sin(ang)
                    if (session.world.is_free(px + nx * 1.1, pz + nz * 1.1, PLAYER_RADIUS + 0.06, PLAYER_HEIGHT, fy) and
                            session.world.is_free(px + nx * 0.6, pz + nz * 0.6, PLAYER_RADIUS, PLAYER_HEIGHT, fy)):
                        dirx, dirz = nx, nz
                        found = True
                        break
                if not found:
                    moving = False
                    if self.jump_cd <= 0.0 and p.on_ground:
                        ctrl.jump = True
                        self.jump_cd = rng.uniform(1.5, 3.5)
            moved = math.hypot(float(p.pos[0]) - float(self.last_pos[0]),
                               float(p.pos[2]) - float(self.last_pos[1]))
            if moved < 0.015:
                self.stuck_timer += dt
            else:
                self.stuck_timer = max(0.0, self.stuck_timer - dt * 2.5)
            self.last_pos = np.array([p.pos[0], p.pos[2]], dtype=np.float32)
            if self.stuck_timer > 0.55 and self.unstick <= 0.0:
                self.stuck_timer = 0.0
                self.unstick = rng.uniform(0.7, 1.2)
                self.unstick_dir = rng.choice((-1.7, 1.7, 3.0, -3.0))
                if p.on_ground:
                    ctrl.jump = True

        # ----------------------------------------------------------- aiming
        has_aim = False
        want_yaw = self.aim_yaw
        want_pitch = self.aim_pitch
        if target is not None:
            aim_point = np.array([
                target.pos[0],
                target.pos[1] + 1.25 + (0.28 if rng.random() < 0.3 else 0.0),
                target.pos[2],
            ], dtype=np.float32)
            adir = aim_point - eye
            adist = float(np.linalg.norm(adir)) or 1.0
            base_yaw = math.atan2(float(adir[0]), -float(adir[2]))
            base_pitch = math.asin(clamp(float(adir[1]) / adist, -1.0, 1.0))
            self.aim_error_timer -= dt
            if self.aim_error_timer <= 0.0:
                self.aim_error_timer = rng.uniform(0.18, 0.4)
                spread = (1.0 / max(0.35, diff["ai_accuracy"])) * 0.05 * (1.0 + adist / 40.0)
                self.aim_error = (rng.gauss(0.0, spread), rng.gauss(0.0, spread * 0.6))
            want_yaw = base_yaw + self.aim_error[0]
            want_pitch = base_pitch + self.aim_error[1]
            has_aim = True
        elif moving and (abs(dirx) + abs(dirz)) > 0.01:
            want_yaw = math.atan2(dirx, -dirz)
            want_pitch = 0.0
            has_aim = True

        if has_aim:
            dy = (want_yaw - self.aim_yaw + math.pi) % math.tau - math.pi
            dp = want_pitch - self.aim_pitch
            ais = max(0.25, float(diff.get("ai_speed", 1.0)))
            turn = (5.5 + diff["ai_reaction"] * 2.0 * ais) * dt
            self.aim_yaw += clamp(dy, -turn, turn)
            self.aim_pitch = clamp(self.aim_pitch + clamp(dp, -turn, turn), -1.3, 1.3)
        ctrl.yaw = self.aim_yaw
        ctrl.pitch = self.aim_pitch

        # movement relative to the facing that the session will apply this tick
        if moving and (abs(dirx) + abs(dirz)) > 0.01:
            fx, fz = math.sin(self.aim_yaw), -math.cos(self.aim_yaw)
            rx, rz = math.cos(self.aim_yaw), math.sin(self.aim_yaw)
            ctrl.forward = clamp(dirx * fx + dirz * fz, -1.0, 1.0)
            ctrl.strafe = clamp(dirx * rx + dirz * rz, -1.0, 1.0)
            ctrl.sprint = bool(gdist > 10.0 and (target is None or carrying_flag or mode in ("ctf", "domination", "juggernaut", "team_deathmatch")))

        # ----------------------------------------------------------- weapons
        if target is not None and self.reaction > 0.0:
            self.reaction = max(0.0, self.reaction - dt)

        want_weapon = 0
        if target is not None and nearest_dist < 8.5 and (p.ammo[1] > 0 or p.reserve[1] > 0):
            want_weapon = 1
        if p.ammo[want_weapon] == 0 and p.reserve[want_weapon] <= 0:
            other = 1 - want_weapon
            if p.ammo[other] > 0 or p.reserve[other] > 0:
                want_weapon = other
        if want_weapon != p.weapon:
            ctrl.weapon = want_weapon
            ctrl.shoot = False
        else:
            weapon = WEAPONS[p.weapon]
            if target is not None and self.reaction <= 0.0:
                adir = (target.pos + np.array([0.0, 1.2, 0.0], dtype=np.float32)) - eye
                desired = math.atan2(float(adir[0]), -float(adir[2]))
                err = abs((desired - self.aim_yaw + math.pi) % math.tau - math.pi)
                dist_ok = nearest_dist <= float(weapon["range"]) * 0.95
                fire_ready = p.shoot_cd <= 0.0 and p.reload_t <= 0.0 and p.switch_t <= 0.0
                if fire_ready and dist_ok and err < (0.17 if weapon["id"] == "pulse" else 0.26):
                    ctrl.shoot = True
            cur = WEAPONS[p.weapon]
            low = p.ammo[p.weapon] == 0 or (target is None and p.ammo[p.weapon] < max(1, cur["mag"] // 3))
            if low and p.reload_t <= 0.0 and p.switch_t <= 0.0 and p.reserve[p.weapon] > 0:
                ctrl.reload = True

        self.jump_cd = max(0.0, self.jump_cd - dt)

    # -------------------------------------------------------------- goals
    def _roam_goal(self, p, session, dt):
        self.roam_timer -= dt
        if not self.has_goal or self.roam_timer <= 0.0:
            wps = session.world.waypoints
            if wps:
                choice = self.rng.choice(wps)
                self.goal = np.array([choice[0], 0.0, choice[1]], dtype=np.float32)
                self.has_goal = True
            self.roam_timer = self.rng.uniform(3.0, 6.0)
        return self.goal

    def _ctf_goal(self, p, session):
        flags = session.flags
        if len(flags) < 2:
            return self._roam_goal(p, session, 0.1)
        for f in flags:
            if f.carrier == p.pid:
                # carrying the enemy flag: run to our base
                for own in flags:
                    if own.team == p.team:
                        return own.base
        own = next((f for f in flags if f.team == p.team), flags[0])
        enemy = next((f for f in flags if f.team != p.team), flags[1])
        if own.state == "dropped":
            d_own = math.hypot(float(p.pos[0] - own.pos[0]), float(p.pos[2] - own.pos[2]))
            d_enemy = math.hypot(float(p.pos[0] - enemy.pos[0]), float(p.pos[2] - enemy.pos[2]))
            if d_own <= d_enemy + 7.0:
                return own.pos
        if own.state == "carried" and own.carrier:
            carrier = session.players.get(own.carrier)
            if carrier is not None and carrier.alive:
                return carrier.pos
        if enemy.state in ("home", "dropped"):
            return enemy.pos
        if enemy.state == "carried" and enemy.carrier:
            carrier = session.players.get(enemy.carrier)
            if carrier is not None and carrier.alive:
                if carrier.team == p.team:
                    return own.base
                return carrier.pos
        return enemy.base

    def _dom_goal(self, p, session):
        pts = session.points
        if not pts:
            return self._roam_goal(p, session, 0.1)
        best = None
        best_score = -1e9
        for pt in pts:
            d = math.hypot(float(p.pos[0] - pt.pos[0]), float(p.pos[2] - pt.pos[2]))
            if pt.owner != p.team:
                score = 60.0 - d + (8.0 if pt.owner == 1 - p.team else 0.0)
            else:
                score = -25.0 - d * 0.6
            if score > best_score:
                best_score = score
                best = pt
        return best.pos
