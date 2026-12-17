"""Online hosting/joining, lobby sync, chat/voice and command console (mixin)."""
from __future__ import annotations

import json
import queue
import shlex
import subprocess
import sys
import threading
import time
from pathlib import Path

from .config import (DIFFICULTIES, GRAPHICS_PRESETS, LEVEL_IDS, MODE_IDS, PRESET_ORDER,
                     PVP_TEAM_MODES, apply_graphics_preset, choose_auto_preset,
                     mark_custom_graphics, save_settings, token_label)
from .entities import PlayerInput
from .netcode import (NetClient, bind_free_port, clean_host, decode_invite, discover_by_pin,
                      encode_invite, format_hostport, get_lan_ip,
                      invite_link as make_invite_link, make_game_id, make_pin,
                      parse_host_port, resolve_advertise_host)
from .session import GameSession
from .ui_core import COL
from .voice import VoiceChat
from .world import World

ROOT = Path(__file__).resolve().parent.parent


class OnlineMixin:
    def setup_voice(self):
        self.voice = VoiceChat(self.settings.get("voice_volume", 0.85))
        self.voice_available = bool(self.voice.available)
        self.voice_error = self.voice.error
        self.voice_active = False
        self.voice_speaking = {}

    # ------------------------------------------------------------- voice
    def _voice_tx(self, payload_b64):
        if self.net is not None:
            self.net.send_voice(payload_b64)

    def _update_voice(self, dt):
        v = self.voice
        if v is None:
            return
        v.set_volume(float(self.settings.get("voice_volume", 0.85)))
        if not v.available:
            self.voice_available = False
            self.voice_error = v.error
            self.voice_active = False
            if v.running:
                v.close_streams()
            return
        self.voice_available = True
        desired = bool(self.online and self.settings.get("voice_enabled", True))
        if desired and not v.running:
            v.start(self._voice_tx)
            self.voice_available = bool(v.available)
            self.voice_error = v.error
        if not desired and v.running:
            v.close_streams()
        active = False
        if desired and v.running:
            if self.screen == "lobby":
                active = (self.ui.active_field is None)
            elif self.screen == "playing" and not self.chat_open and not self.console_open:
                active = self._down("voice")
        v.set_active(active)
        self.voice_active = active
        now = time.time()
        if self.session is not None:
            local_ids = set(self.local_ids)
            for p in self.session.players.values():
                if p.pid in local_ids:
                    p.voice = active
                else:
                    p.voice = (now - self.voice_speaking.get(p.pid, -99.0)) < 0.75

    # ------------------------------------------------------------- helpers
    def _down(self, action):
        bind = self.settings.get("bindings", {}).get(action)
        if not bind:
            return False
        tokens = list(bind.get("kb") or [])
        if bind.get("pad"):
            tokens.append(bind["pad"])
        return any(t in self.input.down for t in tokens)

    def _stop_server_proc(self):
        proc = self.server_proc
        self.server_proc = None
        self._server_q = None
        if proc is not None:
            try:
                if proc.poll() is None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=1.5)
                    except Exception:
                        proc.kill()
            except Exception:
                pass

    def _disconnect_silent(self):
        """Tear down network resources without changing screens."""
        self.online = False
        self.connecting = False
        self.connected_online = False
        if self.voice is not None:
            self.voice.set_active(False)
            if self.voice.running:
                self.voice.close_streams()
        self.voice_active = False
        self.voice_speaking.clear()
        if self.net is not None:
            net = self.net
            self.net = None
            try:
                net.close()
            except Exception:
                pass
        self._disc_q = None
        self._stop_server_proc()
        self.host_server_info = None
        self._server_logs = []

    def _online_reset_state(self):
        self.remote = None
        self.session = None
        self.world = None
        self.local_ids = []
        self.results = None
        self.remote_config = {}
        self.is_host = False
        self.host_pid = None
        self.invite_link = ""
        self.invite_code = ""
        self.invite_pin = ""
        self.invite_host = ""
        self.invite_port = 0
        self.invite_game_id = ""
        self.chat_open = False
        self.console_open = False
        self.show_scoreboard = False
        self.killfeed = []
        self.banner_text = ""
        self.banner_until = 0.0
        self.ui.deactivate_field()
        self.input.set_mouse_capture(False)

    def leave_online(self, go_screen="menu", message=""):
        was_online = self.online or self.connecting or self.server_proc is not None or self.net is not None
        self._disconnect_silent()
        self._online_reset_state()
        self.audio.pause_music(False)
        self.audio.play_music("music_menu")
        self.renderer.clear_effects()
        self.net_message = ""
        self.net_error = message
        if go_screen == "menu" and not message:
            self._set_screen("menu", "menu", "menu_play")
        elif go_screen == "join":
            self._set_screen("join", "join", "join_invite")
        else:
            self.net_error = message or self.net_error
            self._set_screen("multiplayer", "multiplayer", "mp_host")
        self._ui_dirty = True
        return was_online

    # ------------------------------------------------------------- hosting
    def _server_reader(self, proc, q):
        try:
            for line in proc.stdout:
                text = line.strip()
                if not text:
                    continue
                if text.startswith("SERVER_READY"):
                    try:
                        info = json.loads(text.split(" ", 1)[1])
                        q.put(("ready", info))
                    except Exception:
                        pass
                else:
                    q.put(("log", text))
        except Exception:
            pass
        try:
            code = proc.wait(timeout=1.0)
        except Exception:
            code = None
        q.put(("exit", code))

    def host_game(self):
        s = self.settings
        if self.screen == "host_setup":
            name_field = self.ui.get_field("player_name").strip()
            if name_field:
                s["player_name"] = name_field[:18]
            s["public_host"] = clean_host(self.ui.get_field("public_host"))[:80]
            raw_port = self.ui.get_field("online_port").strip()
            if raw_port:
                try:
                    parsed_port = int(raw_port)
                    if 1 <= parsed_port <= 65535:
                        s["online_host_port"] = parsed_port
                except ValueError:
                    pass
        s["player_name"] = (s.get("player_name") or "Striker").strip()[:18] or "Striker"
        self._save_settings()
        self._disconnect_silent()
        self._online_reset_state()
        self.results = None
        self.chat_log = []
        self.ui.deactivate_field()
        pin = make_pin()
        gid = make_game_id()
        self.connect_ctx = "host"
        self.connect_name = s["player_name"]
        self.connect_pin = pin
        self.connect_game_id = gid
        host_port = int(s.get("online_host_port", 8765))
        family = str(s.get("online_family", "auto") or "auto")
        advertise_host = resolve_advertise_host(s)
        cmd = [sys.executable, str(ROOT / "server.py"),
               "--port", str(host_port), "--listen-family", family,
               "--mode", s.get("mode", "deathmatch"),
               "--level", s.get("level", "neon"),
               "--difficulty", s.get("difficulty", "normal"),
               "--duration", str(int(s.get("duration", 5))),
               "--ctf-target", str(int(s.get("ctf_target", 3))),
               "--bots", str(int(s.get("bots", 7))),
               "--ai-speed", str(float(s.get("ai_speed", 0.65))),
               "--auto-balance-time", str(int(s.get("auto_balance_time", 10))),
               "--max-players", str(int(s.get("max_players", 8))),
               "--pin", pin, "--game-id", gid,
               "--label", f"{s['player_name']}'s game",
               "--discovery"]
        cmd.append("--timed" if s.get("timed", True) else "--no-timed")
        cmd.append("--auto-balance" if s.get("auto_balance", True) else "--no-auto-balance")
        if advertise_host:
            cmd += ["--public-host", advertise_host]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, bufsize=1, cwd=str(ROOT))
        except Exception as exc:
            self.net_error = f"Could not start the game server: {exc}"
            self._set_screen("multiplayer", "multiplayer", "mp_host")
            return
        self.server_proc = proc
        q = queue.Queue()
        self._server_q = q
        self._server_logs = []
        self._host_net_started = False
        threading.Thread(target=self._server_reader, args=(proc, q), daemon=True, name="server-reader").start()
        self.connecting = True
        self.online = False
        self.connected_online = False
        self.net = None
        self.net_message = "Starting local server..."
        self.net_error = ""
        self.host_server_info = None
        self.invite_link = ""
        self.invite_pin = pin
        self._set_screen("lobby", "lobby", None)
        self._ui_dirty = True

    # -------------------------------------------------------------- joining
    def start_net_client(self, host, port, name, pin, game_id, ctx):
        self._disconnect_silent()
        client = NetClient()
        self.net = client
        self.connecting = True
        self.online = False
        self.connected_online = False
        self.connect_ctx = ctx
        self.connect_name = name
        self.connect_pin = pin
        self.connect_game_id = game_id
        self.net_error = ""
        self.net_message = f"Connecting to {host}:{port}..."
        self._set_screen("lobby", "lobby", None)
        client.connect_async(host, int(port), name, pin, game_id,
                             self.settings.get("character", "Default"))
        self._ui_dirty = True

    def _discovery_worker(self, pin, q):
        try:
            res = discover_by_pin(pin, timeout=2.4)
        except Exception:
            res = None
        q.put(res)

    def join_game(self):
        s = self.settings
        name = self.ui.get_field("join_name").strip()[:18] or s.get("player_name", "Striker")
        s["player_name"] = name
        self._save_settings()
        invite_text = self.ui.get_field("join_invite").strip()
        host = self.ui.get_field("join_host").strip()
        port_txt = self.ui.get_field("join_port").strip() or str(s.get("online_host_port", 8765))
        pin = self.ui.get_field("join_pin").strip().upper()
        game_id = ""
        self.net_error = ""
        if invite_text:
            info = decode_invite(invite_text)
            if info is None:
                self.net_error = "That invite link or code is not valid. Check that you copied all of it."
                self._ui_dirty = True
                return
            host = clean_host(info["host"])
            port = int(info["port"])
            pin = info["pin"].upper()
            game_id = info.get("game_id", "")
            # reflect parsed values back into the fields
            self.ui.set_field("join_host", host)
            self.ui.set_field("join_port", str(port))
            self.ui.set_field("join_pin", pin)
            self._ui_dirty = True
            self.start_net_client(host, port, name, pin, game_id, "join")
            return
        try:
            port = int(port_txt)
            if not (1 <= port <= 65535):
                raise ValueError
        except ValueError:
            self.net_error = "Port must be a number between 1 and 65535."
            self._ui_dirty = True
            return
        if host:
            try:
                parsed_host, parsed_port = parse_host_port(host, port)
                if not (1 <= parsed_port <= 65535):
                    raise ValueError
            except ValueError:
                self.net_error = "Invalid host or port. Use host, domain, IPv6 in [brackets], optionally :port."
                self._ui_dirty = True
                return
            if parsed_host:
                host = clean_host(parsed_host)
                port = parsed_port
                self.ui.set_field("join_host", host)
                self.ui.set_field("join_port", str(port))
        if not host:
            if not pin:
                self.net_error = "Enter an invite link/code, a host address with PIN, or just a PIN to search your LAN."
                self._ui_dirty = True
                return
            # LAN discovery by PIN
            self._disconnect_silent()
            self.connecting = False
            self.net_message = f"Searching local network for PIN {pin}..."
            self.net_error = ""
            q = queue.Queue()
            self._disc_q = q
            self.connect_name = name
            self.connect_ctx = "join"
            threading.Thread(target=self._discovery_worker, args=(pin, q), daemon=True, name="lan-discover").start()
            self._ui_dirty = True
            return
        if not pin:
            self.net_error = "A PIN is required. Ask the host for the 6-character PIN."
            self._ui_dirty = True
            return
        self.start_net_client(host, port, name, pin, game_id, "join")

    def _on_connected(self):
        welcome = self.net.welcome or {}
        self.connecting = False
        self.online = True
        self.connected_online = True
        self.net_error = ""
        self.net_message = ""
        cfg = dict(welcome.get("config") or {})
        cfg["local_players"] = 1
        self.remote_config = cfg
        world = World(cfg.get("level", "neon"))
        remote = GameSession(cfg, world, local=False, seed=None)
        remote.state = welcome.get("state", "lobby")
        self.remote = remote
        self.world = world
        self.session = remote
        self.local_ids = [welcome.get("id", "h1")]
        self.host_pid = welcome.get("host_id")
        self.is_host = bool(self.local_ids and self.local_ids[0] == self.host_pid)
        self.invite_host = welcome.get("host") or "127.0.0.1"
        self.invite_port = int(welcome.get("port") or 0)
        self.invite_pin = welcome.get("pin") or ""
        self.invite_game_id = welcome.get("game_id") or ""
        token = encode_invite(self.invite_host, self.invite_port, self.invite_game_id, self.invite_pin)
        self.invite_code = token
        self.invite_link = make_invite_link(token)
        self.chat_log = []
        self.killfeed = []
        self.results = None
        self.banner_text = ""
        self.banner_until = 0.0
        self.chat_open = False
        self.console_open = False
        self.game_started_online = False
        self.ui.deactivate_field()
        self.ui.set_field("chat_lobby", "")
        self.renderer.clear_effects()
        self.renderer.attach_world(world)
        self.audio.pause_music(False)
        self.audio.play_music("music_menu")
        self.input.set_mouse_capture(False)
        self._set_screen("lobby", "lobby", "lobby_start" if self.is_host else None)
        self.ui.focus_id = "lobby_start" if self.is_host else None
        self._ui_dirty = True
        print(f"[net] connected as {welcome.get('id')} to {welcome.get('host')}:{welcome.get('port')} "
              f"pin={self.invite_pin} link={self.invite_link}", flush=True)

    # ----------------------------------------------------------- snapshots
    def _handle_snapshot(self, msg):
        if self.remote is None:
            return
        prev_state = self.remote.state
        self.host_pid = msg.get("host_id", self.host_pid)
        self.is_host = bool(self.local_ids and self.local_ids[0] == self.host_pid)
        self.remote.load_snapshot(msg, local_ids=self.local_ids)
        events = msg.get("events") or []
        if self.remote.state != "lobby" and events:
            self.process_events(events)
        local_id = self.local_ids[0] if self.local_ids else None
        if local_id and self.net is not None:
            lp = self.remote.players.get(local_id)
            if lp is not None:
                lp.ping = self.net.ping_ms
                lp.is_local = True
        state = self.remote.state
        if state == "playing" and self.screen != "playing":
            if self.screen in ("lobby", "results"):
                self._enter_online_playing()
        elif state == "ended" and self.screen in ("playing", "paused") and self.results is None:
            self.show_results()
        elif state == "lobby" and self.screen == "results":
            self.results = None
            self.killfeed = []
            self.audio.pause_music(False)
            self.audio.play_music("music_menu")
            self.input.set_mouse_capture(False)
            self.ui.set_field("chat_lobby", "")
            self.banner_text = ""
            self.renderer.clear_effects()
            self._set_screen("lobby", "lobby", "lobby_start" if self.is_host else None)
            self.ui.focus_id = "lobby_start" if self.is_host else None
        self._ui_dirty = True

    def _enter_online_playing(self):
        self.results = None
        self.killfeed = []
        self.chat_log = [] if not self.game_started_online else self.chat_log
        self.game_started_online = True
        self.chat_open = False
        self.console_open = False
        self.show_scoreboard = False
        self.hitmarker = 0.0
        self.last_killer = {}
        self.banner_text = ""
        self.banner_until = 0.0
        self.ui.deactivate_field()
        self.renderer.clear_effects()
        local_id = self.local_ids[0] if self.local_ids else None
        lp = self.remote.players.get(local_id) if (self.remote is not None and local_id) else None
        if lp is not None:
            self.input.reset_aim(0, lp.yaw, lp.pitch)
        self.audio.pause_music(False)
        self.audio.play_music("music_battle")
        self._set_screen("playing", "playing")
        if not self.chat_open:
            self.input.set_mouse_capture(True)
        self._pending_jump = False
        self._pending_reload = False
        self._pending_switch = False
        self._pending_weapon = -1
        self.net_send_acc = 0.0
        self._ui_dirty = True

    def _connection_failed(self, message):
        ctx = self.connect_ctx or "join"
        self._disconnect_silent()
        self._online_reset_state()
        self.net_message = ""
        self.net_error = message
        self.audio.pause_music(False)
        self.audio.play_music("music_menu")
        if ctx == "host":
            self._set_screen("multiplayer", "multiplayer", "mp_host")
        else:
            self._set_screen("join", "join", "join_invite")
        self._ui_dirty = True

    # -------------------------------------------------------------- update
    def update_online(self, dt):
        # server subprocess startup / logs
        if self._server_q is not None:
            for _ in range(12):
                try:
                    tag, payload = self._server_q.get_nowait()
                except queue.Empty:
                    break
                if tag == "ready":
                    if self.connecting and not self.online and not self._host_net_started:
                        self._host_net_started = True
                        self.host_server_info = payload
                        self.invite_pin = payload.get("pin", self.connect_pin)
                        name = self.connect_name
                        client = NetClient()
                        self.net = client
                        self.connect_ctx = "host"
                        self.net_message = "Connecting to local server..."
                        self.net_error = ""
                        local_host = payload.get("local_host") or "127.0.0.1"
                        client.connect_async(local_host, int(payload["listen_port"]), name,
                                             self.connect_pin, self.connect_game_id,
                                             self.settings.get("character", "Default"))
                elif tag == "log":
                    self._server_logs.append(str(payload))
                    self._server_logs = self._server_logs[-6:]
                elif tag == "exit":
                    if self.connecting and not self.online and self.connect_ctx == "host":
                        tail = " | ".join(self._server_logs[-2:])
                        self._connection_failed(f"Server failed to start. {tail}".strip())
                    elif not self.online:
                        self._server_q = None
        # LAN discovery result
        if self._disc_q is not None:
            try:
                res = self._disc_q.get_nowait()
            except queue.Empty:
                res = "__wait__"
            if res != "__wait__":
                self._disc_q = None
                if res is None:
                    self.net_message = ""
                    self.net_error = "No LAN game found with that PIN. Check the PIN, or ask for the invite link / host address."
                    self._ui_dirty = True
                else:
                    self.connect_game_id = res.get("game_id", "")
                    self.start_net_client(res["host"], res["port"], self.connect_name,
                                          res["pin"], res.get("game_id", ""), "join")
        # connection attempt state
        if self.connecting and self.net is not None:
            status = self.net.status
            if status == "connected" and not self.online:
                self._on_connected()
            elif status in ("error", "disconnected"):
                err = self.net.error or "Connection failed."
                self._connection_failed(err)
                return
        if not self.online or self.net is None:
            self._update_voice(dt)
            return
        # connected: drain inbox
        lost = False
        for msg in self.net.poll():
            mtype = msg.get("type")
            if mtype == "snapshot":
                self._handle_snapshot(msg)
            elif mtype == "chat":
                self.chat_log.append({"pid": msg.get("pid"), "name": msg.get("name", "?"),
                                      "team": msg.get("team"), "text": msg.get("text", ""),
                                      "t": msg.get("t", time.time())})
                self.chat_log = self.chat_log[-80:]
                self._ui_dirty = True
            elif mtype == "voice":
                pid = msg.get("pid")
                if pid:
                    self.voice_speaking[pid] = time.time()
                if self.voice is not None and self.voice.running:
                    self.voice.feed(msg.get("data", ""))
            elif mtype == "error":
                self.net_error = msg.get("message", "Server error")
                self._ui_dirty = True
            elif mtype == "_closed":
                lost = True
        if self.online and self.net is not None and (lost or self.net.status in ("error", "disconnected")):
            self._connection_failed("Connection to the host was lost.")
            return
        self._update_voice(dt)

    # ------------------------------------------------------- online input
    def send_online_input(self, dt, inp, locked=False):
        if not self.online or self.net is None:
            return
        self.net_send_acc += dt
        if not locked:
            self._pending_jump = self._pending_jump or bool(inp.jump)
            self._pending_reload = self._pending_reload or bool(inp.reload)
            self._pending_switch = self._pending_switch or bool(inp.switch_next)
            if inp.weapon >= 0:
                self._pending_weapon = inp.weapon
        if self.net_send_acc < 1.0 / 30.0 and not getattr(self, "_force_net_send", False):
            return
        self.net_send_acc = 0.0
        self._force_net_send = False
        out = PlayerInput()
        out.yaw = float(inp.yaw)
        out.pitch = float(inp.pitch)
        if not locked:
            out.forward = float(inp.forward)
            out.strafe = float(inp.strafe)
            out.shoot = bool(inp.shoot)
            out.sprint = bool(inp.sprint)
            out.interact = bool(inp.interact)
        out.jump = bool(self._pending_jump)
        out.reload = bool(self._pending_reload)
        out.switch_next = bool(self._pending_switch)
        out.weapon = self._pending_weapon
        self._pending_jump = False
        self._pending_reload = False
        self._pending_switch = False
        self._pending_weapon = -1
        self.net.send_input(out)

    def _send_neutral_now(self, yaw, pitch):
        out = PlayerInput()
        out.yaw = float(yaw)
        out.pitch = float(pitch)
        if self.online and self.net is not None:
            self.net.send_input(out)
        self._pending_jump = False
        self._pending_reload = False
        self._pending_switch = False
        self._pending_weapon = -1
        self.net_send_acc = 0.0

    # ------------------------------------------------------------ chat UI
    def open_chat(self):
        if self.screen != "playing" or self.chat_open or self.console_open:
            return
        self.chat_open = True
        self.input.set_mouse_capture(False)
        self.ui.set_field("chat", "")
        self.ui.activate_field("chat", clear=True)
        if self.online and self.session is not None:
            lp = self.session.players.get(self.local_ids[0]) if self.local_ids else None
            if lp is not None:
                self._send_neutral_now(lp.yaw, lp.pitch)
        self._ui_dirty = True

    def close_chat(self):
        if not self.chat_open:
            return
        self.chat_open = False
        if self.ui.active_field == "chat":
            self.ui.deactivate_field()
        if self.screen == "playing" and not self.console_open:
            self.input.set_mouse_capture(True)
        self._force_net_send = True
        self._ui_dirty = True

    def send_chat_text(self, text, ctx="chat"):
        text = "".join(ch for ch in str(text) if ch.isprintable()).strip()[:200]
        if not text:
            return
        if self.online and self.net is not None:
            self.net.send_chat(text)
        elif self.session is not None:
            local = self.local_humans()
            lp = local[0] if local else None
            self.chat_log.append({"pid": lp.pid if lp else "local", "name": lp.name if lp else "You",
                                  "team": lp.team if lp else None, "text": text, "t": time.time()})
            self.chat_log = self.chat_log[-80:]
        self._ui_dirty = True

    # ---------------------------------------------------------- console
    def open_console(self):
        if self.console_open or self.rebinding_action:
            return
        if self.chat_open:
            self.close_chat()
        self.console_open = True
        self.input.set_mouse_capture(False)
        self.ui.clear_console_field()
        if self.online and self.session is not None and self.screen == "playing":
            lp = self.session.players.get(self.local_ids[0]) if self.local_ids else None
            if lp is not None:
                self._send_neutral_now(lp.yaw, lp.pitch)
        self._ui_dirty = True

    def close_console(self):
        if not self.console_open:
            return
        self.console_open = False
        if self.ui.active_field == "console":
            self.ui.deactivate_field()
        if self.screen == "playing" and not self.chat_open:
            self.input.set_mouse_capture(True)
        self._force_net_send = True
        self._ui_dirty = True

    def console_out(self, text):
        for line in str(text).splitlines() or [""]:
            self.console_lines.append(line)
        self.console_lines = self.console_lines[-80:]
        self._ui_dirty = True

    def execute_console(self, text):
        """Run a console command. Returns True to keep the console open."""
        raw = str(text).strip()
        if not raw:
            return True
        self.console_out("> " + raw)
        try:
            args = shlex.split(raw)
        except ValueError:
            args = raw.split()
        if not args:
            return True
        cmd = args[0].lower()
        rest = args[1:]
        s = self.settings
        if cmd in ("help", "?"):
            self.console_out("Commands: connect <host[:port]> <PIN> | join <invite-link-or-code> | host | start | lobby | pin")
            self.console_out("          switch | chat <message> | name <callsign> | disconnect | voice on|off")
            self.console_out("          mode|level|difficulty <value> | graphics <auto|low|medium|high|ultra> | status | who | clear | quit")
            return True
        if cmd == "clear":
            self.console_lines = []
            return True
        if cmd in ("quit", "exit"):
            self.running = False
            return False
        if cmd == "connect":
            if not rest:
                self.console_out("error: usage: connect <host[:port]> <PIN>")
                return True
            info = decode_invite(rest[0])
            if info is not None:
                info["host"] = clean_host(info["host"])
                self.close_console()
                self.ui.set_field("join_host", info["host"])
                self.ui.set_field("join_port", str(info["port"]))
                self.ui.set_field("join_pin", info["pin"])
                self.start_net_client(info["host"], int(info["port"]), s.get("player_name", "Striker"),
                                      info["pin"], info.get("game_id", ""), "join")
                return False
            target = rest[0]
            pin = rest[1].upper() if len(rest) > 1 else ""
            try:
                host, port = parse_host_port(target, int(s.get("online_host_port", 8765)))
                if not (1 <= port <= 65535):
                    raise ValueError
            except ValueError:
                self.console_out("error: invalid host/port. Use host:port or [ipv6]:port (e.g. 192.168.1.20:8765)")
                return True
            host = clean_host(host)
            if not pin:
                self.console_out("error: PIN required. Usage: connect <host[:port]> <PIN>")
                return True
            self.close_console()
            self.ui.set_field("join_host", host)
            self.ui.set_field("join_port", str(port))
            self.ui.set_field("join_pin", pin)
            self.start_net_client(host, port, s.get("player_name", "Striker"), pin, "", "join")
            return False
        if cmd == "join":
            if not rest:
                self.console_out("error: usage: join <invite-link-or-code>")
                return True
            info = decode_invite(" ".join(rest))
            if info is None:
                self.console_out("error: invalid invite link or code")
                return True
            self.close_console()
            host = clean_host(info["host"])
            self.ui.set_field("join_host", host)
            self.ui.set_field("join_port", str(info["port"]))
            self.ui.set_field("join_pin", info["pin"])
            self.start_net_client(host, int(info["port"]), s.get("player_name", "Striker"),
                                  info["pin"], info.get("game_id", ""), "join")
            return False
        if cmd == "host":
            self.close_console()
            self.host_game()
            return False
        if cmd == "start":
            if self.online and self.is_host and self.net is not None:
                self.net.send_start()
                self.console_out("ok: match starting")
            else:
                self.console_out("error: only the host can start an online match")
            return False
        if cmd == "lobby":
            if self.online and self.is_host and self.net is not None:
                self.net.send_lobby()
                self.console_out("ok: returning to lobby")
            else:
                self.console_out("error: only the host can return to the lobby")
            return False
        if cmd == "chat":
            msg = " ".join(rest)
            if msg:
                self.send_chat_text(msg, "console")
                self.console_out("ok: chat sent" if self.online else "ok: local chat message added")
            else:
                self.console_out("error: usage: chat <message>")
            return False
        if cmd == "name":
            new_name = " ".join(rest).strip()[:18]
            if not new_name:
                self.console_out("error: usage: name <callsign>")
                return True
            s["player_name"] = new_name
            self.ui.set_field("player_name", new_name)
            self.ui.set_field("join_name", new_name)
            self._save_settings()
            self.console_out(f"ok: callsign set to {new_name}" + (" (applies when you next join)" if self.online else ""))
            return False
        if cmd in ("switch", "switchside", "side"):
            locals_ = self.local_humans()
            if not locals_:
                self.console_out("error: no local player")
                return True
            if (self.session is None or self.session.mode not in PVP_TEAM_MODES
                    or self.session.state != "playing"):
                self.console_out("error: switching sides is only available in Deathmatch, Capture the Flag or Domination during a match")
                return True
            if self._request_switch_side(locals_[0]):
                self.console_out("ok: switching sides")
                return False
            self.console_out("error: could not switch sides")
            return True
        if cmd in ("disconnect", "leave"):
            self.close_console()
            if self.online or self.connecting:
                self.leave_online(go_screen="multiplayer", message="Disconnected.")
            elif self.screen in ("playing", "paused", "results"):
                self.leave_to_menu()
            return False
        if cmd == "voice":
            if not rest or rest[0].lower() not in ("on", "off"):
                self.console_out("error: usage: voice on|off")
                return True
            s["voice_enabled"] = (rest[0].lower() == "on")
            self._save_settings()
            self.console_out("ok: voice chat " + ("enabled" if s["voice_enabled"] else "disabled"))
            return False
        if cmd == "mode":
            if not rest or rest[0] not in MODE_IDS:
                self.console_out("error: mode must be one of: " + ", ".join(MODE_IDS))
                return True
            s["mode"] = rest[0]
            self._save_settings()
            self.console_out(f"ok: mode set to {rest[0]}")
            return False
        if cmd == "level":
            if not rest or rest[0] not in LEVEL_IDS:
                self.console_out("error: level must be one of: " + ", ".join(LEVEL_IDS))
                return True
            s["level"] = rest[0]
            self._save_settings()
            self.console_out(f"ok: arena set to {rest[0]}")
            return False
        if cmd == "difficulty":
            if not rest or rest[0] not in DIFFICULTIES:
                self.console_out("error: difficulty must be one of: " + ", ".join(DIFFICULTIES))
                return True
            s["difficulty"] = rest[0]
            self._save_settings()
            self.console_out(f"ok: difficulty set to {rest[0]}")
            return False
        if cmd == "graphics":
            if not rest:
                self.console_out("error: usage: graphics <auto|low|medium|high|ultra>")
                return True
            choice = rest[0].lower()
            if choice == "auto":
                self.apply_auto_tune(keep_auto=True)
                self.console_out("ok: " + self.auto_reason)
            elif choice in GRAPHICS_PRESETS:
                apply_graphics_preset(s, choice)
                self.auto_reason = f"Preset: {GRAPHICS_PRESETS[choice]['label']}"
                self._save_settings()
                self.console_out(f"ok: graphics preset {choice}")
            else:
                self.console_out("error: graphics must be auto, low, medium, high or ultra")
                return True
            self.renderer.update_settings(s)
            return False
        if cmd == "pin":
            if self.invite_link:
                self.console_out(f"PIN {self.invite_pin}  ·  {format_hostport(self.invite_host, self.invite_port)}  ·  {self.invite_link}")
                self.console_out(f"Invite code: {self.invite_code}")
            else:
                self.console_out("error: not hosting an online game")
            return True
        if cmd == "status":
            if self.online:
                self.console_out(f"ok: connected to {format_hostport(self.invite_host, self.invite_port)}  game {self.invite_game_id}  ping {self.net.ping_ms}ms")
            else:
                self.console_out("status: offline / local")
            return True
        if cmd in ("who", "players"):
            if self.session is None:
                self.console_out("No active match.")
                return True
            for p in sorted(self.session.players.values(), key=lambda q: -q.kills)[:12]:
                self.console_out(f"  {p.name:<16} team {p.team}  K {p.kills}  D {p.deaths}  score {p.score}")
            return True
        self.console_out(f"error: unknown command '{cmd}'. Type 'help'.")
        return True
