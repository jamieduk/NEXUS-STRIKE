#!/usr/bin/env python3
"""NEXUS STRIKE dedicated / embedded multiplayer server.

Run standalone:
    python server.py --port 8765 --mode ctf --level neon --pin ABCD12

The in-game Host Game flow launches this file as a subprocess and reads the
SERVER_READY line from stdout.
"""
from __future__ import annotations

import os

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import argparse
import json
import math
import signal
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from nexus.config import DIFFICULTIES, LEVEL_IDS, MODE_IDS, PVP_TEAM_MODES, score_target  # noqa: E402
from nexus.entities import PlayerInput  # noqa: E402
from nexus.netcode import (DEFAULT_PORT, DiscoveryResponder, clean_host, format_hostport,
                           get_ipv6_addresses, get_lan_ip, make_game_id, make_pin)  # noqa: E402
from nexus.session import GameSession  # noqa: E402
from nexus.world import World  # noqa: E402


def _clean_text(text, max_len=200, fallback=""):
    if not isinstance(text, str):
        return fallback
    out = "".join(ch for ch in text if ch.isprintable() and ch not in "\x00").strip()
    return out[:max_len] or fallback


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Nexus Strike multiplayer server")
    p.add_argument("--host", default=None,
                   help="explicit bind address (overrides --listen-family)")
    p.add_argument("--listen-family", choices=("auto", "ipv4", "ipv6"), default="auto",
                   help="auto = dual-stack IPv6 (::) with IPv4 fallback")
    p.add_argument("--port", type=int, default=DEFAULT_PORT)
    p.add_argument("--mode", default="deathmatch", choices=MODE_IDS)
    p.add_argument("--level", default="neon", choices=LEVEL_IDS)
    p.add_argument("--difficulty", default="normal", choices=tuple(DIFFICULTIES.keys()))
    p.add_argument("--timed", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--duration", type=int, default=5, help="minutes")
    p.add_argument("--ctf-target", type=int, default=3, help="number of flag captures needed in CTF")
    p.add_argument("--bots", type=int, default=7)
    p.add_argument("--ai-speed", type=float, default=0.65)
    p.add_argument("--auto-balance", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--auto-balance-time", type=float, default=10.0)
    p.add_argument("--max-players", type=int, default=8)
    p.add_argument("--pin", default="")
    p.add_argument("--game-id", default="")
    p.add_argument("--public-host", default="", help="domain / public IP advertised in invites")
    p.add_argument("--advertise-port", type=int, default=0)
    p.add_argument("--label", default="Nexus Strike Host")
    p.add_argument("--discovery", action=argparse.BooleanOptionalAction, default=True)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--idle-exit", type=float, default=0.0,
                   help="exit after N seconds with no connected players (0 = never)")
    return p.parse_args(argv)


class GameServer:
    def __init__(self, args):
        self.args = args
        self.pin = (args.pin or make_pin()).strip().upper()[:8]
        self.game_id = (args.game_id or make_game_id()).strip().upper()[:8]
        self.max_players = max(2, min(12, int(args.max_players)))
        self.bot_total = max(0, min(15, int(args.bots)))
        ctf_target = max(1, min(20, int(getattr(args, "ctf_target", 3))))
        score_limit = ctf_target if args.mode == "ctf" else score_target(args.mode, args.difficulty)
        self.config = {
            "mode": args.mode,
            "level": args.level,
            "difficulty": args.difficulty,
            "timed": bool(args.timed),
            "duration": max(1, int(args.duration)),
            "ctf_target": ctf_target,
            "bots": self.bot_total,
            "local_players": 1,
            "max_players": self.max_players,
            "ai_speed": max(0.25, min(1.5, float(getattr(args, "ai_speed", 0.65)))),
            "auto_balance": bool(getattr(args, "auto_balance", True)),
            "auto_balance_time": max(3.0, min(60.0, float(getattr(args, "auto_balance_time", 10.0)))),
            "score_limit": score_limit,
        }
        self.world = World(args.level)
        self.session = GameSession(self.config, self.world, local=False, seed=args.seed)
        self.session.state = "lobby"
        self.lock = threading.RLock()
        self.clients: dict[str, dict] = {}
        self.host_pid = None
        self.port = int(args.port)
        self.advertise_port = int(args.advertise_port) if args.advertise_port else self.port
        self.listen_family = str(getattr(args, "listen_family", "auto") or "auto")
        self.bind_host = args.host
        self.lan_host = get_lan_ip()
        if self.listen_family == "ipv6" and not args.host:
            v6 = get_ipv6_addresses()
            if v6:
                self.lan_host = v6[0]
        self.advertise_host = clean_host(_clean_text(args.public_host, 80))[:80] or self.lan_host
        self._stop = threading.Event()
        self._ws_server = None
        self._loop_thread = None
        self._serve_thread = None
        self._discovery = None
        self._last_activity = time.time()
        self._force_snapshot = True
        self._last_snapshot = 0.0
        self._print_banner = False

    # ------------------------------------------------------------- lifecycle
    def start(self):
        from websockets.sync.server import serve
        if self.args.host:
            candidates = [self.args.host]
        elif self.listen_family == "ipv4":
            candidates = ["0.0.0.0"]
        elif self.listen_family == "ipv6":
            candidates = ["::"]
        else:
            candidates = ["::", "0.0.0.0"]
        last_exc = None
        for host in candidates:
            try:
                extra = {}
                if ":" in host:
                    extra["family"] = socket.AF_INET6
                    extra["dualstack_ipv6"] = (self.listen_family == "auto")
                self._ws_server = serve(
                    self._handle_connection, host, self.port,
                    ping_interval=None, ping_timeout=None, max_size=2 * 1024 * 1024,
                    compression=None, open_timeout=8, close_timeout=2, **extra,
                )
                self.bind_host = host
                break
            except OSError as exc:
                last_exc = exc
                self._ws_server = None
        if self._ws_server is None:
            raise last_exc or OSError("Could not bind server socket")
        self.port = int(self._ws_server.socket.getsockname()[1])
        if not self.args.advertise_port:
            self.advertise_port = self.port
        self._serve_thread = threading.Thread(target=self._ws_server.serve_forever,
                                              daemon=True, name="ws-serve")
        self._serve_thread.start()
        self._loop_thread = threading.Thread(target=self._game_loop, daemon=True, name="game-loop")
        self._loop_thread.start()
        if self.args.discovery:
            lan_host = get_lan_ip()
            if self.bind_host == "::" and self.listen_family in ("auto", "ipv6"):
                v6 = get_ipv6_addresses()
                if v6:
                    lan_host = v6[0]
            self._discovery = DiscoveryResponder(
                self.game_id, self.pin, self.advertise_port,
                {"host": lan_host, "mode": self.args.mode,
                 "level": self.args.level, "name": self.args.label})
            self._discovery.start()
        return self.ready_info()

    def ready_info(self):
        return {
            "port": self.advertise_port,
            "listen_port": self.port,
            "local_host": "::1" if (self.listen_family == "ipv6" and self.bind_host != "0.0.0.0") else "127.0.0.1",
            "bind_host": self.bind_host,
            "listen_family": self.listen_family,
            "pin": self.pin,
            "game_id": self.game_id,
            "host": self.advertise_host,
            "mode": self.args.mode,
            "level": self.args.level,
            "max_players": self.max_players,
        }

    def stop(self):
        self._stop.set()
        if self._discovery is not None:
            self._discovery.stop()
        if self._ws_server is not None:
            try:
                self._ws_server.shutdown()
            except Exception:
                pass
            self._ws_server = None
        self._stop.set()

    # ------------------------------------------------------------- messaging
    @staticmethod
    def _dump(obj):
        return json.dumps(obj, separators=(",", ":"))

    def _send(self, ws, obj):
        try:
            ws.send(self._dump(obj))
            return True
        except Exception:
            return False

    def _broadcast_obj(self, obj, except_pid=None):
        raw = self._dump(obj)
        with self.lock:
            items = [(pid, c["ws"]) for pid, c in self.clients.items() if pid != except_pid]
        for pid, ws in items:
            try:
                ws.send(raw)
            except Exception:
                pass

    def _broadcast_snapshot(self):
        if self._stop.is_set():
            return
        with self.lock:
            events = self.session.take_events()
            snap = self.session.snapshot(include_events=False)
            host_pid = self.host_pid
            clients = [(pid, c["ws"]) for pid, c in self.clients.items()]
        snap["type"] = "snapshot"
        snap["events"] = events
        snap["host_id"] = host_pid
        raw = self._dump(snap)
        for pid, ws in clients:
            try:
                ws.send(raw)
            except Exception:
                pass

    def _system_chat(self, text):
        self._broadcast_obj({"type": "chat", "pid": "system", "name": "SYSTEM",
                             "team": None, "text": text, "t": time.time()})

    # -------------------------------------------------------------- game loop
    def _game_loop(self):
        last = time.perf_counter()
        while not self._stop.is_set():
            now = time.perf_counter()
            dt = min(0.05, max(0.0, now - last))
            last = now
            with self.lock:
                state = self.session.state
                if state == "playing":
                    self.session.update(dt)
            interval = 1.0 / 20.0 if state == "playing" else 1.0 / 4.0
            if self._force_snapshot or (now - self._last_snapshot) >= interval:
                self._force_snapshot = False
                self._last_snapshot = now
                self._broadcast_snapshot()
            if self.args.idle_exit and not self.clients:
                if time.time() - self._last_activity > self.args.idle_exit:
                    self._stop.set()
                    break
            if self.args.idle_exit:
                # reset activity clock whenever someone is connected
                with self.lock:
                    if self.clients:
                        self._last_activity = time.time()
            elapsed = time.perf_counter() - now
            time.sleep(max(0.0, 1.0 / 60.0 - elapsed))

    # ---------------------------------------------------------------- clients
    def _welcome_payload(self, pid, name):
        return {
            "type": "welcome",
            "id": pid,
            "name": name,
            "game_id": self.game_id,
            "pin": self.pin,
            "host": self.advertise_host,
            "port": self.advertise_port,
            "host_id": self.host_pid,
            "max_players": self.max_players,
            "config": dict(self.config),
            "state": self.session.state,
            "server_label": _clean_text(self.args.label, 40, "Nexus Strike Host"),
        }

    def _reject(self, ws, message):
        self._send(ws, {"type": "error", "message": message})

    def _handle_connection(self, ws):
        from websockets.exceptions import ConnectionClosed
        pid = None
        try:
            try:
                raw = ws.recv(timeout=10)
            except TimeoutError:
                return
            try:
                hello = json.loads(raw)
            except ValueError:
                self._reject(ws, "Invalid handshake")
                return
            if not isinstance(hello, dict) or hello.get("type") != "hello":
                self._reject(ws, "Invalid handshake")
                return
            got_pin = str(hello.get("pin", "")).strip().upper()
            got_gid = str(hello.get("game_id", "")).strip().upper()
            if got_pin != self.pin:
                self._reject(ws, "Incorrect PIN for this game.")
                return
            if got_gid and got_gid != self.game_id:
                self._reject(ws, "That invite code is for a different game.")
                return
            name = _clean_text(hello.get("name"), 18, "Striker")
            character = _clean_text(hello.get("character"), 32, "Default") or "Default"
            with self.lock:
                state = self.session.state
                if state == "ended":
                    self._reject(ws, "Match ended. Wait for the host to return to the lobby.")
                    return
                if len(self.clients) >= self.max_players:
                    self._reject(ws, "Server is full.")
                    return
                player = self.session.add_player(name, is_bot=False, character=character)
                pid = player.pid
                self.clients[pid] = {
                    "ws": ws,
                    "name": name,
                    "team": player.team,
                    "last_input": PlayerInput(),
                    "joined": time.time(),
                    "last_msg": time.time(),
                    "voice": False,
                }
                if self.host_pid is None:
                    self.host_pid = pid
                host_pid = self.host_pid
                self._last_activity = time.time()
                self._force_snapshot = True
            welcome = self._welcome_payload(pid, name)
            welcome["host_id"] = host_pid
            if not self._send(ws, welcome):
                with self.lock:
                    self.clients.pop(pid, None)
                    self.session.remove_player(pid)
                return
            self._system_chat(f"{name} joined the game.")
            self._force_snapshot = True
            if state == "playing":
                self._system_chat(f"{name} joined the battle!")
            self._force_snapshot = True

            while True:
                try:
                    raw = ws.recv()
                except ConnectionClosed:
                    break
                except Exception:
                    break
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if not isinstance(msg, dict):
                    continue
                with self.lock:
                    client = self.clients.get(pid)
                    if client is None:
                        break
                    client["last_msg"] = time.time()
                    self._last_activity = time.time()
                mtype = msg.get("type")
                if mtype == "input":
                    inp = msg.get("input")
                    if isinstance(inp, dict):
                        with self.lock:
                            p = self.session.players.get(pid)
                            if p is not None:
                                p.ctrl.from_net(inp)
                elif mtype == "chat":
                    text = _clean_text(msg.get("text"), 200)
                    if text:
                        with self.lock:
                            p = self.session.players.get(pid)
                            team = p.team if p else None
                            name_now = p.name if p else name
                        self._broadcast_obj({"type": "chat", "pid": pid, "name": name_now,
                                             "team": team, "text": text, "t": time.time()})
                elif mtype == "voice":
                    data = msg.get("data")
                    if isinstance(data, str) and 16 <= len(data) <= 8000:
                        with self.lock:
                            p = self.session.players.get(pid)
                            name_now = p.name if p else name
                            team = p.team if p else None
                            client["voice"] = True
                        self._broadcast_obj({"type": "voice", "pid": pid, "name": name_now,
                                             "team": team, "data": data}, except_pid=pid)
                elif mtype == "start":
                    changed = False
                    with self.lock:
                        if pid == self.host_pid and self.session.state in ("lobby", "ended"):
                            self.session.start_match(reset_bots=True)
                            changed = True
                            self._force_snapshot = True
                    if changed:
                        self._system_chat("Match started!")
                elif mtype == "lobby":
                    changed = False
                    with self.lock:
                        if pid == self.host_pid and self.session.state == "ended":
                            self.session.return_to_lobby()
                            changed = True
                            self._force_snapshot = True
                    if changed:
                        self._system_chat("Returned to lobby.")
                elif mtype == "switch":
                    with self.lock:
                        if self.session.state == "playing" and self.session.mode in PVP_TEAM_MODES:
                            if self.session.switch_player_team(pid):
                                self._force_snapshot = True
                elif mtype == "ping":
                    self._send(ws, {"type": "pong", "t": msg.get("t")})
        except ConnectionClosed:
            pass
        except Exception:
            pass
        finally:
            if pid is not None:
                self._remove_client(pid)
            else:
                try:
                    ws.close()
                except Exception:
                    pass

    def _remove_client(self, pid):
        with self.lock:
            client = self.clients.pop(pid, None)
            player = self.session.remove_player(pid)
            name = client["name"] if client else (player.name if player else "Player")
            if self.host_pid == pid:
                self.host_pid = next(iter(self.clients.keys()), None)
            self._force_snapshot = True
            self._last_activity = time.time()
        if client is not None:
            self._system_chat(f"{name} left the game.")
        self._force_snapshot = True


def main(argv=None):
    args = parse_args(argv)
    server = GameServer(args)
    info = server.start()
    if server.bind_host in ("0.0.0.0", "::", ""):
        print("", flush=True)
    print("NEXUS STRIKE server online", flush=True)
    print(f"  Listening : {format_hostport(server.bind_host, info['listen_port'])} ({info.get('listen_family', 'auto')})", flush=True)
    print(f"  Invite to : {format_hostport(info['host'], info['port'])}   PIN {info['pin']}   Game {info['game_id']}", flush=True)
    print(f"  Mode      : {info['mode']} on {info['level']} (max {info['max_players']} humans, {args.bots} bots)", flush=True)
    print("SERVER_READY " + json.dumps(info, separators=(",", ":")), flush=True)

    def _sig(_signum, _frame):
        server._stop.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            signal.signal(sig, _sig)
        except Exception:
            pass
    try:
        while not server._stop.is_set():
            time.sleep(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
