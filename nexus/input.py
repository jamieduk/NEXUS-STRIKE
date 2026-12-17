"""Keyboard, mouse and controller input handling with remappable bindings."""
from __future__ import annotations

import math
import time

import pygame

from .entities import PlayerInput
from .math3d import clamp

MOUSE_SENS = 0.0022


class InputManager:
    def __init__(self, settings: dict):
        self.settings = settings
        self.joysticks = []
        self.prev_down: set[str] = set()
        self.edges: set[str] = set()
        self.down: set[str] = set()
        self.mouse_captured = False
        self.look = {0: [0.0, 0.0], 1: [0.0, 0.0]}  # yaw, pitch
        self.nav_events: list[str] = []
        self._hat_prev: dict[int, tuple[int, int]] = {}
        self._stick_nav_t = 0.0
        self._stick_held = {"x": 0, "y": 0}
        self._keys_down: set[int] = set()
        self._mouse_down: set[int] = set()
        self._joy_down: set[int] = set()
        self._event_edges: set[str] = set()
        self.pad_maps: dict[int, dict | None] = {}
        self._force_recalibrate = False
        self._need_calibrate = False
        self._calibrate_at = 0.0
        self._cal_prev: dict[int, tuple] = {}
        self._refresh_joysticks()

    def on_event(self, event):
        """Track held keys / mouse buttons / pad buttons from SDL events."""
        t = event.type
        if t == pygame.KEYDOWN:
            code = int(event.key)
            if code not in self._keys_down:
                self._event_edges.add(f"k:{code}")
            self._keys_down.add(code)
        elif t == pygame.KEYUP:
            self._keys_down.discard(int(event.key))
        elif t == pygame.MOUSEBUTTONDOWN:
            if 1 <= event.button <= 5:
                idx = int(event.button - 1)
                if idx not in self._mouse_down:
                    self._event_edges.add(f"m:{idx}")
                self._mouse_down.add(idx)
        elif t == pygame.MOUSEBUTTONUP:
            if 1 <= event.button <= 5:
                self._mouse_down.discard(int(event.button - 1))
        elif t == pygame.JOYBUTTONDOWN:
            b = int(event.button)
            if b not in self._joy_down:
                self._event_edges.add(f"j:{b}")
            self._joy_down.add(b)
        elif t == pygame.JOYBUTTONUP:
            self._joy_down.discard(int(event.button))
        elif t == getattr(pygame, "WINDOWFOCUSLOST", -1):
            self._keys_down.clear()
            self._mouse_down.clear()
            self._joy_down.clear()
        elif t == getattr(pygame, "JOYDEVICEREMOVED", -1):
            self._joy_down.clear()
            self._force_recalibrate = True
        elif t == getattr(pygame, "JOYDEVICEADDED", -1):
            self._joy_down.clear()

    # ---------------------------------------------------------------- setup
    def _refresh_joysticks(self):
        try:
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            count = pygame.joystick.get_count()
        except Exception:
            count = 0
        if count != len(self.joysticks) or self._force_recalibrate:
            self._force_recalibrate = False
            self.joysticks = []
            self.pad_maps = {}
            for i in range(count):
                try:
                    j = pygame.joystick.Joystick(i)
                    j.init()
                    self.joysticks.append(j)
                except Exception:
                    pass
            if self.joysticks:
                # Some pads emit transitional axis values right after init.
                # Wait for them to settle (and ignore analog axes meanwhile)
                # before detecting trigger/stick axis layout from resting data.
                self.pad_maps = {i: None for i in range(len(self.joysticks))}
                self._calibrate_at = time.monotonic() + 0.9
                self._need_calibrate = True
                self._cal_prev = {}
            else:
                self.pad_maps = {}
                self._need_calibrate = False
        elif self._need_calibrate and time.monotonic() >= self._calibrate_at:
            try:
                pygame.event.pump()
            except Exception:
                pass
            stable = True
            for i, j in enumerate(self.joysticks):
                try:
                    cur = tuple(round(float(j.get_axis(a)), 2) for a in range(j.get_numaxes()))
                except Exception:
                    cur = (0.0, 0.0)
                prev = self._cal_prev.get(i)
                if prev is None or len(prev) != len(cur) or any(abs(a - b) > 0.35 for a, b in zip(cur, prev)):
                    stable = False
                self._cal_prev[i] = cur
            if stable:
                self._need_calibrate = False
                for i, j in enumerate(self.joysticks):
                    self.pad_maps[i] = self._calibrate_joystick(j)
            else:
                self._calibrate_at = time.monotonic() + 0.15
        return self.joysticks

    @staticmethod
    def _calibrate_joystick(joy) -> dict:
        """Work out stick/trigger axis layout from resting axis values.

        Some controllers/drivers report triggers at rest as -1 and reorder raw
        axes (for example axes 2 and 5 are triggers, while the right stick is
        on axes 3 and 4).  Detection is based on which axes sit near -1 at rest.
        """
        try:
            n = joy.get_numaxes()
            rest = [joy.get_axis(i) for i in range(n)]
        except Exception:
            n, rest = 0, []
        mapping = {"left": (0, 1), "right": (2, 3) if n >= 4 else None,
                   "trig_l": None, "trig_r": None}
        if n >= 6:
            # triggers sit at an extreme (often -1, sometimes +1/0) at rest;
            # sticks rest near the centre.  Treat extreme axes 2.. as triggers.
            extreme = [i for i, v in enumerate(rest) if abs(v) > 0.72 and i not in (0, 1)]
            if len(extreme) >= 2:
                trig = extreme[:2]
                sticks = [i for i in range(n) if i not in trig]
                mapping["trig_l"] = trig[0]
                mapping["trig_r"] = trig[1]
                if len(sticks) >= 4:
                    mapping["left"] = (sticks[0], sticks[1])
                    mapping["right"] = (sticks[2], sticks[3])
            else:
                mapping["trig_l"] = 4
                mapping["trig_r"] = 5
        elif n >= 5:
            mapping["trig_l"] = 4
            mapping["trig_r"] = 4
        elif n >= 4:
            pass
        elif n >= 2:
            mapping["right"] = None
        return mapping

    def controller_count(self) -> int:
        return len(self._refresh_joysticks())

    def controller_names(self) -> list[str]:
        return [j.get_name() for j in self._refresh_joysticks()]

    def set_mouse_capture(self, captured: bool):
        captured = bool(captured)
        if captured == self.mouse_captured:
            return
        self.mouse_captured = captured
        try:
            pygame.event.set_grab(captured)
            pygame.mouse.set_visible(not captured)
            if captured:
                pygame.mouse.get_rel()
        except Exception:
            pass

    def reset_aim(self, player_index: int, yaw: float, pitch: float):
        if player_index in self.look:
            self.look[player_index][0] = float(yaw)
            self.look[player_index][1] = float(pitch)

    # ---------------------------------------------------------------- polling
    def poll(self, dt: float, events=(), local_count: int = 1) -> list[PlayerInput]:
        """Read devices and return one PlayerInput for each local player.

        Player 1 uses keyboard + mouse (and controller 1 when playing solo).
        In split-screen Player 2 uses the first controller.
        """
        self._refresh_joysticks()
        down: set[str] = set()
        for code in self._keys_down:
            down.add(f"k:{code}")
        for idx in self._mouse_down:
            down.add(f"m:{idx}")
        for b in self._joy_down:
            down.add(f"j:{b}")
        self.down = down
        self.edges = (down - self.prev_down) | self._event_edges
        self._event_edges.clear()
        self.prev_down = set(down)
        self._build_nav(dt)

        bindings = self.settings.get("bindings", {})
        inputs = []
        if local_count >= 2:
            inputs.append(self._build_player_input(0, bindings, dt, pad_index=None, mouse=True))
            inputs.append(self._build_player_input(1, bindings, dt, pad_index=0, mouse=False))
        else:
            inputs.append(self._build_player_input(0, bindings, dt, pad_index=0, mouse=True))
        return inputs

    def _build_nav(self, dt: float):
        nav = []
        # controller buttons A / B
        if "j:0" in self.edges:
            nav.append("confirm")
        if "j:1" in self.edges:
            nav.append("back")
        if "j:7" in self.edges:
            nav.append("start")
        for jidx, joy in enumerate(self.joysticks[:1]):
            try:
                numhats = joy.get_numhats()
            except Exception:
                numhats = 0
            if numhats > 0:
                try:
                    hx, hy = joy.get_hat(0)
                except Exception:
                    hx, hy = 0, 0
                prev = self._hat_prev.get(jidx, (0, 0))
                if (hx, hy) != prev:
                    self._hat_prev[jidx] = (hx, hy)
                    if hx < 0:
                        nav.append("left")
                    elif hx > 0:
                        nav.append("right")
                    if hy > 0:
                        nav.append("up")
                    elif hy < 0:
                        nav.append("down")
            # left stick digital navigation with repeat (only once axes settle)
            stick_ready = (not self._need_calibrate) and self.pad_maps.get(0) is not None
            ax = ay = 0.0
            if stick_ready:
                try:
                    pm = self.pad_maps.get(jidx) or {"left": (0, 1)}
                    la, lb = pm.get("left", (0, 1))
                    ax = joy.get_axis(la) if joy.get_numaxes() > la else 0.0
                    ay = joy.get_axis(lb) if joy.get_numaxes() > lb else 0.0
                except Exception:
                    ax, ay = 0.0, 0.0
            sx = "left" if ax < -0.65 else "right" if ax > 0.65 else None
            sy = "up" if ay < -0.65 else "down" if ay > 0.65 else None
            now = pygame.time.get_ticks() / 1000.0
            cur = {"x": 0 if sx is None else (1 if sx == "right" else -1),
                   "y": 0 if sy is None else (1 if sy == "down" else -1)}
            for axis_key, direction in (("x", sx), ("y", sy)):
                if direction and cur[axis_key] != self._stick_held.get(axis_key, 0):
                    nav.append(direction)
                    self._stick_held[axis_key] = cur[axis_key]
                elif not direction:
                    self._stick_held[axis_key] = 0
            if (sx or sy) and now - self._stick_nav_t > 0.30:
                self._stick_nav_t = now
                if sx:
                    nav.append(sx)
                if sy:
                    nav.append(sy)
        self.nav_events = nav

    def take_nav(self) -> list[str]:
        events = self.nav_events
        self.nav_events = []
        return events

    def clear_edges(self):
        """Drop pending press edges (used after capturing a rebind key)."""
        self.edges.clear()
        self._event_edges.clear()
        self.nav_events = []
        self.prev_down = set(self.down)

    def _token_down(self, token: str) -> bool:
        return token in self.down

    def _held(self, action: str, bindings: dict, pad_index) -> bool:
        bind = bindings.get(action)
        if not bind:
            return False
        for tok in bind.get("kb", []):
            if tok in self.down:
                return True
        pad_tok = bind.get("pad")
        if pad_tok and pad_index is not None:
            # pad tokens are not tied to a physical device id in the binding;
            # whichever controller is assigned to this player supplies them.
            if pad_tok in self.down:
                return True
        return False

    def _edge(self, action: str, bindings: dict, pad_index) -> bool:
        bind = bindings.get(action)
        if not bind:
            return False
        for tok in bind.get("kb", []):
            if tok in self.edges:
                return True
        pad_tok = bind.get("pad")
        if pad_tok and pad_index is not None and pad_tok in self.edges:
            return True
        return False

    def _build_player_input(self, index: int, bindings: dict, dt: float,
                            pad_index, mouse: bool) -> PlayerInput:
        inp = PlayerInput()
        s = self.settings
        yaw, pitch = self.look.get(index, [0.0, 0.0])
        # movement from keyboard/mouse player tokens (only player 0 binds KB)
        kb_active = (index == 0)
        fwd = 0.0
        strafe = 0.0
        shoot = False
        jump = False
        reload_ = False
        sprint = False
        interact = False
        switch_next = False
        weapon_choice = -1

        if kb_active:
            if self._held("forward", bindings, None):
                fwd += 1.0
            if self._held("back", bindings, None):
                fwd -= 1.0
            if self._held("right", bindings, None):
                strafe += 1.0
            if self._held("left", bindings, None):
                strafe -= 1.0
            shoot = self._held("shoot", bindings, None)
            jump = self._held("jump", bindings, None)
            reload_ = self._held("reload", bindings, None)
            sprint = self._held("sprint", bindings, None)
            interact = self._held("interact", bindings, None)
            switch_next = self._edge("weapon_next", bindings, None)
            if self._edge("weapon1", bindings, None):
                weapon_choice = 0
            if self._edge("weapon2", bindings, None):
                weapon_choice = 1

        # controller
        if pad_index is not None and pad_index < len(self.joysticks):
            joy = self.joysticks[pad_index]
            if self._held("shoot", bindings, pad_index):
                shoot = True
            if self._held("jump", bindings, pad_index):
                jump = True
            if self._held("reload", bindings, pad_index):
                reload_ = True
            if self._held("sprint", bindings, pad_index):
                sprint = True
            if self._held("interact", bindings, pad_index):
                interact = True
            if self._edge("weapon_next", bindings, pad_index):
                switch_next = True
            try:
                naxes = joy.get_numaxes()
                axes = [joy.get_axis(i) for i in range(naxes)]
            except Exception:
                axes = []
            pmap = self.pad_maps.get(pad_index)
            if pmap is not None:

                def axis(idx):
                    if idx is None or idx >= len(axes):
                        return 0.0
                    return float(axes[idx])

                def dead(v, dz=0.16):
                    return 0.0 if abs(v) < dz else (v - math.copysign(dz, v)) / (1.0 - dz)

                la, lb = pmap.get("left", (0, 1))
                lx = dead(axis(la))
                ly = dead(axis(lb))
                strafe += lx
                fwd += -ly
                try:
                    if joy.get_numhats() > 0:
                        hx, hy = joy.get_hat(0)
                        strafe += float(hx)
                        fwd += float(hy)
                except Exception:
                    pass
                right = pmap.get("right")
                if right is not None:
                    rx = dead(axis(right[0]))
                    ry = dead(axis(right[1]))
                    csens = float(s.get("controller_sensitivity", 1.0))
                    yaw += rx * 2.9 * dt * csens
                    pitch += (-ry * 2.1 * dt * csens) * (-1.0 if s.get("invert_y", False) else 1.0)
                tr = pmap.get("trig_r")
                if tr is not None and axis(tr) > 0.35:
                    shoot = True

        # mouse look (only when captured and the human is actually playing)
        if mouse and self.mouse_captured:
            try:
                dx, dy = pygame.mouse.get_rel()
            except Exception:
                dx, dy = 0, 0
            sens = float(s.get("sensitivity", 1.0)) * MOUSE_SENS
            yaw += dx * sens
            pitch += (-dy * sens) * (-1.0 if s.get("invert_y", False) else 1.0)
        elif mouse:
            try:
                pygame.mouse.get_rel()
            except Exception:
                pass

        pitch = clamp(pitch, -1.42, 1.42)
        if index in self.look:
            self.look[index][0] = yaw
            self.look[index][1] = pitch

        inp.forward = clamp(fwd, -1.0, 1.0)
        inp.strafe = clamp(strafe, -1.0, 1.0)
        inp.yaw = yaw
        inp.pitch = pitch
        inp.jump = jump
        inp.shoot = shoot
        inp.reload = reload_
        inp.sprint = sprint
        inp.interact = interact
        inp.switch_next = switch_next
        inp.weapon = weapon_choice
        return inp

    def action_edge(self, action: str, bindings: dict, pad_index=0) -> bool:
        return self._edge(action, bindings, pad_index)

    def action_edge_any_pad(self, action: str, bindings: dict) -> bool:
        bind = bindings.get(action)
        if not bind:
            return False
        for tok in bind.get("kb", []):
            if tok in self.edges:
                return True
        pad_tok = bind.get("pad")
        if pad_tok and pad_tok in self.edges:
            return True
        return False

    def key_hint(self, action: str, bindings: dict) -> str:
        from .config import token_label
        bind = bindings.get(action, {})
        kb = bind.get("kb") or []
        if kb:
            return token_label(kb[0])
        if bind.get("pad"):
            return token_label(bind["pad"])
        return "-"
