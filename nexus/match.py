"""Local match lifecycle, event-to-effects translation and results (mixin)."""
from __future__ import annotations

import math
import time

from .config import PVP_TEAM_MODES, TEAM_MODES
from .entities import EYE_HEIGHT, PlayerInput, WEAPONS
from .session import GameSession, make_match_config
from .ui_core import COL
from .world import World


class MatchMixin:
    # ------------------------------------------------------------- helpers
    def local_humans(self):
        if self.session is None:
            return []
        found = [p for p in self.session.players.values() if p.is_local]
        found.sort(key=lambda p: (p.slot, p.pid))
        if not found and not self.online:
            found = list(self.session.players.values())[:1]
        return found

    def _set_banner(self, text, color=None, seconds=2.2):
        self.banner_text = str(text)
        self.banner_color = color or COL["accent"]
        self.banner_until = time.time() + seconds
        self._ui_dirty = True

    def _touch_ui(self):
        self._ui_dirty = True

    # ------------------------------------------------------- local match
    def start_local_match(self):
        name = self.settings.get("player_name", "Striker").strip() or "Striker"
        if "player_name" in self.ui.fields and self.ui.get_field("player_name").strip():
            name = self.ui.get_field("player_name").strip()
        self.settings["player_name"] = name[:18]
        self._save_settings()
        local_count = 1 if self.online else int(self.settings.get("local_players", 1))
        local_count = max(1, min(2, local_count))
        config = make_match_config(self.settings)
        config["local_players"] = local_count
        world = World(self.settings.get("level", "neon"))
        character = self._sanitise_character_setting()
        session = GameSession(config, world, local=True, seed=self.seed)
        session.add_local_player(name, team=0, character=character)
        if local_count >= 2:
            session.add_local_player("Player 2", team=0, character=character)
        session.start_match()
        self.online = False
        self.connecting = False
        self.is_host = False
        self.remote = None
        self.remote_config = {}
        self.world = world
        self.session = session
        self.local_ids = [p.pid for p in session.players.values() if p.is_local]
        self.results = None
        self.chat_log = []
        self.killfeed = []
        self.chat_open = False
        self.console_open = False
        self.show_scoreboard = False
        self.hitmarker = 0.0
        self.hitmarker_kill = False
        self.hitmarker_head = False
        self.last_killer = {}
        self.shake = 0.0
        self.banner_text = ""
        self.banner_until = 0.0
        self.ui.deactivate_field()
        self.chat_input_locked = False
        self._pending_jump = False
        self._pending_reload = False
        self._pending_switch = False
        self._pending_weapon = -1
        self.net_send_acc = 0.0
        for i, p in enumerate(self.local_humans()):
            self.input.reset_aim(i, p.yaw, p.pitch)
        self.renderer.clear_effects()
        self._set_screen("playing", "playing")
        self.input.set_mouse_capture(True)
        self.audio.play_music("music_battle")
        self.audio.pause_music(False)
        self._ui_dirty = True

    def _set_screen(self, screen, reset_key=None, focus=None):
        self.screen = screen
        self.ui.reset_screen(reset_key or screen, focus)
        self._ui_dirty = True

    def _prepare_player_name(self):
        if self.ui.active_field != "player_name":
            self.ui.set_field("player_name", self.settings.get("player_name", "Striker"))

    # ------------------------------------------------------- team switching
    def can_switch_side(self):
        if self.session is None or self.session.state != "playing":
            return False
        return self.session.mode in PVP_TEAM_MODES

    def _request_switch_side(self, player=None):
        if self.session is None or self.session.state != "playing":
            return False
        if self.session.mode not in PVP_TEAM_MODES:
            return False
        if self.online:
            if self.net is not None and self.remote is not None and self.remote.state == "playing":
                self.net.send_switch()
                return True
            return False
        if player is None:
            locals_ = self.local_humans()
            player = locals_[0] if locals_ else None
        if player is None:
            return False
        ok = self.session.switch_player_team(player.pid)
        if ok:
            for i, q in enumerate(self.local_humans()):
                if q.pid == player.pid:
                    self.input.reset_aim(i, q.yaw, q.pitch)
                    break
        return ok

    # ------------------------------------------------------------ pause
    def pause_game(self):
        if self.screen != "playing":
            return
        if self.chat_open or self.console_open:
            self.close_chat()
            self.close_console()
        if self.online and self.session is not None:
            lp = self.session.players.get(self.local_ids[0]) if self.local_ids else None
            if lp is not None:
                self._send_neutral_now(lp.yaw, lp.pitch)
        self.input.set_mouse_capture(False)
        self.audio.pause_music(True)
        self._set_screen("paused", "paused", "pause_resume")
        self._ui_dirty = True

    def resume_game(self):
        if self.screen != "paused":
            return
        self.audio.pause_music(False)
        self._set_screen("playing", "playing")
        if not self.chat_open and not self.console_open and self.ui.active_field is None:
            self.input.set_mouse_capture(True)
        self._ui_dirty = True

    # ------------------------------------------------------------ results
    def local_won(self, res):
        winner = (res or {}).get("winner") or {}
        kind = winner.get("kind")
        if kind == "draw":
            return None
        locals_ = self.local_humans()
        local = locals_[0] if locals_ else None
        if kind == "player":
            return bool(local is not None and winner.get("pid") == local.pid)
        team = winner.get("team")
        if local is None:
            return False
        if (res or {}).get("mode") == "onslaught":
            return team == 0
        return team == local.team

    def show_results(self):
        if self.session is None:
            return
        self.results = self.session.results()
        if self.chat_open:
            self.close_chat()
        if self.console_open:
            self.close_console()
        self.input.set_mouse_capture(False)
        self.audio.pause_music(False)
        won = self.local_won(self.results)
        if won is True:
            self.audio.play("victory", volume=0.9)
        elif won is False:
            self.audio.play("defeat", volume=0.9)
        self._set_screen("results", "results")
        host = bool(self.online and self.is_host)
        self.ui.focus_id = "res_rematch" if (not self.online or host) else "res_leave"
        self._ui_dirty = True

    # ------------------------------------------------------------ leave
    def leave_to_menu(self):
        if self.online:
            self.leave_online(go_screen="menu")
            return
        self.audio.pause_music(False)
        self.audio.play_music("music_menu")
        self.input.set_mouse_capture(False)
        self.session = None
        self.world = None
        self.local_ids = []
        self.results = None
        self.killfeed = []
        self.chat_log = []
        self.chat_open = False
        self.console_open = False
        self.show_scoreboard = False
        self.ui.deactivate_field()
        self.banner_text = ""
        self.banner_until = 0.0
        self.renderer.clear_effects()
        self._set_screen("menu", "menu", "menu_play")
        self._ui_dirty = True

    def restart_local(self):
        if self.online:
            return
        self.start_local_match()

    # ------------------------------------------------------------ events
    def _listener(self):
        locals_ = self.local_humans()
        return locals_[0] if locals_ else None

    def _player_pos(self, pid):
        if self.session is not None:
            p = self.session.players.get(pid)
            if p is not None:
                return (float(p.pos[0]), float(p.pos[1]) + 1.2, float(p.pos[2]))
        return None

    def _is_local_pid(self, pid):
        return pid in self.local_ids

    def _player_color_rgba(self, pid):
        p = self.session.players.get(pid) if self.session is not None else None
        if p is not None:
            c = p.color()
            return (float(c[0]), float(c[1]), float(c[2]), 1.0)
        return (1.0, 0.45, 0.35, 1.0)

    def _team_color(self, team):
        return COL["blue"] if team == 0 else COL["red"]

    def process_events(self, events):
        if not events:
            return
        audio = self.audio
        fx = self.renderer
        listener = self._listener()
        session = self.session
        if listener is not None:
            listener_pos = (float(listener.pos[0]), float(listener.pos[1]), float(listener.pos[2]))
        else:
            listener_pos = None
        for e in events:
            kind = e.get("kind")
            if kind == "shot":
                pid = e.get("pid")
                w = int(e.get("weapon", 0)) % len(WEAPONS)
                pos = e.get("pos") or self._player_pos(pid)
                if pos is None:
                    continue
                local = self._is_local_pid(pid)
                p = session.players.get(pid) if session is not None else None
                teammate = False
                if p is not None and listener is not None and session is not None and session.mode in TEAM_MODES:
                    teammate = (p.team == listener.team)
                snd = "shotgun" if w == 1 else ("rifle" if (local or teammate) else "rifle_enemy")
                if local:
                    audio.play(snd, volume=0.8)
                    self.shake = min(1.0, self.shake + (0.35 if w == 0 else 0.9))
                    self._ui_dirty = True
                else:
                    audio.play(snd, volume=0.9, pos=pos, listener=listener)
                fx.spawn_shot(pos, e.get("dir", (0, 0, -1)), w, scale=1.0)
            elif kind == "tracer":
                a = e.get("a")
                b = e.get("b")
                if a and b:
                    fx.spawn_tracer(a, b, int(e.get("weapon", 0)))
            elif kind == "impact":
                pos = e.get("pos")
                if not pos:
                    continue
                normal = e.get("normal") or (0.0, 1.0, 0.0)
                surf = e.get("surface", "wall")
                fx.spawn_impact(pos, normal, surf, scale=1.0)
            elif kind == "hit":
                if self._is_local_pid(e.get("pid")):
                    self.hitmarker = 1.0
                    self.hitmarker_head = bool(e.get("headshot"))
                    self.hitmarker_kill = False
                    audio.play("headshot" if e.get("headshot") else "hit", volume=0.85)
                    self._ui_dirty = True
            elif kind == "hurt":
                if self._is_local_pid(e.get("pid")):
                    audio.play("hurt", volume=0.9)
                    self.shake = min(1.2, self.shake + 0.75)
                    self.hitmarker_kill = False
                    if session is not None:
                        p = session.players.get(e.get("pid"))
                        if p is not None:
                            p.hit_flash = 1.0
                    self._ui_dirty = True
                else:
                    pos = e.get("pos")
                    if pos and listener is not None:
                        # quiet hurt feedback for nearby allies/opponents
                        pass
            elif kind == "kill":
                killer = e.get("killer")
                victim = e.get("victim")
                kn = e.get("killer_name", "?")
                vn = e.get("victim_name", "?")
                head = "  ✦" if e.get("headshot") else ""
                crown = "  ⚡" if e.get("juggernaut_kill") else ""
                local_k = self._is_local_pid(killer)
                local_v = self._is_local_pid(victim)
                color = COL["good"] if local_k else (COL["bad"] if local_v else COL["text"])
                self.killfeed.append({"text": f"{kn}  ⚔  {vn}{head}{crown}", "t": time.time(), "color": color})
                self.killfeed = self.killfeed[-8:]
                pos = e.get("pos")
                if pos is not None:
                    fx.spawn_burst((pos[0], pos[1] + 1.1, pos[2]), self._player_color_rgba(victim),
                                   count=20, speed=4.8, size=0.10, life=0.65, gravity=4.0,
                                   up_bias=1.6, radius=0.25)
                    audio.play("death", volume=0.9, pos=pos, listener=listener)
                if local_k:
                    self.hitmarker = max(self.hitmarker, 0.55)
                    self.hitmarker_kill = True
                    self.hitmarker_head = bool(e.get("headshot"))
                if local_v:
                    self.last_killer[victim] = kn
                self._ui_dirty = True
            elif kind == "reload":
                pid = e.get("pid")
                if self._is_local_pid(pid):
                    audio.play("reload", volume=0.8)
                    self._ui_dirty = True
                else:
                    audio.play("reload", volume=0.45, pos=self._player_pos(pid), listener=listener)
            elif kind == "switch":
                if self._is_local_pid(e.get("pid")):
                    audio.play("switch", volume=0.8)
                    self._ui_dirty = True
            elif kind == "jump":
                if self._is_local_pid(e.get("pid")):
                    audio.play("jump", volume=0.6)
            elif kind == "pickup":
                pos = e.get("pos")
                if pos:
                    fx.spawn_pickup(pos, e.get("kind", "health"))
                    audio.play("pickup", volume=0.85, pos=pos, listener=listener)
                self._ui_dirty = True
            elif kind == "respawn":
                pid = e.get("pid")
                pos = e.get("pos")
                if pos:
                    fx.spawn_burst((pos[0], pos[1] + 1.0, pos[2]), (0.3, 0.9, 1.0, 1.0), count=12,
                                   speed=2.4, size=0.08, life=0.5, gravity=-1.0, up_bias=1.6, radius=0.3)
                if self._is_local_pid(pid):
                    audio.play("respawn", volume=0.7)
                self._ui_dirty = True
            elif kind == "flag":
                action = e.get("action")
                team = int(e.get("team", 0))
                col = self._team_color(team)
                pos = e.get("pos") or [0, 0, 0]
                if action == "captured":
                    scoring = int(e.get("scoring_team", 1 - team))
                    self._set_banner(f"FLAG CAPTURED — {e.get('name', '')}", self._team_color(scoring), 2.6)
                    audio.play("flag_captured", volume=0.95)
                    fx.spawn_flag_event((pos[0], 1.2, pos[2]), scoring, big=True)
                elif action == "taken":
                    fx.spawn_flag_event(pos, team, big=False)
                    audio.play("flag_taken", volume=0.8, pos=pos, listener=listener)
                    if self._is_local_pid(e.get("pid")):
                        self._set_banner("YOU HAVE THE FLAG — RUN IT HOME", COL["accent3"], 2.0)
                elif action == "dropped":
                    audio.play("flag_taken", volume=0.5, pos=pos, listener=listener)
                elif action == "returned":
                    audio.play("point", volume=0.6, pos=pos, listener=listener)
                if action == "captured":
                    self.chat_log.append({"pid": "system", "name": "SYSTEM", "text": f"{e.get('name', 'A player')} captured the {('Blue' if team == 0 else 'Red')} flag!", "t": time.time()})
                self._ui_dirty = True
            elif kind == "point":
                owner = int(e.get("owner", 0))
                name = e.get("name", "?")
                col = self._team_color(owner)
                pos = None
                if session is not None:
                    for pt in session.points:
                        if pt.name == name:
                            pos = pt.pos
                            break
                if pos is not None:
                    fx.spawn_point_event(pos, owner)
                audio.play("point", volume=0.9)
                self._set_banner(f"ZONE {name} CAPTURED BY {('BLUE' if owner == 0 else 'RED')}", col, 2.2)
                self._ui_dirty = True
            elif kind == "wave":
                self._set_banner(f"WAVE {e.get('wave', 1)} — {e.get('count', '?')} HOSTILES INBOUND", COL["accent3"], 2.4)
                audio.play("wave", volume=0.9)
                self._ui_dirty = True
            elif kind == "wave_clear":
                self._set_banner(f"WAVE {e.get('wave', 1)} CLEARED", COL["good"], 2.0)
                audio.play("flag_captured", volume=0.65)
                self._ui_dirty = True
            elif kind == "switch_team":
                pid = e.get("pid")
                team = int(e.get("team", 0))
                local = self._is_local_pid(pid)
                name = e.get("name", "A striker")
                label = "BLUE" if team == 0 else "RED"
                self._set_banner(f"YOU SWITCHED TO {label}" if local else f"{name.upper()} SWITCHED TO {label}",
                                 self._team_color(team), 1.9)
                audio.play("point", volume=0.75 if local else 0.5)
                if local and session is not None:
                    p = session.players.get(pid)
                    if p is not None:
                        for i, q in enumerate(self.local_humans()):
                            if q.pid == pid:
                                self.input.reset_aim(i, p.yaw, p.pitch)
                                break
                self._ui_dirty = True
            elif kind == "auto_balance":
                teams = e.get("teams", [0, 0])
                moved = e.get("moved", [])
                self._set_banner(f"TEAMS AUTO-BALANCED  ·  BLUE {int(teams[0])} — RED {int(teams[1])}",
                                 COL["accent3"], 2.0)
                audio.play("point", volume=0.6)
                if session is not None:
                    for i, q in enumerate(self.local_humans()):
                        if q.pid in (e.get("moved_pids") or []):
                            self.input.reset_aim(i, q.yaw, q.pitch)
                names = ", ".join(str(n) for n in moved[:4])
                self.chat_log.append({"pid": "system", "name": "SYSTEM",
                                      "text": f"Teams auto-balanced: Blue {int(teams[0])} — Red {int(teams[1])}"
                                              + (f" ({names})" if names else ""),
                                      "team": None, "t": time.time()})
                self.chat_log = self.chat_log[-80:]
                self._ui_dirty = True
            elif kind == "juggernaut":
                pid = e.get("pid")
                name = e.get("name", "A striker")
                gold = (255, 186, 64)
                local = self._is_local_pid(pid)
                if local:
                    self._set_banner("YOU ARE THE JUGGERNAUT!", gold, 2.4)
                else:
                    self._set_banner(f"{name.upper()} IS THE JUGGERNAUT!", gold, 2.2)
                audio.play("wave", volume=0.85 if local else 0.5)
                pos = e.get("pos")
                if pos:
                    fx.spawn_burst((pos[0], pos[1] + 1.0, pos[2]), (1.0, 0.72, 0.18, 1.0),
                                   count=24, speed=4.2, size=0.10, life=0.75, gravity=1.2,
                                   up_bias=2.2, radius=0.5)
                self._ui_dirty = True
            elif kind == "match_start":
                self._ui_dirty = True
            elif kind == "pickup_sound":
                pass
